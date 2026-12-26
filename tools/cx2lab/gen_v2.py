#!/usr/bin/env python3
"""Stage 2 corpus generator for CX5 Next 2 MB (disjoint openings, SF19 static eval).

Uses real Next 2af8a2cb selfplay with neutral cn_static hook (sample_v2.dll).
Excludes ops[3000:5000] completely so validation/holdout suites stay clean.
"""

from __future__ import annotations

import argparse
import collections
from concurrent.futures import ProcessPoolExecutor, as_completed
import ctypes
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
PYCHESS_DIR = ROOT / "build" / "pychess"
if PYCHESS_DIR.exists() and str(PYCHESS_DIR) not in sys.path:
    sys.path.insert(0, str(PYCHESS_DIR))

PRIO_MAP = {"below": 0x00004000, "normal": 0x00000020, "above": 0x00008000}
PC_CH = "1PNBRQKpnbrqk"
_CTX: dict = {}


def set_safe_priority(prio_name: str, workers: int) -> str:
    eff = "normal" if (workers >= 8 and prio_name == "above") else prio_name
    try:
        ctypes.windll.kernel32.SetPriorityClass(-1, PRIO_MAP[eff])
    except Exception:
        return "default"
    return eff


def make_sf(sf_exe: str):
    p = subprocess.Popen(
        [sf_exe],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        bufsize=1,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    p.stdin.write("setoption name Threads value 1\nsetoption name Hash value 16\nisready\n")
    p.stdin.flush()
    while p.stdout.readline().strip() != "readyok":
        pass
    return p


def set_frames(eng, frames: int):
    lo, data = eng.spans[0]
    assert lo == 0x2000
    eng.spans[0] = (lo, data[:6] + frames.to_bytes(2, "little") + data[8:])


def referee(b, seen):
    if b.is_checkmate() or b.is_stalemate() or b.is_insufficient_material() or b.halfmove_clock >= 100:
        return True
    if seen[b._transposition_key()] >= 3:
        return True
    return False


def board_key_to_fen(k: bytes) -> str:
    rows = []
    for r in range(0, 64, 8):
        s = []
        em = 0
        for x in k[r : r + 8]:
            if x == 0:
                em += 1
            else:
                if em:
                    s.append(str(em))
                    em = 0
                s.append(PC_CH[x])
        if em:
            s.append(str(em))
        rows.append("".join(s))
    return "/".join(rows) + (" b" if k[64] else " w") + " - - 0 1"


def _init_worker(repo_tools, cx_bin, bh_addr, static_pc, sample_dll, sf_exe, one_q, one_n, prio, workers):
    set_safe_priority(prio, workers)
    if repo_tools not in sys.path:
        sys.path.insert(0, repo_tools)
    import chess
    import chess_z80
    import cx5_native

    lib = ctypes.CDLL(str(sample_dll))
    lib.s_init.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
    lib.s_init.restype = None
    lib.s_reset.argtypes = []
    lib.s_reset.restype = None
    lib.s_hook.restype = ctypes.c_int
    lib.s_init(bh_addr, one_q, one_n, os.getpid() ^ int(time.time() * 1000) & 0xFFFFFFFF)
    raw = (ctypes.c_uint8 * (68 << 20)).in_dll(lib, "out")
    got = ctypes.c_uint32.in_dll(lib, "got")
    q_cnt = ctypes.c_uint32.in_dll(lib, "q_cnt")
    n_cnt = ctypes.c_uint32.in_dll(lib, "n_cnt")
    fn_ptr = ctypes.cast(lib.s_hook, ctypes.c_void_p).value
    frame28 = chess_z80.FRAME * 8
    eng = cx5_native.NativeEngine(
        Path(cx_bin), frame_t=frame28, page_t=17, waits=True, keep_tt=True,
        hook_fn=fn_ptr, hook_pcs=(static_pc,),
    )
    sf = make_sf(sf_exe)
    _CTX.update(
        chess=chess, cz=chess_z80, eng=eng, frame28=frame28,
        lib=lib, raw=raw, got=got, q_cnt=q_cnt, n_cnt=n_cnt, sf=sf,
    )


def _shutdown_worker():
    sf = _CTX.get("sf")
    if sf is not None:
        try:
            sf.stdin.write("quit\n")
            sf.stdin.flush()
            sf.wait(timeout=5)
        except Exception:
            try:
                sf.kill()
            except Exception:
                pass


def _run_chunk(args):
    repo_tools, cx_bin, bh_addr, static_pc, sample_dll, sf_exe, one_q, one_n, prio, workers, jobs = args
    _init_worker(repo_tools, cx_bin, bh_addr, static_pc, sample_dll, sf_exe, one_q, one_n, prio, workers)
    try:
        chess, cz, eng, frame28 = _CTX["chess"], _CTX["cz"], _CTX["eng"], _CTX["frame28"]
        lib, raw, got, q_cnt, n_cnt, sf = _CTX["lib"], _CTX["raw"], _CTX["got"], _CTX["q_cnt"], _CTX["n_cnt"], _CTX["sf"]
        out_chunks = []
        tot_q = tot_n = tot_none = tot_moves = 0
        for g_idx, op_moves, frames, div_seed in jobs:
            eng.reset()
            lib.s_reset()
            set_frames(eng, frames)
            q = chess.Board()
            seen = collections.Counter([q._transposition_key()])
            for mv_u in op_moves:
                q.push_uci(mv_u)
                seen[q._transposition_key()] += 1
            if div_seed:
                rng = random.Random(div_seed)
                for _ in range(2):
                    legal = list(q.legal_moves)
                    if not legal or referee(q, seen):
                        break
                    mv = rng.choice(legal)
                    if q.is_zeroing(mv):
                        seen.clear()
                    q.push(mv)
                    seen[q._transposition_key()] += 1
            cap = (frames * 2 + 5) * frame28
            while len(q.move_stack) < 200:
                if referee(q, seen):
                    break
                mv_u = eng.execute(cz.snapshot(q), cap)[0]
                tot_moves += 1
                mv = chess.Move.from_uci(mv_u)
                if q.is_zeroing(mv):
                    seen.clear()
                q.push(mv)
                seen[q._transposition_key()] += 1
            ngot = int(got.value)
            buf = bytes(memoryview(raw)[: ngot * 68])
            recs = {}
            for k in range(ngot):
                off = k * 68
                key = buf[off : off + 65]
                if key not in recs:
                    recs[key] = (buf[off + 65], buf[off + 66 : off + 68])
            keys = list(recs.keys())
            g_out = bytearray()
            for j in range(0, len(keys), 64):
                part = keys[j : j + 64]
                cmds = "".join(f"position fen {board_key_to_fen(k)}\neval\n" for k in part)
                sf.stdin.write(cmds)
                sf.stdin.flush()
                for k in part:
                    while True:
                        line = sf.stdout.readline()
                        if not line:
                            raise RuntimeError("SF19 EOF unexpectedly")
                        if line.startswith("Final evaluation"):
                            break
                    if "none" in line:
                        tot_none += 1
                        continue
                    cp = round(float(line.split()[2]) * 100.0) * (-1 if k[64] else 1)
                    if cp > 3000:
                        cp = 3000
                    elif cp < -3000:
                        cp = -3000
                    qf, own_b = recs[k]
                    if qf:
                        tot_q += 1
                    else:
                        tot_n += 1
                    g_out += k + b"\x00" + own_b + struct.pack("<hH8x", cp, g_idx & 65535)
            out_chunks.append(bytes(g_out))
        return len(jobs), b"".join(out_chunks), tot_q, tot_n, tot_none, tot_moves
    finally:
        _shutdown_worker()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cx-bin", required=True)
    ap.add_argument("--syms-json", required=True)
    ap.add_argument("--sample-dll", required=True)
    ap.add_argument("--sf-exe", required=True)
    ap.add_argument("--openings", required=True)
    ap.add_argument("--repo-tools", required=True)
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--games", type=int, required=True)
    ap.add_argument("--one-q", type=int, default=1)
    ap.add_argument("--one-n", type=int, default=4)
    ap.add_argument("--workers", type=int, default=7)
    ap.add_argument("--prio", choices=("below", "normal", "above"), default="normal")
    ap.add_argument("--chunk-games", type=int, default=10)
    ap.add_argument("--frames", default="32,50,80")
    ap.add_argument("--log-every", type=int, default=500)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    frames_cycle = tuple(int(x) for x in args.frames.split(","))
    assert len(frames_cycle) >= 1

    eff_prio = set_safe_priority(args.prio, args.workers)
    sym_d = json.loads(Path(args.syms_json).read_text(encoding="utf-8"))
    bh_raw = sym_d["sy"]["BH"]
    bh_addr = bh_raw << 8 if bh_raw < 256 else bh_raw
    static_pc = sym_d["sy"]["cn_static"]

    # Strictly disjoint from validation/holdout ops[3000:5000]
    all_ops = json.loads(Path(args.openings).read_text(encoding="utf-8"))
    assert len(all_ops) >= 10000
    ops_pool = all_ops[5000:10000] + all_ops[0:3000]
    assert len(ops_pool) == 8000

    # Pre-warm native DLL cache once in parent
    sys.path.insert(0, args.repo_tools)
    import chess_z80
    import cx5_native

    cx5_native.NativeEngine(
        Path(args.cx_bin), frame_t=chess_z80.FRAME * 8, page_t=17, waits=True, keep_tt=True,
        hook_pcs=(static_pc,),
    )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path = out_path.with_suffix(out_path.suffix + ".meta.json")
    done_games = 0
    if meta_path.exists() and out_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if (
            meta.get("start") == args.start
            and meta.get("games") == args.games
            and meta.get("one_q") == args.one_q
            and meta.get("one_n") == args.one_n
            and meta.get("frames") == list(frames_cycle)
        ):
            done_games = int(meta.get("done_games", 0))
            print(f"[gen_v2] resuming {out_path.name} from {done_games}/{args.games} games", flush=True)

    jobs = []
    for g in range(args.start + done_games, args.start + args.games):
        op = ops_pool[g % 8000]["moves"]
        fr = frames_cycle[g % len(frames_cycle)]
        div_seed = (g * 2654435761 + 17) & 0xFFFFFFFF if g >= 8000 else 0
        jobs.append((g, op, fr, div_seed))

    t0 = time.monotonic()
    tot_pos = tot_q = tot_n = tot_none = tot_moves = 0
    print(
        f"[gen_v2] start {out_path.name} games={len(jobs)}/{args.games} start={args.start} "
        f"frames={list(frames_cycle)} one_q={args.one_q} one_n={args.one_n} workers={args.workers} prio={eff_prio} "
        f"BH={bh_addr:#x} ST={static_pc:#x}",
        flush=True,
    )
    if jobs:
        chunks = [jobs[i : i + args.chunk_games] for i in range(0, len(jobs), args.chunk_games)]
        n_workers = min(args.workers, len(chunks))
        next_log = ((done_games // args.log_every) + 1) * args.log_every
        mode = "ab" if done_games > 0 else "wb"
        with open(out_path, mode) as fh, ProcessPoolExecutor(max_workers=n_workers) as pool:
            futs = [
                pool.submit(
                    _run_chunk,
                    (args.repo_tools, args.cx_bin, bh_addr, static_pc, args.sample_dll,
                     args.sf_exe, args.one_q, args.one_n, eff_prio, n_workers, ch),
                )
                for ch in chunks
            ]
            for fut in as_completed(futs, timeout=7200):
                ng, payload, qk, nk, nonek, mvk = fut.result()
                fh.write(payload)
                fh.flush()
                done_games += ng
                tot_pos += len(payload) // 80
                tot_q += qk
                tot_n += nk
                tot_none += nonek
                tot_moves += mvk
                meta_path.write_text(
                    json.dumps({
                        "start": args.start, "games": args.games, "one_q": args.one_q, "one_n": args.one_n,
                        "frames": list(frames_cycle),
                        "done_games": done_games, "new_pos": tot_pos, "bytes": out_path.stat().st_size,
                    }),
                    encoding="utf-8",
                )
                if done_games >= next_log or done_games == args.games:
                    dt = time.monotonic() - t0
                    qpct = 100.0 * tot_q / max(1, tot_q + tot_n)
                    npct = 100.0 * tot_none / max(1, tot_pos + tot_none)
                    print(
                        f"[gen_v2] {out_path.name} {done_games}/{args.games}g pos={tot_pos} "
                        f"({tot_pos/max(1,dt):.0f} pos/s, {tot_pos/max(1,ng if tot_pos==0 else done_games):.0f} pos/g) "
                        f"quiet={qpct:.1f}% none={npct:.2f}% mv={tot_moves} ({dt:.1f}s)",
                        flush=True,
                    )
                    next_log = ((done_games // args.log_every) + 1) * args.log_every

    dt = time.monotonic() - t0
    sz = out_path.stat().st_size
    assert sz % 80 == 0, f"Output size {sz} not multiple of 80"
    print(
        f"[gen_v2] DONE {out_path.name}: total_pos={sz//80} new_pos={tot_pos} "
        f"({tot_pos/max(1e-6,dt):.0f} pos/s) size={sz}B wall={dt:.1f}s",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
