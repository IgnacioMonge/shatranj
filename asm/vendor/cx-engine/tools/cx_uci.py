#!/usr/bin/env python3
"""Minimal pure-stdlib UCI bridge over the CX1.0 generic-flat Z80 image.

Supports: uci, isready, ucinewgame, position [startpos|fen <fen>] [moves ...],
go [depth N | movetime ms], stop, quit.
"""

from __future__ import annotations

from pathlib import Path
import sys
import threading

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import build_engine
from z80_harness import (
    CX_FLAG_NO_BOOK,
    CX_STATUS_BOOK_MOVE,
    CX_STATUS_MATE,
    CX_STATUS_MOVE,
    CX_STATUS_STALEMATE,
    FRAME,
    GenericZ80Engine,
    STARTPOS_FEN,
    fen_to_snapshot,
)

# Max timed budget avoiding 16-bit overflow in cx_clock (budget * 25 <= 65535).
CX_MAX_TIMED_BUDGET = 2621
CX_SCORE_UNAVAILABLE = 0x4000


class SimpleBoard:
    """Minimal 67-byte snapshot state machine for replaying UCI move lists."""

    def __init__(self, fen: str = STARTPOS_FEN):
        self.set_fen(fen)

    def set_fen(self, fen: str) -> None:
        snap = fen_to_snapshot(fen)
        self.cells = list(snap[:64].decode("ascii"))
        self.side = snap[64]
        self.castle = snap[65]
        self.ep = snap[66]

    def apply_uci(self, uci: str) -> None:
        if len(uci) < 4:
            raise ValueError(f"Bad UCI move: {uci!r}")
        f_sq = (8 - int(uci[1])) * 8 + (ord(uci[0]) - ord("a"))
        t_sq = (8 - int(uci[3])) * 8 + (ord(uci[2]) - ord("a"))
        piece = self.cells[f_sq]
        if piece == ".":
            raise ValueError(f"No piece on {uci[:2]} for move {uci!r}")
        is_black = piece.islower()
        pt = piece.lower()
        self.cells[f_sq] = "."

        # En passant capture removes the passed pawn.
        if pt == "p" and t_sq == self.ep:
            cap_sq = t_sq - 8 if is_black else t_sq + 8
            self.cells[cap_sq] = "."

        # Castling moves the rook.
        if pt == "k" and abs(t_sq - f_sq) == 2:
            if t_sq - f_sq == 2:
                self.cells[f_sq + 1] = self.cells[f_sq + 3]
                self.cells[f_sq + 3] = "."
            else:
                self.cells[f_sq - 1] = self.cells[f_sq - 4]
                self.cells[f_sq - 4] = "."

        # Promotion replaces pawn type.
        if len(uci) >= 5:
            promo = uci[4].lower() if is_black else uci[4].upper()
            piece = promo
        self.cells[t_sq] = piece

        # Update en passant square.
        if pt == "p" and abs(t_sq - f_sq) == 16:
            self.ep = (f_sq + t_sq) // 2
        else:
            self.ep = 255

        # Update castling rights.
        masks = {0: ~8, 4: ~12, 7: ~4, 56: ~2, 60: ~3, 63: ~1}
        for sq in (f_sq, t_sq):
            if sq in masks:
                self.castle &= masks[sq]

        self.side ^= 1

    def snapshot(self) -> bytes:
        return "".join(self.cells).encode("ascii") + bytes((self.side, self.castle, self.ep))


def main() -> None:
    image, symbols = build_engine.generic_flat(org=0x4000, fast_opt=True, book=False)
    engine = GenericZ80Engine(image, symbols)
    board = SimpleBoard()
    engine.new_game()

    out_lock = threading.Lock()
    stop_event = threading.Event()
    worker: threading.Thread | None = None

    def emit(*lines: str) -> None:
        with out_lock:
            for ln in lines:
                print(ln, flush=True)

    def wait_worker(abort: bool = False) -> None:
        nonlocal worker
        if worker is not None:
            if abort and worker.is_alive():
                stop_event.set()
            worker.join()
            worker = None

    def run_search(snap: bytes, depth: int | None, movetime_ms: int | None) -> None:
        if depth is not None:
            budget = CX_MAX_TIMED_BUDGET
            cycles = (budget + 64) * FRAME
            res = engine.search(
                snap,
                depth=depth,
                budget=budget,
                flags=CX_FLAG_NO_BOOK,
                abort_event=stop_event,
                cycles=cycles,
            )
        else:
            ms = 1920 if movetime_ms is None else movetime_ms
            ticks = max(1, min(CX_MAX_TIMED_BUDGET, ms // 20))
            cycles = (ticks * 2 + 64) * FRAME
            res = engine.search(
                snap,
                depth=7,
                budget=ticks,
                flags=CX_FLAG_NO_BOOK,
                abort_event=stop_event,
                cycles=cycles,
            )
        if res["status"] in (CX_STATUS_MOVE, CX_STATUS_BOOK_MOVE) and res["move"]:
            if res["score"] == CX_SCORE_UNAVAILABLE:
                info_line = f"info depth {res['depth']} nodes {res['nodes']}"
            else:
                cp = int(round((res["score"] * 100) / 41))
                info_line = f"info depth {res['depth']} nodes {res['nodes']} score cp {cp}"
            emit(info_line, f"bestmove {res['move']}")
        elif res["status"] in (CX_STATUS_MATE, CX_STATUS_STALEMATE):
            emit("bestmove 0000")
        else:
            emit("bestmove 0000")

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        tokens = line.split()
        cmd = tokens[0]

        if cmd == "uci":
            emit("id name CX1.0-Z80", "id author Shatranj Project", "uciok")
        elif cmd == "isready":
            emit("readyok")
        elif cmd == "ucinewgame":
            wait_worker(abort=True)
            engine.new_game()
            board.set_fen(STARTPOS_FEN)
        elif cmd == "setoption":
            continue
        elif cmd == "position":
            wait_worker(abort=False)
            idx = 1
            if idx < len(tokens) and tokens[idx] == "startpos":
                board.set_fen(STARTPOS_FEN)
                idx += 1
            elif idx < len(tokens) and tokens[idx] == "fen":
                idx += 1
                fen_parts = []
                while idx < len(tokens) and tokens[idx] != "moves":
                    fen_parts.append(tokens[idx])
                    idx += 1
                board.set_fen(" ".join(fen_parts))
            if idx < len(tokens) and tokens[idx] == "moves":
                for mv in tokens[idx + 1 :]:
                    board.apply_uci(mv)
        elif cmd == "go":
            wait_worker(abort=False)
            depth = None
            movetime_ms = None
            idx = 1
            while idx < len(tokens):
                if tokens[idx] == "depth" and idx + 1 < len(tokens):
                    depth = max(1, min(6, int(tokens[idx + 1])))
                    idx += 2
                elif tokens[idx] == "movetime" and idx + 1 < len(tokens):
                    movetime_ms = int(tokens[idx + 1])
                    idx += 2
                elif tokens[idx] == "infinite":
                    movetime_ms = CX_MAX_TIMED_BUDGET * 20
                    idx += 1
                else:
                    idx += 1
            snap = board.snapshot()
            stop_event.clear()
            worker = threading.Thread(
                target=run_search,
                args=(snap, depth, movetime_ms),
                daemon=True,
            )
            worker.start()
        elif cmd == "stop":
            wait_worker(abort=True)
        elif cmd == "quit":
            wait_worker(abort=True)
            break

    wait_worker(abort=False)


if __name__ == "__main__":
    main()
