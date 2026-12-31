#!/usr/bin/env python3
"""End-to-end Z80 emulator tests for Classic and Next auto-updater binaries."""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [
    str(ROOT / "tests/tools"),
    str(ROOT / "tools"),
    str(ROOT / "build" / "pychess"),
]

import z80  # noqa: E402
from asm_harness import required_tool  # noqa: E402
from check_tap_image import basic_loader, code_pair, tap_block, tape_header  # noqa: E402
from gen_overlay_defs import parse_map  # noqa: E402

MANIFEST_ADDR = 0x5CB6

MOCK_RES_ASM = """
SECTION code_user

EXTERN _spectrum_update_on_boot
EXTERN _spectrum_update_manual
EXTERN _spectrum_update_take_notice
PUBLIC test_entry_call, test_manual_call, test_take_notice_call, test_done, test_reboot_classic
PUBLIC upd_boot_state
PUBLIC _spectrum_frame_wait, _spectrum_net_runtime_wait_frame_plain
PUBLIC _spectrum_uart_send_string, _spectrum_uart_send_bytes, _spectrum_uart_send_crlf
PUBLIC _spectrum_uart_ready, _spectrum_uart_read
IFDEF NETCHESSZX_NEXT_BANKING
PUBLIC _spectrum_uart_error, _spectrum_uart_flush
PUBLIC _net_uart_rx_error, nextreg_read, uart_set_baud, uart_baud_115200
ENDIF
PUBLIC _spectrum_info_line, _spectrum_info_clear_tail, _spectrum_gui_reset_logs
PUBLIC _spectrum_render_ikkle_at
PUBLIC _spectrum_gui_notify, _spectrum_gui_notify_persistent
PUBLIC _spectrum_input_poll_event, _spectrum_input_flush_until_release
PUBLIC _spectrum_overlay_loaded_id, _spectrum_gui_about_visible_state
PUBLIC _uart_ring, _uart_ring_head, _uart_ring_tail
IFNDEF NETCHESSZX_NEXT_BANKING
PUBLIC _spectrum_classic_128k
PUBLIC _asset_filename, _asset_tap_known
PUBLIC ovl_dat_read, computer_prepare_window, computer_restore_window
ENDIF

; Satisfy unused EXTERN declarations in asm/spectrum/shrink_kernels.asm.
PUBLIC _line_buf, _NETCHESS_PROTO_NACK_PREFIX, _NETCHESS_PROTO_CANCEL_DRAW
PUBLIC _NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX, _spectrum_net_payload_scratch
PUBLIC _netchesszx_session_send_ack_text, _direct_rx_payload, _direct_rx_payload2
PUBLIC _direct_rx_link, _direct_rx_link2, _direct_rx_count, _direct_rx_head
PUBLIC _spectrum_overlay_context
DEFC _line_buf = 0xFF01
DEFC _NETCHESS_PROTO_NACK_PREFIX = 0xC000
DEFC _NETCHESS_PROTO_CANCEL_DRAW = 0xC000
DEFC _NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX = 0xC000
DEFC _spectrum_net_payload_scratch = 0xC000
DEFC _netchesszx_session_send_ack_text = 0xC000
DEFC _direct_rx_payload = 0xFF80
DEFC _direct_rx_payload2 = 0xFFB0
DEFC _direct_rx_link = 0xFFFE
DEFC _direct_rx_link2 = 0xFFFD
DEFC _direct_rx_count = 0xFFFC
DEFC _direct_rx_head = 0xFFFB
DEFC _spectrum_overlay_context = 0x5FE0
DEFC _uart_ring = 0x5B00

test_entry_call:
    im 1
    call _spectrum_update_on_boot
test_done:
    nop

test_manual_call:
    im 1
    call _spectrum_update_manual
    jr test_done

test_take_notice_call:
    im 1
    call _spectrum_update_take_notice
    jr test_done

test_reboot_classic:
    nop

; Trap entry stubs intercepted by Python breakpoints in z80.Z80Machine.
_spectrum_frame_wait:
    ret
_spectrum_net_runtime_wait_frame_plain:
    ret
_spectrum_uart_send_string:
    ret
_spectrum_uart_send_bytes:
    ret
_spectrum_uart_send_crlf:
    ret
_spectrum_uart_ready:
    ret
_spectrum_uart_read:
    ret
IFDEF NETCHESSZX_NEXT_BANKING
_spectrum_uart_error:
    ret
_spectrum_uart_flush:
    ret
nextreg_read:
    ret
uart_set_baud:
    ret
uart_baud_115200:
    DEFW 243, 248, 256, 260, 269, 278, 286, 234
ENDIF
_spectrum_info_line:
    ret
_spectrum_info_clear_tail:
    ret
_spectrum_render_ikkle_at:
    ret
_spectrum_gui_notify:
    ret
_spectrum_gui_notify_persistent:
    ret
_spectrum_gui_reset_logs:
    ret
_spectrum_input_poll_event:
    ret
_spectrum_input_flush_until_release:
    ret
IFNDEF NETCHESSZX_NEXT_BANKING
ovl_dat_read:
    ret
computer_prepare_window:
    ret
computer_restore_window:
    ret
ENDIF

SECTION data_user
upd_boot_state: DEFS 4
_spectrum_overlay_loaded_id: DEFB 0
_spectrum_gui_about_visible_state: DEFB 0
_uart_ring_head: DEFB 0
_uart_ring_tail: DEFB 0
IFDEF NETCHESSZX_NEXT_BANKING
_net_uart_rx_error: DEFB 0
ELSE
_spectrum_classic_128k: DEFB 2
_asset_filename: DEFM "SHATRANJ.TAP", 0
_asset_tap_known: DEFB 1
ENDIF
"""


def read_cstr(mem: bytearray, addr: int, maxlen: int = 128) -> str:
    end = addr
    while end < addr + maxlen and mem[end] != 0:
        end += 1
    return bytes(mem[addr:end]).decode("latin-1")


class MockEspAt:
    """Deterministic HTTP-over-ESP-AT passive pull responder."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        responses: dict[str, tuple[int, bytes]],
        style: str = "at17",
        empty_poll_mode: str = "ok",
        truncate_at: int | None = None,
        drip_bytes: int = 256,
        reject_fast_baud: bool = False,
        drop_pings: tuple[int, ...] = (),
        no_closed_after_body: bool = False,
        on_chunk_sent=None,
        already_connected_once: bool = False,
    ) -> None:
        self.host = host
        self.port = port
        self.responses = responses
        self.style = style
        self.empty_poll_mode = empty_poll_mode
        self.truncate_at = truncate_at
        self.drip_bytes = drip_bytes
        self.reject_fast_baud = reject_fast_baud
        self.drop_pings = drop_pings
        self.no_closed_after_body = no_closed_after_body
        self.on_chunk_sent = on_chunk_sent
        self.already_connected_once = already_connected_once
        self.tx_buf = bytearray()
        self.rx_queue = bytearray()
        self.at_log: list[str] = []
        self.ciprecvmode = 0
        self.waiting_payload = 0
        self.pending_body = b""
        self.current_path = ""
        self.body_sent = 0
        self.closed_sent = False
        self.empty_polls_done = 0
        self.baud = 115200
        self.flow_ctrl = 0

    def send_byte(self, b: int) -> None:
        self.tx_buf.append(b & 0xFF)
        if self.waiting_payload > 0:
            if len(self.tx_buf) >= self.waiting_payload:
                req = bytes(self.tx_buf[: self.waiting_payload]).decode("latin-1")
                del self.tx_buf[: self.waiting_payload]
                self.waiting_payload = 0
                self._handle_http_request(req)
            return
        if self.tx_buf.endswith(b"\r\n"):
            cmd = bytes(self.tx_buf[:-2]).decode("latin-1")
            self.tx_buf.clear()
            self._handle_at(cmd)

    def _handle_at(self, cmd: str) -> None:
        self.at_log.append(cmd)
        if cmd == "AT":
            if self.baud not in self.drop_pings:
                self.rx_queue.extend(b"\r\nOK\r\n")
        elif cmd.startswith("AT+UART_CUR="):
            parts = cmd.split("=", 1)[1].split(",")
            baud = int(parts[0])
            fc = int(parts[4]) if len(parts) > 4 else 0
            if baud == 921600 and self.reject_fast_baud:
                self.rx_queue.extend(b"\r\nERROR\r\n")
            else:
                self.rx_queue.extend(b"\r\nOK\r\n")
                self.baud = baud
                self.flow_ctrl = fc
        elif cmd == "AT+CIPRECVMODE=1":
            self.ciprecvmode = 1
            self.rx_queue.extend(b"\r\nOK\r\n")
        elif cmd == "AT+CIPRECVMODE=0":
            self.ciprecvmode = 0
            self.rx_queue.extend(b"\r\nOK\r\n")
        elif cmd.startswith("AT+CIPSTART="):
            expected = f'AT+CIPSTART="TCP","{self.host}",{self.port}'
            assert cmd == expected, f"unexpected CIPSTART: {cmd!r} != {expected!r}"
            if self.already_connected_once:
                self.rx_queue.extend(b"ALREADY CONNECTED\r\n\r\nERROR\r\n")
            else:
                self.rx_queue.extend(b"CONNECT\r\n\r\nOK\r\n")
        elif cmd.startswith("AT+CIPSEND="):
            self.waiting_payload = int(cmd.split("=", 1)[1])
            self.rx_queue.extend(b"\r\nOK\r\n> ")
        elif cmd.startswith("AT+CIPRECVDATA="):
            req_n = int(cmd.split("=", 1)[1])
            self._emit_recvdata(req_n)
        elif cmd == "AT+CIPCLOSE":
            self.already_connected_once = False
            self.pending_body = b""
            self.rx_queue.extend(b"CLOSED\r\n\r\nOK\r\n")
        else:
            self.rx_queue.extend(b"\r\nERROR\r\n")

    def _handle_http_request(self, req: str) -> None:
        first = req.split("\r\n", 1)[0]
        self.at_log.append(first)
        parts = first.split(" ")
        path = parts[1] if len(parts) >= 2 else ""
        self.current_path = path
        status, body = self.responses.get(path, (404, b"not found"))
        if status == 200:
            raw = (
                b"HTTP/1.0 200 OK\r\nContent-Type: application/octet-stream\r\n\r\n"
                + body
            )
            if self.truncate_at is not None:
                raw = raw[: self.truncate_at]
        else:
            raw = f"HTTP/1.0 {status} ERR\r\n\r\n".encode("ascii") + body
        self.pending_body = raw
        self.body_sent = 0
        self.closed_sent = False
        self.empty_polls_done = 0
        self.rx_queue.extend(b"\r\nSEND OK\r\n+IPD," + str(len(raw)).encode() + b"\r\n")

    def _emit_recvdata(self, req_n: int) -> None:
        if self.body_sent >= len(self.pending_body):
            if self.no_closed_after_body:
                self.closed_sent = True
                self.rx_queue.extend(b"\r\nERROR\r\n")
            elif not self.closed_sent:
                self.closed_sent = True
                if self.style == "at17":
                    self.rx_queue.extend(b"CLOSED\r\n\r\nERROR\r\n")
                else:
                    self.rx_queue.extend(b"CLOSED\r\n+CIPRECVDATA:0\r\n\r\nOK\r\n")
            else:
                self.rx_queue.extend(b"\r\nOK\r\n")
            return

        if self.body_sent > 0 and self.empty_polls_done == 0 and self.empty_poll_mode != "none":
            self.empty_polls_done += 1
            if self.empty_poll_mode == "ok":
                self.rx_queue.extend(b"\r\nOK\r\n")
                return
            if self.empty_poll_mode == "err":
                self.rx_queue.extend(b"\r\nERROR\r\n")
                return
            if self.empty_poll_mode == "zero":
                self.rx_queue.extend(b"+CIPRECVDATA:0\r\n\r\nOK\r\n")
                return

        take = min(req_n, self.drip_bytes, len(self.pending_body) - self.body_sent)
        chunk = self.pending_body[self.body_sent : self.body_sent + take]
        self.body_sent += take
        if self.style == "at17":
            hdr = f"+CIPRECVDATA,{take}:".encode("ascii")
        else:
            hdr = f"+CIPRECVDATA:{take},".encode("ascii")
        self.rx_queue.extend(hdr + chunk + b"\r\nOK\r\n")
        if (
            self.body_sent >= len(self.pending_body)
            and self.truncate_at is None
            and not self.no_closed_after_body
        ):
            self.closed_sent = True
            self.rx_queue.extend(b"CLOSED\r\n")
        if self.on_chunk_sent is not None:
            self.on_chunk_sent(self.current_path, self.body_sent, len(self.pending_body))


class MockEsxFs:
    """In-memory esxDOS CWD ('*') filesystem."""

    def __init__(
        self,
        initial: dict[str, bytes],
        fail_rename_at: int | None = None,
        fail_write_at: int | None = None,
        tapein_attached: str | None = None,
    ) -> None:
        self.files = {k: bytearray(v) for k, v in initial.items()}
        self.handles: dict[int, tuple[str, int, str]] = {}
        self.next_fd = 3
        self.fail_rename_at = fail_rename_at
        self.fail_write_at = fail_write_at
        self.rename_calls = 0
        self.write_calls = 0
        self.tapein_attached = tapein_attached
        self.tapein_closed = 0
        self.tapein_opened = 0

    def handle_rst8(self, cpu: z80.Z80Machine, next_mode: bool, nextregs: dict[int, int]) -> None:
        if next_mode:
            assert nextregs.get(0x51) == 0xFF, f"Next RST 8 entered with MMU1={nextregs.get(0x51):#x}"
        mem = cpu.memory
        ret_addr = mem[cpu.sp] | (mem[cpu.sp + 1] << 8)
        cpu.sp = (cpu.sp + 2) & 0xFFFF
        op = mem[ret_addr]
        cpu.pc = (ret_addr + 1) & 0xFFFF
        carry = False

        if op == 0x9A:  # F_OPEN
            assert cpu.a == ord("*"), f"F_OPEN must use drive '*', got {cpu.a!r}"
            path = read_cstr(mem, cpu.ix)
            assert cpu.ix >= 0x4000, f"path below 0x4000: 0x{cpu.ix:04x}"
            mode = cpu.b
            if mode == 0x01:
                if path not in self.files:
                    carry = True
                    cpu.a = 5
                else:
                    fd = self.next_fd
                    self.next_fd += 1
                    self.handles[fd] = (path, 0, "r")
                    cpu.a = fd
            else:
                fd = self.next_fd
                self.next_fd += 1
                self.files[path] = bytearray()
                self.handles[fd] = (path, 0, "w")
                cpu.a = fd
        elif op == 0x9B:  # F_CLOSE
            self.handles.pop(cpu.a, None)
        elif op == 0x9D:  # F_READ
            assert cpu.ix >= 0x4000, f"read buf below 0x4000: 0x{cpu.ix:04x}"
            name, pos, _mode = self.handles[cpu.a]
            data = self.files[name]
            avail = min(cpu.bc, max(0, len(data) - pos))
            mem[cpu.ix : cpu.ix + avail] = data[pos : pos + avail]
            self.handles[cpu.a] = (name, pos + avail, _mode)
            cpu.bc = avail
        elif op == 0x9E:  # F_WRITE
            assert cpu.ix >= 0x4000, f"write buf below 0x4000: 0x{cpu.ix:04x}"
            self.write_calls += 1
            if self.fail_write_at is not None and self.write_calls == self.fail_write_at:
                carry = True
                cpu.a = 0x0E
            else:
                name, pos, _mode = self.handles[cpu.a]
                chunk = bytes(mem[cpu.ix : cpu.ix + cpu.bc])
                buf = self.files[name]
                buf[pos : pos + len(chunk)] = chunk
                self.handles[cpu.a] = (name, pos + len(chunk), _mode)
                cpu.bc = len(chunk)
        elif op == 0xAD:  # F_UNLINK
            assert cpu.a == ord("*")
            path = read_cstr(mem, cpu.ix)
            if path in self.files:
                del self.files[path]
            else:
                carry = True
                cpu.a = 5
        elif op == 0x8B:  # M_TAPEIN
            assert not next_mode and cpu.b in (0, 1)
            if cpu.b == 1:
                self.tapein_attached = None
                self.tapein_closed += 1
            else:
                assert cpu.a == ord("*")
                assert cpu.ix >= 0x4000
                path = read_cstr(mem, cpu.ix)
                if path in self.files:
                    self.tapein_attached = path
                    self.tapein_opened += 1
                else:
                    carry = True
                    cpu.a = 5
        elif op == 0xB0:  # F_RENAME
            assert cpu.a == ord("*")
            old = read_cstr(mem, cpu.ix)
            new = read_cstr(mem, cpu.de)
            assert cpu.ix >= 0x4000 and cpu.de >= 0x4000
            self.rename_calls += 1
            if self.fail_rename_at is not None and self.rename_calls == self.fail_rename_at:
                carry = True
                cpu.a = 18
            elif self.tapein_attached is not None and old.lower() == self.tapein_attached.lower():
                carry = True
                cpu.a = 22  # ESX_EINUSE
            elif old not in self.files or new in self.files:
                carry = True
                cpu.a = 5
            else:
                self.files[new] = self.files.pop(old)
        else:
            raise AssertionError(f"unexpected RST 8 opcode 0x{op:02x}")

        if carry:
            cpu.f |= 0x01
        else:
            cpu.f &= ~0x01


def build_artifacts(work: Path) -> dict[str, object]:
    z80asm = required_tool("z80asm")
    zcc = required_tool("zcc")
    out: dict[str, object] = {}

    for target in ("classic", "next"):
        tdir = work / f"res_{target}"
        tdir.mkdir(parents=True, exist_ok=True)
        res_src = tdir / "mock_res_only.asm"
        res_src.write_text(MOCK_RES_ASM, encoding="ascii")
        res_bin = tdir / "mock_res.bin"
        aflags = [
            z80asm,
            "-DNETCHESSZX_SDCC_IY",
            "-DNETCHESSZX_UPDATE_ENABLED=1",
            "-DNETCHESSZX_NEXT" if target == "next" else "-DNETCHESSZX_CLASSIC_BOOT",
            "-DNETCHESSZX_NEXT_BANKING" if target == "next" else "-DNETCHESSZX_HIGH_SCRATCH",
            f"-I={ROOT.as_posix()}",
        ]
        for s_path, s_cwd in (
            (res_src.name, tdir),
            ("asm/spectrum/shrink_kernels.asm", ROOT),
            ("asm/spectrum/update_bridge.asm", ROOT),
        ):
            r = subprocess.run(
                [*aflags, f"-O={tdir.as_posix()}", s_path],
                cwd=s_cwd,
                capture_output=True,
                text=True,
                check=False,
            )
            assert r.returncode == 0, r.stdout + r.stderr
        res_objs = [
            tdir / "mock_res_only.o",
            tdir / "asm/spectrum/shrink_kernels.o",
            tdir / "asm/spectrum/update_bridge.o",
        ]
        lres = subprocess.run(
            [
                zcc,
                "+zx",
                "-vn",
                "-clib=sdcc_iy",
                "--no-crt",
                "-m",
                "-Cl-r0xC000",
                *(o.as_posix() for o in res_objs),
                "-o",
                res_bin.as_posix(),
            ],
            cwd=tdir,
            capture_output=True,
            text=True,
            check=False,
        )
        assert lres.returncode == 0, lres.stdout + lres.stderr
        assert res_bin.stat().st_size > 200, "merged mock_res.bin unexpectedly tiny"
        res_map = tdir / "mock_res.map"
        syms = parse_map(res_map)

        bdir = work / f"upd_{target}"
        cmd = [
            sys.executable,
            str(ROOT / "tools/build_updater.py"),
            "--target",
            target,
            "--map",
            str(res_map),
            "--build-dir",
            str(bdir),
            "--version",
            "1.6.1",
            "--update-host",
            "updates.test",
            "--update-port",
            "80",
            "--update-path",
            "/updates",
            "--zcc",
            zcc,
            "--z80asm",
            z80asm,
        ]
        if target == "classic":
            classic_bin = bdir / "classic_updater.bin"
            cmd += ["--out-classic", str(classic_bin)]
        else:
            cmd += [
                "--out-fetch",
                str(bdir / "fetch.bin"),
                "--out-check",
                str(bdir / "check.bin"),
                "--out-verify",
                str(bdir / "verify.bin"),
            ]
        bres = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=False)
        assert bres.returncode == 0, bres.stdout + bres.stderr

        out[target] = {
            "res_bin": res_bin.read_bytes(),
            "syms": syms,
            "classic_bin": (bdir / "classic_updater.bin").read_bytes() if target == "classic" else None,
            "pages": {
                78: (bdir / "fetch.bin").read_bytes(),
                79: (bdir / "check.bin").read_bytes(),
                80: (bdir / "verify.bin").read_bytes(),
            }
            if target == "next"
            else None,
        }
    return out


def install_z80n_nextreg_traps(
    mem: bytearray,
    lo: int,
    hi: int,
    cpu: z80.Z80Machine,
    handlers: dict[int, callable],
    callback,
) -> None:
    """Clear old [lo, hi) traps and register breakpoints for Z80N NEXTREG opcodes."""
    for addr in [a for a, cb in handlers.items() if lo <= a < hi and cb is callback]:
        handlers.pop(addr, None)
        cpu.clear_breakpoint(addr)
    i = lo
    while i < hi - 2:
        if (
            mem[i] == 0xED
            and mem[i + 1] in (0x91, 0x92)
            and mem[i + 2] in (0x02, 0x07, 0x15, 0x50, 0x51, 0x52, 0x53, 0x54, 0x55, 0x56, 0x57, 0x68, 0x69, 0x6B)
        ):
            addr = i
            if addr not in handlers:
                handlers[addr] = callback
                cpu.set_breakpoint(addr)
        i += 1


def run_scenario(
    bundle: dict[str, object],
    *,
    target: str,
    initial_fs: dict[str, bytes],
    responses: dict[str, tuple[int, bytes]],
    keys: list[int] | None = None,
    break_after_chunks: int | None = None,
    break_during_fast_switch: bool = False,
    any_key_after: int = 1,
    style: str = "at17",
    empty_poll_mode: str = "ok",
    truncate_at: int | None = None,
    fail_rename_at: int | None = None,
    fail_write_at: int | None = None,
    next_flow_on: bool = True,
    reject_fast_baud: bool = False,
    drop_pings: tuple[int, ...] = (),
    no_closed_after_body: bool = False,
    manual_mode: int | None = None,
    call_take_notice: bool = False,
    initial_boot_state: int = 0,
    classic_tap_entry: int | None = None,
    drip_bytes: int = 256,
    pre_pump_ring: bool = False,
    classic_128k: int = 2,
    mounted_tap: str = "SHATRANJ.tap",
    frames_per_chunk: int = 0,
    delay_rx_polls: int = 0,
    inject_next_rx_err_chunk: int | None = None,
    already_after_rx_err: bool = False,
) -> dict[str, object]:
    syms: dict[str, int] = bundle["syms"]  # type: ignore[assignment]
    res_bin: bytes = bundle["res_bin"]  # type: ignore[assignment]
    next_mode = target == "next"

    cpu = z80.Z80Machine()
    cpu.set_memory_block(0xC000, res_bin)
    mem = cpu.memory
    mem[syms["upd_boot_state"]] = initial_boot_state
    if not next_mode:
        mem[syms["_spectrum_classic_128k"]] = classic_128k
        cpu.set_memory_block(syms["_asset_filename"], mounted_tap.encode("ascii") + b"\0")

    # IM1 vector: EI; RETI
    mem[0x0038] = 0xFB
    mem[0x0039] = 0xED
    mem[0x003A] = 0x4D
    mem[0x5C78] = 0
    mem[0x5C79] = 0
    mem[syms["_uart_ring_head"]] = 0
    mem[syms["_uart_ring_tail"]] = 0

    nextregs: dict[int, int] = {
        0x07: 0,
        0x15: 0,
        0x50: 0xFF,
        0x51: 32,
        0x52: 10,
        0x53: 11,
        0x54: 4,
        0x55: 5,
        0x56: 0,
        0x57: 1,
        0x68: 0,
        0x69: 0,
        0x6B: 0,
    }
    pages: dict[int, bytearray] = {}
    cur_e3 = 0
    div_bank14 = bytearray(8192)
    div_sig_sentinel = bytes([0x3C] * 0x220)
    rom2000_sentinel = bytes([0xA5] * 8192)
    if next_mode:
        pages[0] = bytearray(mem[0xC000:0xE000])
        pages[1] = bytearray(mem[0xE000:0x10000])
        pages[0xFF] = bytearray(mem[0x2000:0x4000])
        for pno, pbytes in bundle["pages"].items():  # type: ignore[union-attr]
            buf_p = bytearray(8192)
            buf_p[: len(pbytes)] = pbytes
            pages[pno] = buf_p
    else:
        div_bank14[0x1DE0:] = div_sig_sentinel
        mem[0x2000:0x4000] = rom2000_sentinel
    speed_history: list[int] = []
    ports_out: list[tuple[int, int]] = []
    break_active = False
    chunk_count = 0
    halt_count = 0
    rebooted = False
    relaunched = False
    relaunch_state: dict[str, object] = {}
    logs_reset = False
    panel_lines: list[tuple[int, str]] = []
    clear_tail_calls: list[int] = []
    ikkle_calls: list[tuple[int, int, int, str]] = []
    notices: list[tuple[str, int]] = []
    vram_snap: dict[str, object] = {}
    key_queue = list(keys) if keys is not None else ([ord("y")] if manual_mode == 2 else [])

    fpga_baud = 115200
    restore_waits = 0
    next_uart_sel = 0x30
    classic_uart_reg = 0xC7
    rx_delay_rem = 0
    next_rx_err_armed = False

    def on_chunk(path: str, _sent: int, _total: int) -> None:
        nonlocal chunk_count, break_active, next_rx_err_armed
        if not path.startswith("/updates/1.6.2/"):
            return
        chunk_count += 1
        if frames_per_chunk:
            advance_frames(frames_per_chunk)
        if break_after_chunks is not None and chunk_count >= break_after_chunks:
            break_active = True
        if inject_next_rx_err_chunk is not None and chunk_count == inject_next_rx_err_chunk:
            next_rx_err_armed = True
            if already_after_rx_err:
                esp.already_connected_once = True

    esp = MockEspAt(
        host="updates.test",
        port=80,
        responses=responses,
        style=style,
        empty_poll_mode=empty_poll_mode,
        truncate_at=truncate_at,
        drip_bytes=drip_bytes,
        reject_fast_baud=reject_fast_baud,
        drop_pings=drop_pings,
        no_closed_after_body=no_closed_after_body,
        on_chunk_sent=on_chunk,
    )
    fs = MockEsxFs(
        initial_fs,
        fail_rename_at=fail_rename_at,
        fail_write_at=fail_write_at,
        tapein_attached=None if next_mode else mounted_tap,
    )

    def advance_frames(delta: int = 1) -> None:
        v = (mem[0x5C78] | (mem[0x5C79] << 8)) + delta
        mem[0x5C78] = v & 0xFF
        mem[0x5C79] = (v >> 8) & 0xFF

    def pop_ret() -> int:
        lo = mem[cpu.sp]
        hi = mem[cpu.sp + 1]
        cpu.sp = (cpu.sp + 2) & 0xFFFF
        return lo | (hi << 8)

    def uart_rx_available() -> bool:
        return bool(esp.rx_queue) and (not next_mode or esp.baud == fpga_baud)

    ring_addr = syms["_uart_ring"]
    head_addr = syms["_uart_ring_head"]
    tail_addr = syms["_uart_ring_tail"]

    def ring_has_data() -> bool:
        return mem[head_addr] != mem[tail_addr]

    def ring_pop() -> int:
        h = mem[head_addr]
        val = mem[ring_addr + h]
        mem[head_addr] = (h + 1) & 0xFF
        return val

    def ring_push_from_esp(max_bytes: int) -> None:
        if not uart_rx_available():
            return
        for _ in range(max_bytes):
            if not esp.rx_queue:
                break
            t = mem[tail_addr]
            nxt = (t + 1) & 0xFF
            if nxt == mem[head_addr]:
                break
            mem[ring_addr + t] = esp.rx_queue.pop(0)
            mem[tail_addr] = nxt

    bp_handlers: dict[int, callable] = {}
    bank0_handlers: dict[int, callable] = {}

    done = syms["test_done"]

    def get_page(page: int) -> bytearray:
        if page not in pages:
            pages[page] = bytearray(8192)
        return pages[page]

    def remap_mmu(slot: int, page: int) -> None:
        reg = 0x50 + slot
        old_page = nextregs.get(reg, 0xFF)
        base = slot * 0x2000
        if old_page != 0xFF:
            get_page(old_page)[:] = mem[base : base + 0x2000]
        nextregs[reg] = page
        if page != 0xFF:
            mem[base : base + 0x2000] = get_page(page)
        elif slot == 1:
            mem[base : base + 0x2000] = get_page(0xFF)
        if slot == 3:
            install_z80n_nextreg_traps(
                mem, 0x6000, 0x8000, cpu, bp_handlers, on_nextreg_op
            )
        elif slot == 6:
            if page == 0:
                for addr in [a for a, cb in bp_handlers.items() if 0xC000 <= a < 0xE000 and cb is on_nextreg_op]:
                    bp_handlers.pop(addr, None)
                    cpu.clear_breakpoint(addr)
                for addr, cb in bank0_handlers.items():
                    bp_handlers[addr] = cb
                    cpu.set_breakpoint(addr)
                cpu.set_breakpoint(done)
            else:
                for addr in bank0_handlers:
                    bp_handlers.pop(addr, None)
                    cpu.clear_breakpoint(addr)
                cpu.clear_breakpoint(done)

    def h_rel_stub_enter() -> None:
        bp_handlers.pop(0xC000, None)
        cpu.clear_breakpoint(0xC000)
        install_z80n_nextreg_traps(
            mem, 0xC000, 0xC800, cpu, bp_handlers, on_nextreg_op
        )
        if 0xC000 in bp_handlers:
            bp_handlers[0xC000]()

    def h_nex_relaunch() -> None:
        nonlocal relaunched
        nex_pc = cpu.pc
        for slot in range(1, 8):
            pg = nextregs.get(0x50 + slot, 0xFF)
            if pg != 0xFF:
                base = slot * 0x2000
                get_page(pg)[:] = mem[base : base + 0x2000]
        relaunched = True
        relaunch_state.update(
            {
                "pc": nex_pc,
                "sp": cpu.sp,
                "iy": cpu.iy,
                "mmu": {r: nextregs[r] for r in range(0x50, 0x58)},
                "speed": nextregs[0x07],
                "sprites": nextregs[0x15],
                "tilemap": nextregs[0x6B],
                "bank5": bytes(get_page(10) + get_page(11)),
                "pages": {k: bytes(v) for k, v in pages.items()},
            }
        )
        bp_handlers.pop(nex_pc, None)
        cpu.clear_breakpoint(nex_pc)
        cpu.pc = syms["test_done"]

    def h_rel_tramp_enter() -> None:
        nex_pc = mem[0x5B00 + 19] | (mem[0x5B00 + 20] << 8)
        bp_handlers.pop(0x5B00, None)
        cpu.clear_breakpoint(0x5B00)
        bp_handlers[nex_pc] = h_nex_relaunch
        cpu.set_breakpoint(nex_pc)
        install_z80n_nextreg_traps(
            mem, 0x5B00, 0x5B20, cpu, bp_handlers, on_nextreg_op
        )
        if 0x5B00 in bp_handlers:
            bp_handlers[0x5B00]()

    def on_nextreg_op() -> None:
        nonlocal rebooted
        if mem[cpu.pc] != 0xED:
            cpu.step_over_breakpoint()
            return
        op = mem[cpu.pc + 1]
        reg = mem[cpu.pc + 2]
        handled = (0x02, 0x07, 0x15, 0x50, 0x51, 0x52, 0x53, 0x54, 0x55, 0x56, 0x57, 0x68, 0x69, 0x6B)
        if op in (0x91, 0x92) and reg in handled:
            val = mem[cpu.pc + 3] if op == 0x91 else cpu.a
            step_len = 4 if op == 0x91 else 3
            if 0x50 <= reg <= 0x57:
                remap_mmu(reg - 0x50, val)
                if reg == 0x56 and val == 82:
                    bp_handlers[0xC000] = h_rel_stub_enter
                    cpu.set_breakpoint(0xC000)
                    bp_handlers[0x5B00] = h_rel_tramp_enter
                    cpu.set_breakpoint(0x5B00)
            else:
                nextregs[reg] = val
                if reg == 0x07:
                    speed_history.append(val & 3)
                elif reg == 0x15 and 0xC000 <= cpu.pc < 0xC800:
                    vram_snap["restart_bar_scan"] = {
                        s: bytes(mem[0x48F2 + s * 256 : 0x4900 + s * 256])
                        for s in (3, 4)
                    }
                elif reg == 0x02 and val == 0x01:
                    rebooted = True
                    cpu.pc = syms["test_done"]
                    return
            cpu.pc = (cpu.pc + step_len) & 0xFFFF
        else:
            cpu.step_over_breakpoint()

    if next_mode:
        install_z80n_nextreg_traps(
            mem, 0xC000, 0xC000 + len(res_bin), cpu, bp_handlers, on_nextreg_op
        )
    else:
        classic_bytes: bytes = bundle["classic_bin"]  # type: ignore[assignment]
        assert len(classic_bytes) <= 9472

        def h_ovl_dat_read() -> None:
            assert cpu.hl == 0x8300
            assert cpu.de == 0x9000
            mem[0x6380:0x63C0] = b"\x5A" * 64
            mem[0x9000 : 0x9000 + len(classic_bytes)] = classic_bytes
            cpu.f &= ~0x01
            cpu.pc = pop_ret()

        bp_handlers[syms["ovl_dat_read"]] = h_ovl_dat_read
        bp_handlers[syms["computer_prepare_window"]] = lambda: setattr(cpu, "pc", pop_ret())
        bp_handlers[syms["computer_restore_window"]] = lambda: setattr(cpu, "pc", pop_ret())

        def h_reboot_classic() -> None:
            nonlocal rebooted
            assert cur_e3 == 0, f"DivMMC E3 active on Classic reboot: 0x{cur_e3:02x}"
            assert bytes(mem[0x2000:0x4000]) == rom2000_sentinel
            assert bytes(div_bank14[0x1DE0:]) == div_sig_sentinel
            assert bytes(mem[0x6380:0x63C0]) == b"\x5A" * 64, "LDIR overran cr_stub_end into 0x6380..0x63BF"
            assert fs.handles == {}, f"leaked esxDOS handles on Classic fallback: {fs.handles}"
            assert cpu.i == 0
            assert cpu._Z80State__int_mode[0] == 1
            assert cpu.iy == 0x5C3A
            assert (0xE3, 0) in ports_out
            p128 = [p for p in ports_out if p[0] in (0x1FFD, 0x7FFD)]
            if classic_128k == 0:
                assert p128 == [], f"48K should not write 128K paging ports: {p128}"
            elif classic_128k == 1:
                assert p128 == [(0x1FFD, 4), (0x7FFD, 0x10), (0x1FFD, 0), (0x7FFD, 0)], (
                    f"+2A/+3 bad reboot ports: {p128}"
                )
            else:
                assert p128 == [(0x7FFD, 0x10), (0x7FFD, 0)], (
                    f"128K/+2 bad reboot ports: {p128}"
                )
            rebooted = True
            cpu.pc = syms["test_done"]

        bp_handlers[0x0000] = h_reboot_classic
        if classic_tap_entry is not None:
            def h_classic_tap_launch() -> None:
                nonlocal relaunched
                assert cur_e3 == 0, f"DivMMC E3 active on Classic TAP launch: 0x{cur_e3:02x}"
                assert bytes(mem[0x2000:0x4000]) == rom2000_sentinel
                assert bytes(div_bank14[0x1DE0:]) == div_sig_sentinel
                assert bytes(mem[0x6380:0x63C0]) == b"\x5A" * 64, "LDIR overran cr_stub_end into 0x6380..0x63BF"
                assert fs.handles == {}, f"leaked esxDOS handles on TAP launch: {fs.handles}"
                assert (0xE3, 0) in ports_out
                assert cpu.i == 0
                assert cpu._Z80State__int_mode[0] == 1
                assert cpu.iy == 0x5C3A
                assert cpu.iff1 == 0
                assert 0x6700 <= cpu.sp <= 0x67F0, f"bad TAP stub SP=0x{cpu.sp:04x}"
                p128 = [p for p in ports_out if p[0] in (0x1FFD, 0x7FFD)]
                if classic_128k == 0:
                    assert p128 == [], f"48K should not write 128K paging ports: {p128}"
                elif classic_128k == 1:
                    assert p128 == [(0x1FFD, 4), (0x7FFD, 0x10)], (
                        f"+2A/+3 bad TAP launch ports: {p128}"
                    )
                else:
                    assert p128 == [(0x7FFD, 0x10)], f"128K/+2 bad TAP launch ports: {p128}"
                relaunched = True
                relaunch_state.update(
                    {
                        "pc": cpu.pc,
                        "sp": cpu.sp,
                        "iy": cpu.iy,
                        "mem_5aff": mem[0x5AFF],
                        "mem_6800": bytes(mem[0x6800:0x6C00]),
                        "mem_9e2f": bytes(mem[0x9E2F : 0x9E2F + 2500]),
                        "mem_f800": bytes(mem[0xF800:0xF806]),
                    }
                )
                cpu.pc = syms["test_done"]

            bp_handlers[classic_tap_entry] = h_classic_tap_launch

    def h_rst8() -> None:
        if not next_mode:
            assert cur_e3 == 0, f"DivMMC E3 active across rst 8: 0x{cur_e3:02x}"
        fs.handle_rst8(cpu, next_mode, nextregs)

    bp_handlers[0x0008] = h_rst8

    def h_frame_wait() -> None:
        nonlocal restore_waits
        if next_mode:
            assert nextregs.get(0x51) == 32, f"frame_wait MMU1={nextregs.get(0x51):#x}"
            if fpga_baud == 921600 and esp.baud == 115200:
                restore_waits += 1
        advance_frames(1)
        cpu.pc = pop_ret()

    def h_uart_send_string() -> None:
        assert not next_mode or esp.baud == fpga_baud, (esp.baud, fpga_baud, esp.at_log)
        p = cpu.hl
        while mem[p] != 0:
            esp.send_byte(mem[p])
            p += 1
        cpu.l = 1
        cpu.pc = pop_ret()

    def h_uart_send_bytes() -> None:
        p = mem[cpu.sp + 2] | (mem[cpu.sp + 3] << 8)
        n = mem[cpu.sp + 4]
        for k in range(n):
            esp.send_byte(mem[p + k])
        cpu.l = 1
        cpu.pc = pop_ret()

    def h_uart_send_crlf() -> None:
        nonlocal rx_delay_rem
        esp.send_byte(13)
        esp.send_byte(10)
        if delay_rx_polls > 0:
            rx_delay_rem = delay_rx_polls
        if pre_pump_ring:
            ring_push_from_esp(17)
        cpu.l = 1
        cpu.pc = pop_ret()

    def h_uart_ready() -> None:
        nonlocal rx_delay_rem
        assert not (fpga_baud == 921600 and esp.baud == 115200), "polled at the old rate during restore"
        if rx_delay_rem > 0:
            rx_delay_rem -= 1
            cpu.l = 0
        else:
            cpu.l = 1 if (ring_has_data() or uart_rx_available()) else 0
        cpu.pc = pop_ret()

    def h_uart_read() -> None:
        if ring_has_data():
            b = ring_pop()
        elif uart_rx_available():
            b = esp.rx_queue.pop(0)
        else:
            b = 0
        if pre_pump_ring and b in (10, ord(":")):
            ring_push_from_esp(13)
        cpu.l = b
        cpu.pc = pop_ret()

    def record_notice(addr: int, is_error: int) -> None:
        nonlocal break_active, halt_count
        text = read_cstr(mem, addr, 40)
        assert len(text) <= 28, f"notice too wide ({len(text)} chars): {text!r}"
        notices.append((text, is_error))
        if text == "PRESS ANY KEY TO RESTART":
            vram_snap.update(
                {
                    "vram_sep": bytes(mem[0x4892:0x48A0]),
                    "attr_sep": bytes(mem[0x5992:0x59A0]),
                    "bar_scan": {
                        s: bytes(mem[0x48F2 + s * 256 : 0x4900 + s * 256])
                        for s in range(8)
                    },
                    "attr_bar": bytes(mem[0x59F2:0x5A00]),
                }
            )
        if "PRESS KEY" in text or "PRESS ANY KEY" in text or "MANUAL UPDATE" in text:
            break_active = False
            halt_count = 0

    def h_info_line() -> None:
        row = mem[cpu.hl]
        text = read_cstr(mem, (cpu.hl + 1) & 0xFFFF, 40)
        assert len(text) <= 27, f"info line too wide ({len(text)} chars): {text!r}"
        panel_lines.append((row, text))
        cpu.pc = pop_ret()

    def h_render_ikkle_at() -> None:
        row = mem[cpu.hl]
        col = mem[(cpu.hl + 1) & 0xFFFF]
        attr = mem[(cpu.hl + 2) & 0xFFFF]
        text = read_cstr(mem, (cpu.hl + 3) & 0xFFFF, 40)
        ikkle_calls.append((row, col, attr, text))
        cpu.pc = pop_ret()

    def h_gui_notify() -> None:
        addr = mem[cpu.sp + 2] | (mem[cpu.sp + 3] << 8)
        is_err = mem[cpu.sp + 4]
        record_notice(addr, is_err)
        cpu.pc = pop_ret()

    def h_gui_notify_persistent() -> None:
        record_notice(cpu.hl, 0)
        cpu.pc = pop_ret()

    def h_gui_reset_logs() -> None:
        nonlocal logs_reset
        logs_reset = True
        cpu.pc = pop_ret()

    def h_input_poll_event() -> None:
        cpu.l = key_queue.pop(0) if key_queue else 0
        cpu.h = 0
        cpu.pc = pop_ret()

    bp_handlers[syms["_spectrum_frame_wait"]] = h_frame_wait
    bp_handlers[syms["_spectrum_net_runtime_wait_frame_plain"]] = h_frame_wait
    bp_handlers[syms["_spectrum_uart_send_string"]] = h_uart_send_string
    bp_handlers[syms["_spectrum_uart_send_bytes"]] = h_uart_send_bytes
    bp_handlers[syms["_spectrum_uart_send_crlf"]] = h_uart_send_crlf
    bp_handlers[syms["_spectrum_uart_ready"]] = h_uart_ready
    bp_handlers[syms["_spectrum_uart_read"]] = h_uart_read
    if next_mode:
        bp_handlers[syms["_spectrum_uart_error"]] = lambda: (
            setattr(cpu, "l", mem[syms["_net_uart_rx_error"]]),
            setattr(cpu, "pc", pop_ret()),
        )

        def h_uart_flush() -> None:
            frames = cpu.hl
            mem[head_addr] = mem[tail_addr]
            if esp.baud == fpga_baud:
                esp.rx_queue.clear()
            mem[syms["_net_uart_rx_error"]] = 0
            advance_frames(frames)
            cpu.pc = pop_ret()

        def h_nextreg_read() -> None:
            cpu.a = nextregs.get(cpu.a, 0)
            cpu.pc = pop_ret()

        def h_uart_set_baud() -> None:
            nonlocal fpga_baud, restore_waits
            fpga_baud = 115200 if cpu.hl == syms["uart_baud_115200"] else 921600
            if fpga_baud == 115200:
                assert restore_waits == 2, restore_waits
                restore_waits = 0
            cpu.pc = pop_ret()

        bp_handlers[syms["_spectrum_uart_flush"]] = h_uart_flush
        bp_handlers[syms["nextreg_read"]] = h_nextreg_read
        bp_handlers[syms["uart_set_baud"]] = h_uart_set_baud

    bp_handlers[syms["_spectrum_info_line"]] = h_info_line
    bp_handlers[syms["_spectrum_info_clear_tail"]] = lambda: (
        clear_tail_calls.append(cpu.l),
        setattr(cpu, "pc", pop_ret()),
    )
    bp_handlers[syms["_spectrum_render_ikkle_at"]] = h_render_ikkle_at
    bp_handlers[syms["_spectrum_gui_notify"]] = h_gui_notify
    bp_handlers[syms["_spectrum_gui_notify_persistent"]] = h_gui_notify_persistent
    bp_handlers[syms["_spectrum_gui_reset_logs"]] = h_gui_reset_logs
    bp_handlers[syms["_spectrum_input_poll_event"]] = h_input_poll_event
    bp_handlers[syms["_spectrum_input_flush_until_release"]] = lambda: setattr(cpu, "pc", pop_ret())

    for addr in bp_handlers:
        cpu.set_breakpoint(addr)
    if next_mode:
        bank0_handlers.update(
            {a: cb for a, cb in bp_handlers.items() if 0xC000 <= a < 0xE000}
        )
    cpu.set_breakpoint(syms["test_done"])

    def on_input(port: int) -> int:
        nonlocal next_rx_err_armed
        p16 = port & 0xFFFF
        if next_mode:
            if p16 == 0x153B:
                return next_uart_sel
            if p16 == 0x163B:
                return 0x38 if next_flow_on else 0x18
            if p16 == 0x133B:
                if next_rx_err_armed:
                    next_rx_err_armed = False
                    return 0x44  # framing + overflow error
                return 0x01 if uart_rx_available() else 0x00
            if p16 == 0x143B:
                return esp.rx_queue.pop(0) if uart_rx_available() else 0x00
        else:
            if p16 == 0xFD3B:
                if classic_uart_reg == 0xC7:
                    return 0x80 if uart_rx_available() else 0x00
                if classic_uart_reg == 0xC6:
                    return esp.rx_queue.pop(0) if uart_rx_available() else 0x00
        if (port & 0xFF) == 0xFE:
            hi = (port >> 8) & 0xFF
            # Only hold BREAK while the ESP has switched but the FPGA hasn't.
            switching = break_during_fast_switch and esp.baud == 921600 and fpga_baud == 115200
            if (break_active or switching) and hi in (0xFE, 0x7F, 0x00):
                return 0xFE
            if hi == 0x00:
                return 0xFE if halt_count > any_key_after else 0xFF
            return 0xFF
        return 0xFF

    def on_output(port: int, val: int) -> None:
        nonlocal next_uart_sel, classic_uart_reg, cur_e3
        p16 = port & 0xFFFF
        p8 = port & 0xFF
        if p8 == 0xE3:
            ports_out.append((0xE3, val))
            if not next_mode:
                if cur_e3 == 0x8E:
                    div_bank14[:] = mem[0x2000:0x4000]
                else:
                    assert bytes(mem[0x2000:0x4000]) == rom2000_sentinel, "0x2000..0x3FFF modified while E3=0"
                assert val in (0x00, 0x8E), f"unexpected Classic E3 write: 0x{val:02x}"
                mem[0x2000:0x4000] = div_bank14 if val == 0x8E else rom2000_sentinel
                cur_e3 = val
        elif p16 in (0x1FFD, 0x7FFD):
            ports_out.append((p16, val))
        elif p16 == 0xFC3B:
            classic_uart_reg = val
        elif p16 == 0x153B:
            next_uart_sel = val & 0x40

    cpu.set_input_callback(on_input)
    cpu.set_output_callback(on_output)

    if call_take_notice:
        cpu.pc = syms["test_take_notice_call"]
    elif manual_mode is None:
        cpu.pc = syms["test_entry_call"]
    else:
        cpu.l = manual_mode & 0xFF
        cpu.pc = syms["test_manual_call"]
    cpu.sp = 0xFF40
    cpu.ix = 0x4321
    cpu.iy = 0x5C3A

    total_ticks = 0
    steps = 0
    while (not (rebooted or relaunched)) and (
        cpu.pc != done or (next_mode and nextregs[0x56] != 0)
    ) and steps < 500000 and total_ticks < 200_000_000:
        if cpu.halted:
            halt_count += 1
            advance_frames(1)
            accepted = cpu.on_handle_active_int()
            assert accepted, f"HALT did not accept INT at pc=0x{cpu.pc:04x}"
        pc = cpu.pc
        if pc in bp_handlers:
            bp_handlers[pc]()
            continue
        cpu.ticks_to_stop = 50000
        reason = cpu.run()
        if reason & cpu._END_OF_FRAME:
            advance_frames(1)
        step_ticks = 50000 - cpu.ticks_to_stop
        if step_ticks <= 0:
            step_ticks = 1
        total_ticks += step_ticks
        steps += 1
        allowed_reasons = cpu._BREAKPOINT_HIT | cpu._TICKS_LIMIT_HIT | cpu._END_OF_FRAME
        if (reason & ~allowed_reasons) != 0 and not cpu.halted:
            raise AssertionError(f"unexpected stop reason={reason} at pc=0x{cpu.pc:04x}")

    assert rebooted or relaunched or (
        cpu.pc == done and (not next_mode or nextregs[0x56] == 0)
    ), f"{target} did not finish: pc=0x{cpu.pc:04x} ticks={total_ticks}"
    if not rebooted and not relaunched:
        assert cpu.sp == 0xFF40, f"{target} SP leaked: 0x{cpu.sp:04x}"
        assert cpu.ix == 0x4321, f"{target} IX clobbered: 0x{cpu.ix:04x}"
        assert cpu.iy == 0x5C3A, f"{target} IY clobbered: 0x{cpu.iy:04x}"
        if manual_mode is not None or ((initial_boot_state & 1) == 0 and not call_take_notice):
            assert logs_reset, "gui logs not reset on setup return"
        else:
            assert not logs_reset, "early-exit path unexpectedly reset gui logs"
        if next_mode:
            assert nextregs.get(0x51) == 32, "Next MMU1 left wrong on exit"
            assert nextregs.get(0x07) == 0, "Next speed not restored on exit"
            assert fpga_baud == 115200, f"Next FPGA baud leaked at {fpga_baud}"
            assert esp.baud == 115200, f"Next ESP baud leaked at {esp.baud}"
        else:
            assert cur_e3 == 0, f"DivMMC E3 left active on exit: 0x{cur_e3:02x}"
            assert bytes(mem[0x2000:0x4000]) == rom2000_sentinel
            assert bytes(div_bank14[0x1DE0:]) == div_sig_sentinel
    return {
        "rebooted": rebooted,
        "relaunched": relaunched,
        "relaunch": relaunch_state,
        "ret_l": cpu.l,
        "boot_state": mem[syms["upd_boot_state"]],
        "fs": {k: bytes(v) for k, v in fs.files.items()},
        "panel_lines": panel_lines,
        "clear_tail_calls": clear_tail_calls,
        "ikkle_calls": ikkle_calls,
        "tapein_closed": fs.tapein_closed,
        "tapein_opened": fs.tapein_opened,
        "tapein_attached": fs.tapein_attached,
        "ciprecvmode": esp.ciprecvmode,
        "next_rx_err": mem[syms["_net_uart_rx_error"]] if next_mode else 0,
        "notices": notices,
        "vram_sep": vram_snap.get("vram_sep", bytes(mem[0x4892:0x48A0])),
        "attr_sep": vram_snap.get("attr_sep", bytes(mem[0x5992:0x59A0])),
        "bar_scan": vram_snap.get(
            "bar_scan",
            {s: bytes(mem[0x48F2 + s * 256 : 0x4900 + s * 256]) for s in range(8)},
        ),
        "attr_bar": vram_snap.get("attr_bar", bytes(mem[0x59F2:0x5A00])),
        "restart_bar_scan": vram_snap.get("restart_bar_scan", {}),
        "at_log": esp.at_log,
        "nextregs": nextregs,
        "speed_history": speed_history,
        "fpga_baud": fpga_baud,
        "esp_baud": esp.baud,
    }


def make_test_classic_tap(
    entry: int = 0x6A40,
    boot_bytes: bytes | None = None,
    zx0_bytes: bytes | None = None,
    bad_zx0_checksum: bool = False,
    code_org: int = 0x9E2F,
) -> tuple[bytes, bytes, bytes, bytes]:
    intro = bytes((0x3E, 0xA5, 0x32, 0xFF, 0x5A, 0xC9))  # LD A,0xA5; LD (0x5AFF),A; RET
    if boot_bytes is None:
        boot_bytes = bytes((i * 17 + 5) & 0xFF for i in range(0x400))
    if zx0_bytes is None:
        zx0_bytes = bytes((i * 29 + 7) & 0xFF for i in range(2500))
    loader = basic_loader(0x67FF, 3, entry, 0xF800)
    basic_hdr = tape_header(0, "Loader", len(loader), 10, len(loader))
    zx0_pair = bytearray(code_pair("ZX0", zx0_bytes, code_org))
    if bad_zx0_checksum:
        zx0_pair[-1] ^= 0x55
    tap = (
        tap_block(0, basic_hdr)
        + tap_block(0xFF, loader)
        + code_pair("INTRO", intro, 0xF800)
        + code_pair("BOOT", boot_bytes, 0x6800)
        + bytes(zx0_pair)
    )
    return tap, intro, boot_bytes, zx0_bytes


def make_minimal_nex(
    bank5: bytes, bank12: bytes, *, pc: int = 0x7000, sp: int = 0xFF58
) -> bytes:
    assert len(bank5) == 16384 and len(bank12) == 16384
    hdr = bytearray(512)
    hdr[0:4] = b"Next"
    hdr[4:8] = b"V1.1"
    hdr[8] = 1
    hdr[9] = 2
    hdr[12:14] = sp.to_bytes(2, "little")
    hdr[14:16] = pc.to_bytes(2, "little")
    hdr[18 + 5] = 1
    hdr[18 + 12] = 1
    return bytes(hdr) + bank5 + bank12


def make_manifest(version: str, files: list[tuple[str, bytes]]) -> bytes:
    lines = ["SHATRANJ-UPD 1", f"V {version}"]
    for name, data in files:
        lines.append(f"F {name} {len(data)} {hashlib.sha256(data).hexdigest()}")
    return ("\n".join(lines) + "\n").encode("ascii")


def test_about_update_toggle(work: Path) -> None:
    about_harness = """
SECTION code_user
PUBLIC test_start, test_done
PUBLIC _spectrum_gui_notify_persistent, _spectrum_input_poll_event
PUBLIC _spectrum_input_flush_until_release, _spectrum_frame_wait
PUBLIC _spectrum_uart_background_pump
PUBLIC ovl_close_overlay_file, ovl_read_chunked, pixel_down_hl
PUBLIC _spectrum_game_stats, _netchesszx_session_state, _spectrum_journal_pend
PUBLIC _netchesszx_local_color, _netchesszx_board_light_attr
PUBLIC _spectrum_render_fileui_frame, _spectrum_render_ikkle_abs_at
PUBLIC _spectrum_append_u16, _spectrum_gui_about_visible_state, asset_filename
EXTERN _about_update_toggle_ovl_entry

test_start:
    ld iy, 0x5c3a
    ld ix, 0x4321
    call _about_update_toggle_ovl_entry
test_done:
    nop

_spectrum_gui_notify_persistent:
    ret
_spectrum_input_poll_event:
    ret
_spectrum_input_flush_until_release:
    ret
_spectrum_frame_wait:
    ret
_spectrum_uart_background_pump:
    ret
ovl_close_overlay_file:
    ret
ovl_read_chunked:
    ret
pixel_down_hl:
    ret
_spectrum_render_fileui_frame:
    ret
_spectrum_render_ikkle_abs_at:
    ret
_spectrum_append_u16:
    ret
_spectrum_game_stats:
_netchesszx_session_state:
_spectrum_journal_pend:
_netchesszx_local_color:
_netchesszx_board_light_attr:
_spectrum_gui_about_visible_state:
    DEFS 4
asset_filename:
    DEFM "SHATRANJ.TAP", 0
"""
    z80asm = required_tool("z88dk-z80asm")
    for tgt, org, extra in (
        ("classic", 0x6800, ("-DNETCHESSZX_CLASSIC_BOOT", "-DNETCHESSZX_SDCC_IY", "-DNETCHESSZX_UPDATE_ENABLED=1")),
        ("next", 0x6000, ("-DNETCHESSZX_NEXT_BANKING", "-DNETCHESSZX_SDCC_IY", "-DNETCHESSZX_UPDATE_ENABLED=1")),
    ):
        tdir = work / f"about_tog_{tgt}"
        tdir.mkdir(parents=True, exist_ok=True)
        hpath = tdir / "h.asm"
        hpath.write_text(about_harness, encoding="ascii")
        out_bin = tdir / "t.bin"
        res = subprocess.run(
            [z80asm, "-b", "-m", f"-r={org}", *extra, f"-I={ROOT}", "-O=.", f"-o={out_bin.name}",
             str(hpath), str(ROOT / "asm/overlay/about/entry_about.asm")],
            cwd=tdir, capture_output=True, text=True, check=False,
        )
        assert res.returncode == 0, res.stdout + res.stderr
        img = out_bin.read_bytes()
        assert len(img) <= (2048 if tgt == "classic" else 8192), f"{tgt} ABOUT too big: {len(img)}"
        syms = parse_map(out_bin.with_suffix(".map"))
        next_mode = tgt == "next"

        for init_files, keys, exp_has, exp_notices, exp_pumps in (
            ({}, [ord("n")], False, ["DISABLE BOOT UPDATE? Y/N", ""], 0),
            ({}, [0x8A], False, ["DISABLE BOOT UPDATE? Y/N", ""], 0),
            ({}, [0, ord("Y")], True, ["DISABLE BOOT UPDATE? Y/N", "BOOT UPDATE DISABLED", ""], 36),
            ({"SHATNOUP": b""}, [0, ord("y")], False, ["ENABLE BOOT UPDATE? Y/N", "BOOT UPDATE ENABLED", ""], 36),
        ):
            cpu = z80.Z80Machine()
            cpu.set_memory_block(org, img)
            mem = cpu.memory
            mem[0x0038], mem[0x0039], mem[0x003A] = 0xFB, 0xED, 0x4D
            nextregs = {0x51: 32}
            fs = MockEsxFs(init_files)
            notices: list[str] = []
            kq = list(keys)
            ovl_closed = 0
            pumps = 0
            flushed = 0
            bp: dict[int, callable] = {}

            def pop_ret() -> int:
                v = mem[cpu.sp] | (mem[cpu.sp + 1] << 8)
                cpu.sp = (cpu.sp + 2) & 0xFFFF
                return v

            def on_nextreg() -> None:
                reg = mem[cpu.pc + 2]
                assert reg == 0x51
                nextregs[0x51] = mem[cpu.pc + 3]
                cpu.pc = (cpu.pc + 4) & 0xFFFF

            if next_mode:
                install_z80n_nextreg_traps(mem, org, org + len(img), cpu, bp, on_nextreg)
            bp[0x0008] = lambda: fs.handle_rst8(cpu, next_mode, nextregs)

            def h_close() -> None:
                nonlocal ovl_closed
                ovl_closed += 1
                cpu.pc = pop_ret()

            def h_notify() -> None:
                notices.append(read_cstr(mem, cpu.hl, 40))
                cpu.pc = pop_ret()

            def h_poll() -> None:
                cpu.l = kq.pop(0) if kq else 0
                cpu.h = 0
                cpu.pc = pop_ret()

            def h_flush() -> None:
                nonlocal flushed
                flushed += 1
                cpu.pc = pop_ret()

            def h_pump() -> None:
                nonlocal pumps
                pumps += 1
                cpu.pc = pop_ret()

            bp[syms["ovl_close_overlay_file"]] = h_close
            bp[syms["_spectrum_gui_notify_persistent"]] = h_notify
            bp[syms["_spectrum_input_poll_event"]] = h_poll
            bp[syms["_spectrum_input_flush_until_release"]] = h_flush
            bp[syms["_spectrum_frame_wait"]] = lambda: setattr(cpu, "pc", pop_ret())
            bp[syms["_spectrum_uart_background_pump"]] = h_pump
            for a in bp:
                cpu.set_breakpoint(a)
            cpu.set_breakpoint(syms["test_done"])
            cpu.pc = syms["test_start"]
            cpu.sp = 0xFF40
            for _ in range(10000):
                if cpu.pc == syms["test_done"]:
                    break
                if cpu.pc in bp:
                    bp[cpu.pc]()
                    continue
                cpu.ticks_to_stop = 50000
                cpu.run()
            assert cpu.pc == syms["test_done"], f"{tgt} toggle stuck at 0x{cpu.pc:04x}"
            assert cpu.ix == 0x4321 and cpu.iy == 0x5C3A and cpu.sp == 0xFF40
            assert fs.handles == {}
            assert ("SHATNOUP" in fs.files) == exp_has
            assert notices == exp_notices, f"{tgt} notices={notices} != {exp_notices}"
            assert flushed == 1 and pumps == exp_pumps, f"{tgt} flushed={flushed} pumps={pumps}"
            if next_mode:
                assert nextregs[0x51] == 32
            else:
                assert ovl_closed == 1


def test_taboption_info_update(work: Path) -> None:
    harness = """
SECTION code_user
PUBLIC test_start, test_done, called_id
PUBLIC _spectrum_gui_about_visible_state, _spectrum_render_menu
PUBLIC _netchesszx_setup_nav_key_alias, _spectrum_frame_wait
PUBLIC _spectrum_uart_background_pump
PUBLIC _fileui_open, _fileui_load_open, _menu_disconnect, _menu_reset
PUBLIC _menu_takeback, _menu_draw, _menu_resign, _menu_note, _menu_flip
PUBLIC _menu_theme, _menu_asset, _menu_hints, _menu_view, _game_stats_open
PUBLIC _help_open, _about_open, _update_toggle_open
PUBLIC _spectrum_audio_cue, _spectrum_gui_notify_msg
PUBLIC _netchesszx_audio_mute, _setup_restart_requested
INCLUDE "ui_layout.inc"

test_start:
    ld iy, 0x5c3a
    ld sp, 0xff00
    call _taboption_set_menu            ; HL = menu descriptor
    ld a, 1
    ld (taboption_visible_addr), a
    ld a, 5
    ld (taboption_focus_addr), a        ; INFO tab
    ld a, (item_seed)
    ld (taboption_item_addr), a
    ld a, (key_seed)
    ld l, a
    call _spectrum_gui_handle_menu_key
test_done:
    nop

called_id: DEFB 0
item_seed: DEFB 1
key_seed: DEFB 13
_spectrum_gui_about_visible_state: DEFB 0
_netchesszx_audio_mute: DEFB 0
_setup_restart_requested: DEFB 0
_spectrum_render_menu:
_netchesszx_setup_nav_key_alias:
_spectrum_frame_wait:
_spectrum_uart_background_pump:
_fileui_open:
_fileui_load_open:
_menu_disconnect:
_menu_reset:
_menu_takeback:
_menu_draw:
_menu_resign:
_menu_note:
_menu_flip:
_menu_theme:
_menu_asset:
_menu_hints:
_menu_view:
_game_stats_open:
_spectrum_audio_cue:
_spectrum_gui_notify_msg:
    ret
_help_open:
    ld a, 1
    ld (called_id), a
    ret
_update_toggle_open:
    ld a, 2
    ld (called_id), a
    ret
_about_open:
    ld a, 3
    ld (called_id), a
    ret
INCLUDE "asm/spectrum/timer_roll.asm"
"""
    tdir = work / "tabopt_info"
    tdir.mkdir(parents=True, exist_ok=True)
    hpath = tdir / "h.asm"
    hpath.write_text(harness, encoding="ascii")
    out_bin = tdir / "t.bin"
    res = subprocess.run(
        [required_tool("z88dk-z80asm"), "-b", "-m", "-r=0x8000",
         "-DNETCHESSZX_BOARD_3D", "-DNETCHESSZX_UPDATE_ENABLED=1",
         f"-I={ROOT / 'build'}", f"-I={ROOT}", "-O=.", f"-o={out_bin.name}", str(hpath)],
        cwd=tdir, capture_output=True, text=True, check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    img = out_bin.read_bytes()
    syms = parse_map(out_bin.with_suffix(".map"))
    for menu_sym, first, callbacks in (
        ("_taboption_menu", 12, (1, 3)),  # DIRECT/MQTT: HELP, ABOUT
        ("_taboption_computer_menu", 20, (1, 2, 3)),
    ):
        menu_addr = syms[menu_sym]
        desc_off = menu_addr - 0x8000
        assert img[desc_off + 12] == first * 8 + len(callbacks), menu_sym
        labels_off = syms["taboption_cpu_labels"] - 0x8000
        assert img[labels_off + 20 : labels_off + 35] == b"HELP UPDATABOUT"
        for item, exp_cb in enumerate(callbacks, start=1):
            cpu = z80.Z80Machine()
            cpu.set_memory_block(0x8000, img)
            mem = cpu.memory
            mem[syms["item_seed"]] = item
            mem[syms["key_seed"]] = 13
            mem[syms["called_id"]] = 0
            cpu.hl = menu_addr
            cpu.pc = syms["test_start"]
            cpu.set_breakpoint(syms["test_done"])
            for _ in range(1000):
                if cpu.pc == syms["test_done"]:
                    break
                cpu.ticks_to_stop = 20000
                cpu.run()
            assert cpu.pc == syms["test_done"]
            assert mem[syms["called_id"]] == exp_cb, f"{menu_sym} item {item} called {mem[syms['called_id']]}"


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="upd_z80_") as tmp:
        bundle = build_artifacts(Path(tmp))

        tap_new = b"NEW_TAP_PAYLOAD_" * 160  # 2560 B multi-chunk single Classic TAP
        classic_manifest = make_manifest("1.6.2", [("SHATRANJ.tap", tap_new)])
        classic_resps = {
            "/updates/classic.txt": (200, classic_manifest),
            "/updates/1.6.2/SHATRANJ.tap": (200, tap_new),
        }
        orig_classic = {"SHATRANJ.tap": b"OLD_TAP"}
        full_rail = b"\x0f" + b"\xff" * 13

        # 1. Classic boot check: sets upd_boot_state = 0x83 + V1.6.2 AVAILABLE, no Y/N prompt, no download;
        # second boot call is a zero-UART no-op; take_notice consumes bit 7 once.
        r = run_scenario(
            bundle["classic"],
            target="classic",
            initial_fs=orig_classic,
            responses=classic_resps,
        )
        assert not r["rebooted"] and not r["relaunched"]
        assert r["boot_state"] == 0x83
        assert r["panel_lines"] == [(11, "UPDATES"), (11, "UPDATES OK")]
        assert r["ikkle_calls"] == []
        assert r["notices"] == [("BREAK TO SKIP", 0), ("", 0), ("V1.6.2 AVAILABLE", 0)]
        assert not any("/updates/1.6.2/" in c for c in r["at_log"])
        assert r["fs"] == orig_classic

        r2 = run_scenario(
            bundle["classic"],
            target="classic",
            initial_fs=orig_classic,
            responses=classic_resps,
            initial_boot_state=0x83,
        )
        assert r2["at_log"] == [] and r2["boot_state"] == 0x83

        r_tn1 = run_scenario(
            bundle["classic"],
            target="classic",
            initial_fs=orig_classic,
            responses={},
            initial_boot_state=0x83,
            call_take_notice=True,
        )
        assert r_tn1["ret_l"] == 1 and r_tn1["boot_state"] == 0x03
        r_tn2 = run_scenario(
            bundle["classic"],
            target="classic",
            initial_fs=orig_classic,
            responses={},
            initial_boot_state=0x03,
            call_take_notice=True,
        )
        assert r_tn2["ret_l"] == 0 and r_tn2["boot_state"] == 0x03

        # 2. Classic Row 19 UPDATE install (manual_mode=2) with REAL single TAP
        # (including trailing headerless 0xFF DAT/OVL/NET blocks) + autoloader across +3, 128K, 48K
        tap_prog, intro_code, boot_code, zx0_code = make_test_classic_tap(entry=0x6A40)
        tap_real = tap_prog + tap_block(0xFF, b"PAD" * 8) + tap_block(0xFF, b"DAT_PAYLOAD_" * 20)
        tap_real_manifest = make_manifest("1.6.2", [("SHATRANJ.tap", tap_real)])
        tap_real_resps = {
            "/updates/classic.txt": (200, tap_real_manifest),
            "/updates/1.6.2/SHATRANJ.tap": (200, tap_real),
        }
        for model in (1, 2, 0):
            r = run_scenario(
                bundle["classic"],
                target="classic",
                initial_fs=orig_classic,
                responses=tap_real_resps,
                manual_mode=2,
                classic_128k=model,
                classic_tap_entry=0x6A40,
                style="at17",
                empty_poll_mode="ok",
                pre_pump_ring=(model == 1),
            )
            assert r["relaunched"] and not r["rebooted"]
            assert r["relaunch"]["pc"] == 0x6A40
            assert r["relaunch"]["mem_5aff"] == 0xA5
            assert r["relaunch"]["mem_6800"] == boot_code
            assert r["relaunch"]["mem_9e2f"] == zx0_code
            assert r["relaunch"]["mem_f800"] == intro_code
            assert r["tapein_closed"] == 1
            assert r["tapein_opened"] == 1
            assert r["tapein_attached"] == "SHATRANJ.tap"
            assert r["fs"] == {"SHATRANJ.tap": tap_real}
            if model == 1:
                assert r["clear_tail_calls"] == [5]
                assert r["ikkle_calls"] == [(11, 37, 0x06, "UPDATE SHATRANJ")]
                assert ("UPDATE SHATRANJ? Y/N", 0) in r["notices"]
                assert ("V1.6.2 AVAILABLE", 0) not in r["notices"]
                assert ("BREAK TO CANCEL", 0) in r["notices"]
                assert all(row in (14, 16) for row, _ in r["panel_lines"])
                assert (14, "DOWNLOADING 100%") in r["panel_lines"]
                assert (14, "VERIFYING 100%") in r["panel_lines"]
                assert (16, "ETA: --m --s") in r["panel_lines"]
                assert (16, "ETA: 00m 00s") in r["panel_lines"]
                assert (16, "") in r["panel_lines"]
                assert r["vram_sep"] == full_rail
                assert r["attr_sep"] == b"\x07" * 14
                assert r["bar_scan"][0] == b"\x00" * 14 and r["bar_scan"][1] == b"\x00" * 14
                assert r["bar_scan"][6] == b"\x00" * 14 and r["bar_scan"][7] == b"\x00" * 14
                assert r["bar_scan"][2] == full_rail and r["bar_scan"][5] == full_rail
                assert r["bar_scan"][3] == full_rail and r["bar_scan"][4] == full_rail
                assert r["attr_bar"] == b"\x06" * 14
                assert (14, "UPDATE 1.6.2 VERIFIED") in r["panel_lines"]
                assert (14, "UPDATE 1.6.2 COMPLETED") in r["panel_lines"]
                assert ("PRESS ANY KEY TO RESTART", 0) in r["notices"]

        # 3. Classic TAP autoloader fallback on corrupt XOR or low CODE org < 0x6800 (across 48K, +3, 128K)
        tap_bad_chk, *_ = make_test_classic_tap(bad_zx0_checksum=True)
        tap_low_org, *_ = make_test_classic_tap(code_org=0x6700)
        for bad_tap, model in ((tap_bad_chk, 1), (tap_low_org, 2), (tap_bad_chk, 0)):
            bad_mf = make_manifest("1.6.2", [("SHATRANJ.tap", bad_tap)])
            r = run_scenario(
                bundle["classic"],
                target="classic",
                initial_fs=orig_classic,
                responses={
                    "/updates/classic.txt": (200, bad_mf),
                    "/updates/1.6.2/SHATRANJ.tap": (200, bad_tap),
                },
                manual_mode=2,
                classic_128k=model,
                classic_tap_entry=0x6A40,
            )
            assert r["rebooted"] and not r["relaunched"]

        # 4. Next boot check & Row 19 UPDATE install (28 MHz, 921600 baud + flow, direct .nex relaunch)
        nex_bank5 = bytes((i * 19 + 3) & 0xFF for i in range(16384))
        nex_bank12 = bytes((i * 37 + 11) & 0xFF for i in range(16384))
        nex_valid = make_minimal_nex(nex_bank5, nex_bank12, pc=0x7000, sp=0xFF58)
        next_valid_manifest = make_manifest("1.6.2", [("SHATRANJ.nex", nex_valid)])
        next_valid_resps = {
            "/updates/next.txt": (200, next_valid_manifest),
            "/updates/1.6.2/SHATRANJ.nex": (200, nex_valid),
        }
        orig_next = {"SHATRANJ.nex": b"NextOLD" + b"\0" * 520}
        r = run_scenario(
            bundle["next"],
            target="next",
            initial_fs=orig_next,
            responses=next_valid_resps,
            style="at2",
            pre_pump_ring=True,
        )
        assert not r["rebooted"] and not r["relaunched"]
        assert r["boot_state"] == 0x83
        assert r["panel_lines"] == [(11, "UPDATES"), (11, "UPDATES OK")]
        assert ("V1.6.2 AVAILABLE", 0) in r["notices"]
        assert not any("/updates/1.6.2/" in c for c in r["at_log"])

        r = run_scenario(
            bundle["next"],
            target="next",
            initial_fs=orig_next,
            responses=next_valid_resps,
            manual_mode=2,
            style="at2",
            empty_poll_mode="zero",
            next_flow_on=True,
            drip_bytes=1024,
            pre_pump_ring=True,
        )
        assert r["relaunched"] and not r["rebooted"]
        assert r["relaunch"]["pc"] == 0x7000 and r["relaunch"]["sp"] == 0xFF58
        assert r["relaunch"]["iy"] == 0x5C3A
        assert r["relaunch"]["mmu"] == {
            0x50: 0xFF, 0x51: 0xFF, 0x52: 10, 0x53: 11, 0x54: 4, 0x55: 5, 0x56: 0, 0x57: 1
        }
        assert r["relaunch"]["speed"] == 0 and r["relaunch"]["sprites"] == 0 and r["relaunch"]["tilemap"] == 0
        b5_got = r["relaunch"]["bank5"]
        assert b5_got[:0x1B00] == nex_bank5[:0x1B00]
        assert b5_got[0x1B15:0x1C78] == nex_bank5[0x1B15:0x1C78]
        assert b5_got[0x1C7A:] == nex_bank5[0x1C7A:]
        assert r["relaunch"]["pages"][24] == nex_bank12[:8192]
        assert r["relaunch"]["pages"][25] == nex_bank12[8192:]
        assert r["fs"] == {"SHATRANJ.nex": nex_valid}
        assert 3 in r["speed_history"]
        assert "AT+UART_CUR=921600,8,1,0,3" in r["at_log"]
        assert "AT+UART_CUR=115200,8,1,0,3" in r["at_log"]
        assert r["esp_baud"] == 115200 and r["fpga_baud"] == 115200
        assert r["clear_tail_calls"] == [5]
        assert r["ikkle_calls"] == [(11, 37, 0x06, "UPDATE SHATRANJ")]
        assert ("UPDATE SHATRANJ? Y/N", 0) in r["notices"]
        assert all(row in (14, 16) for row, _ in r["panel_lines"])
        assert (14, "DOWNLOADING 100%") in r["panel_lines"]
        assert (14, "VERIFYING 100%") in r["panel_lines"]
        assert (16, "ETA: --m --s") in r["panel_lines"]
        assert (16, "ETA: 00m 00s") in r["panel_lines"]
        assert (16, "") in r["panel_lines"]
        assert (14, "UPDATE 1.6.2 VERIFIED") in r["panel_lines"]
        assert (14, "UPDATE 1.6.2 COMPLETED") in r["panel_lines"]
        assert (14, "RESTARTING...") in r["panel_lines"]
        assert ("PRESS ANY KEY TO RESTART", 0) in r["notices"]
        assert r["vram_sep"] == full_rail
        assert r["attr_sep"] == b"\x07" * 14
        assert r["bar_scan"][0] == b"\x00" * 14 and r["bar_scan"][1] == b"\x00" * 14
        assert r["bar_scan"][6] == b"\x00" * 14 and r["bar_scan"][7] == b"\x00" * 14
        assert r["bar_scan"][2] == full_rail and r["bar_scan"][5] == full_rail
        assert r["bar_scan"][3] == full_rail and r["bar_scan"][4] == full_rail
        assert r["attr_bar"] == b"\x06" * 14
        assert r["restart_bar_scan"].get(3) == full_rail
        assert r["restart_bar_scan"].get(4) == full_rail

        nex_new = b"Next" + bytes((i * 19 + 3) & 0xFF for i in range(2500))  # non-NEX fallback payload
        next_manifest = make_manifest("1.6.2", [("SHATRANJ.nex", nex_new)])
        next_resps = {
            "/updates/next.txt": (200, next_manifest),
            "/updates/1.6.2/SHATRANJ.nex": (200, nex_new),
        }

        # 5. Same/older version -> boot check silently exits into Setup
        older_manifest = make_manifest("1.6.1", [("SHATRANJ.tap", tap_new)])
        r = run_scenario(
            bundle["classic"],
            target="classic",
            initial_fs=orig_classic,
            responses={"/updates/classic.txt": (200, older_manifest)},
        )
        assert not r["rebooted"] and r["panel_lines"] == [(11, "UPDATES"), (11, "UPDATES OK")]
        assert r["boot_state"] == 0x01
        assert r["ikkle_calls"] == []
        assert r["fs"] == orig_classic

        # 6. HTTP 404 or malformed manifest -> boot check shows FAIL and exits into Setup
        for tgt, path, resp in (
            ("next", "/updates/next.txt", (404, b"missing")),
            ("next", "/updates/next.txt", (200, b"NOT A MANIFEST\n")),
            ("classic", "/updates/classic.txt", (404, b"missing")),
        ):
            r = run_scenario(
                bundle[tgt],
                target=tgt,
                initial_fs=orig_classic if tgt == "classic" else orig_next,
                responses={path: resp},
            )
            assert not r["rebooted"] and not r["relaunched"]
            assert r["panel_lines"] == [(11, "UPDATES"), (11, "UPDATES FAIL")]
            assert r["boot_state"] == 0x01
            assert r["ikkle_calls"] == []

        # 7. Missing CWD binary / wrong Next magic -> upd_boot_state = 0x81 (no UPDATE button!), manual notice only
        for tgt, bad_fs, resps in (
            ("next", {"SHATRANJ.nex": b"BAD!"}, next_resps),
            ("classic", {"RENAMED.TAP": b"OLD"}, classic_resps),
        ):
            r = run_scenario(
                bundle[tgt],
                target=tgt,
                initial_fs=bad_fs,
                responses=resps,
            )
            assert not r["rebooted"] and not r["relaunched"]
            assert r["boot_state"] == 0x81
            assert r["panel_lines"] == [(11, "UPDATES"), (11, "UPDATES OK")]
            assert r["ikkle_calls"] == []
            assert ("V1.6.2 AVAIL. MANUAL UPDATE", 0) in r["notices"]
            assert not any("/updates/1.6.2/" in c for c in r["at_log"])

        # A renamed, mounted TAP must not update a different copy in the same folder.
        both = {**orig_classic, "RENAMED.TAP": b"ACTIVE"}
        for mode in (None, 2):
            r = run_scenario(
                bundle["classic"], target="classic", initial_fs=both,
                mounted_tap="RENAMED.TAP", responses=classic_resps,
                manual_mode=mode,
            )
            if mode is None:
                assert r["boot_state"] == 0x81
            else:
                assert ("UPDATE DISK ERR. PRESS KEY", 1) in r["notices"]
            assert r["fs"] == both and not r["rebooted"]
            assert not any("/updates/1.6.2/" in c for c in r["at_log"])

        # 8. SHA-256 mismatch on Classic UPDATE -> rollback & SHATNEW deleted + wait key
        bad_sha_manifest = make_manifest("1.6.2", [("SHATRANJ.tap", b"X" * len(tap_new))])
        r = run_scenario(
            bundle["classic"],
            target="classic",
            initial_fs=orig_classic,
            responses={**classic_resps, "/updates/classic.txt": (200, bad_sha_manifest)},
            manual_mode=2,
        )
        assert not r["rebooted"]
        assert ("SHA-256 MISMATCH. PRESS KEY", 1) in r["notices"]
        assert r["fs"] == orig_classic

        # 9. Truncated transfer on Next UPDATE -> UPDATE FAILED, SHATNEW deleted, Next baud restored
        r = run_scenario(
            bundle["next"],
            target="next",
            initial_fs=orig_next,
            responses=next_resps,
            manual_mode=2,
            truncate_at=200,
        )
        assert not r["rebooted"]
        assert ("UPDATE FAILED. PRESS KEY", 1) in r["notices"]
        assert r["fs"] == orig_next

        # 10. Mid-swap F_RENAME failure on Classic UPDATE -> full rollback (rename #2 is SHATNEW -> SHATRANJ.tap, step 4)
        r = run_scenario(
            bundle["classic"],
            target="classic",
            initial_fs=orig_classic,
            responses=classic_resps,
            manual_mode=2,
            fail_rename_at=2,
        )
        assert not r["rebooted"]
        assert (14, "UPDATE 1.6.2 VERIFIED") in r["panel_lines"]
        assert (14, "UPDATE 1.6.2 COMPLETED") not in r["panel_lines"]
        assert ("DISK ERR 4/12. PRESS KEY", 1) in r["notices"]
        assert r["fs"] == orig_classic

        # 11. BREAK key mid-download -> UPDATE CANCELLED + AT+CIPRECVMODE=0
        r = run_scenario(
            bundle["classic"],
            target="classic",
            initial_fs=orig_classic,
            responses=classic_resps,
            manual_mode=2,
            break_after_chunks=2,
            drip_bytes=64,
        )
        assert not r["rebooted"]
        assert ("UPDATE CANCELLED. PRESS KEY", 1) in r["notices"]
        assert r["at_log"][-1] == "AT+CIPRECVMODE=0"
        assert r["fs"] == orig_classic

        # 12. Next fallback: (a) 921600 rejected with flow -> 115200 + soft reset;
        #                    (b) no hardware flow -> stays at 115200 (never attempts no-flow 921600)
        r = run_scenario(
            bundle["next"],
            target="next",
            initial_fs=orig_next,
            responses=next_resps,
            manual_mode=2,
            next_flow_on=True,
            reject_fast_baud=True,
            drip_bytes=64,
        )
        assert r["rebooted"] and not r["relaunched"]
        assert r["fs"] == {"SHATRANJ.nex": nex_new}
        assert "AT+UART_CUR=921600,8,1,0,3" in r["at_log"]
        assert "AT+UART_CUR=115200,8,1,0,3" not in r["at_log"]
        assert r["esp_baud"] == 115200 and r["fpga_baud"] == 115200

        # A confirmed fast ping must not erase BREAK from the UART_CUR wait.
        for dropped, notice in (((), "UPDATE CANCELLED"), ((115200,), "UPDATE FAILED")):
            r = run_scenario(
                bundle["next"], target="next", initial_fs=orig_next,
                responses=next_resps, manual_mode=2, break_during_fast_switch=True,
                drop_pings=dropped,
            )
            assert r["at_log"][-4:] == [
                "AT+UART_CUR=921600,8,1,0,3", "AT", "AT+UART_CUR=115200,8,1,0,3", "AT",
            ]
            assert not any(c.startswith("GET /updates/1.6.2/") for c in r["at_log"])
            assert (notice + ". PRESS KEY", 1) in r["notices"]
            assert r["fs"] == orig_next and not r["rebooted"] and not r["relaunched"]

        # A lost fast ping needs a slow command at the still-fast UART.
        # A lost slow ping prevents download, retry or installation.
        for dropped, downloads in (((921600,), 1), ((921600, 115200), 0), ((115200,), 1)):
            r = run_scenario(
                bundle["next"], target="next", initial_fs=orig_next,
                responses=next_resps, manual_mode=2, drop_pings=dropped,
            )
            log = r["at_log"]
            slow = log.index("AT+UART_CUR=115200,8,1,0,3")
            assert log[slow + 1] == "AT"
            assert sum(c.startswith("GET /updates/1.6.2/") for c in log) == downloads
            assert r["esp_baud"] == 115200 and r["fpga_baud"] == 115200
            if 115200 in dropped:
                assert log[-1] == "AT" and not r["rebooted"] and not r["relaunched"]
                assert ("UPDATE FAILED. PRESS KEY", 1) in r["notices"]
                assert r["fs"] == orig_next
            else:
                assert r["rebooted"] and r["fs"] == {"SHATRANJ.nex": nex_new}

        r = run_scenario(
            bundle["next"],
            target="next",
            initial_fs=orig_next,
            responses=next_resps,
            manual_mode=2,
            next_flow_on=False,
            drip_bytes=64,
        )
        assert r["rebooted"] and not r["relaunched"]
        assert r["fs"] == {"SHATRANJ.nex": nex_new}
        assert not any("921600" in c for c in r["at_log"])
        assert r["esp_baud"] == 115200 and r["fpga_baud"] == 115200

        # 13. Classic truncated transfer -> NET ERR 1/8. PRESS KEY
        r = run_scenario(
            bundle["classic"],
            target="classic",
            initial_fs=orig_classic,
            responses=classic_resps,
            manual_mode=2,
            truncate_at=400,
        )
        assert not r["rebooted"]
        assert ("NET ERR 1/8. PRESS KEY", 1) in r["notices"]
        assert r["fs"] == orig_classic

        # 14. Classic ESP-AT 1.7.6 ERROR without CLOSED & transient single ERROR mid-stream -> OK + reboot
        for extra_kw in (
            {"no_closed_after_body": True, "classic_128k": 1},
            {"empty_poll_mode": "err", "classic_128k": 0},
        ):
            r = run_scenario(
                bundle["classic"],
                target="classic",
                initial_fs=orig_classic,
                responses=classic_resps,
                manual_mode=2,
                **extra_kw,
            )
            assert r["rebooted"]
            assert r["fs"] == {"SHATRANJ.tap": tap_new}

        # 15. Classic F_WRITE failure -> DISK ERR 8/0E. PRESS KEY
        r = run_scenario(
            bundle["classic"],
            target="classic",
            initial_fs=orig_classic,
            responses=classic_resps,
            manual_mode=2,
            fail_write_at=1,
        )
        assert not r["rebooted"]
        assert ("DISK ERR 8/0E. PRESS KEY", 1) in r["notices"]
        assert r["fs"] == orig_classic

        # 16. SHATNOUP suppresses boot auto-check with zero UART traffic (Classic & Next)
        for tgt, base_fs in (("classic", orig_classic), ("next", orig_next)):
            r = run_scenario(
                bundle[tgt],
                target=tgt,
                initial_fs={**base_fs, "SHATNOUP": b""},
                responses=classic_resps if tgt == "classic" else next_resps,
            )
            assert not r["rebooted"] and not r["relaunched"]
            assert r["at_log"] == []
            assert r["panel_lines"] == []

        # 17. Moved SHATNOUP toggle in ABOUT overlay + in-game INFO (HELP, UPDAT, ABOUT)
        test_about_update_toggle(Path(tmp))
        test_taboption_info_update(Path(tmp))

        # 18. Row 19 UPDATE confirmation prompt: N / BREAK aborts before clearing UI or UART traffic
        for tgt, base_fs, resps in (
            ("classic", orig_classic, classic_resps),
            ("next", orig_next, next_resps),
        ):
            for cancel_key in (ord("n"), ord("N"), 0x8A):
                r = run_scenario(
                    bundle[tgt],
                    target=tgt,
                    initial_fs=base_fs,
                    responses=resps,
                    manual_mode=2,
                    keys=[0, cancel_key],
                )
                assert not r["rebooted"] and not r["relaunched"]
                assert r["at_log"] == []
                assert r["clear_tail_calls"] == []
                assert r["panel_lines"] == []
                assert r["notices"] == [("UPDATE SHATRANJ? Y/N", 0), ("", 0)]
                assert r["fs"] == base_fs

        # 19. Non-zero Row 16 ETA (MMm SSs) during slow Classic & Next download
        eta_re = re.compile(r"^ETA: (\d\d)m (\d\d)s$")
        for tgt, base_fs, resps, drip in (
            ("classic", orig_classic, classic_resps, 128),
            ("next", orig_next, next_resps, 256),
        ):
            r = run_scenario(
                bundle[tgt],
                target=tgt,
                initial_fs=base_fs,
                responses=resps,
                manual_mode=2,
                drip_bytes=drip,
                frames_per_chunk=150,
            )
            assert r["rebooted"] or r["relaunched"]
            eta_lines = [txt for row, txt in r["panel_lines"] if row == 16]
            assert eta_lines[0] == "ETA: --m --s", eta_lines
            nonzero = [
                (int(m.group(1)), int(m.group(2)))
                for txt in eta_lines
                if (m := eta_re.match(txt)) and (int(m.group(1)) > 0 or int(m.group(2)) > 0)
            ]
            assert nonzero, f"{tgt} expected non-zero ETA lines, got {eta_lines}"
            assert all(0 <= sec < 60 for _, sec in nonzero), nonzero
            assert "ETA: 00m 00s" in eta_lines and eta_lines[-1] == "", eta_lines

        # 20. Held BREAK during teardown & Next 921600 cancel must not abort cleanup or 115200 probe
        for tgt, base_fs, resps in (
            ("classic", orig_classic, classic_resps),
            ("next", orig_next, next_resps),
        ):
            r = run_scenario(
                bundle[tgt],
                target=tgt,
                initial_fs=base_fs,
                responses=resps,
                manual_mode=2,
                break_after_chunks=2,
                drip_bytes=64,
                delay_rx_polls=300,
            )
            assert not r["rebooted"] and not r["relaunched"]
            assert ("UPDATE CANCELLED. PRESS KEY", 1) in r["notices"], (tgt, r["notices"])
            assert r["ciprecvmode"] == 0, (tgt, r["at_log"])
            assert r["fs"] == base_fs
            assert r["esp_baud"] == 115200 and r["fpga_baud"] == 115200

        # 21. Next 921600 RX error + stale ALREADY CONNECTED recovers cleanly on 115200 retry;
        #     115200-only RX error does not leave _net_uart_rx_error latched on exit.
        r = run_scenario(
            bundle["next"],
            target="next",
            initial_fs=orig_next,
            responses=next_resps,
            manual_mode=2,
            next_flow_on=True,
            drip_bytes=64,
            inject_next_rx_err_chunk=2,
            already_after_rx_err=True,
        )
        assert r["rebooted"] and not r["relaunched"], (r["notices"], r["at_log"])
        assert r["fs"] == {"SHATRANJ.nex": nex_new}
        assert r["ciprecvmode"] == 0
        assert r["esp_baud"] == 115200 and r["fpga_baud"] == 115200

        r = run_scenario(
            bundle["next"],
            target="next",
            initial_fs=orig_next,
            responses=next_resps,
            manual_mode=2,
            next_flow_on=False,
            drip_bytes=64,
            inject_next_rx_err_chunk=2,
        )
        assert not r["rebooted"] and not r["relaunched"]
        assert ("UPDATE FAILED. PRESS KEY", 1) in r["notices"]
        assert r["next_rx_err"] == 0, "Next _net_uart_rx_error remained latched on exit"
        assert r["ciprecvmode"] == 0

        # 22. Oversized payload reports network error (not DISK ERR) on both Classic and Next
        oversized_classic = {
            "/updates/classic.txt": classic_resps["/updates/classic.txt"],
            "/updates/1.6.2/SHATRANJ.tap": (200, tap_new + b"EXTRA_BYTES"),
        }
        r = run_scenario(
            bundle["classic"],
            target="classic",
            initial_fs=orig_classic,
            responses=oversized_classic,
            manual_mode=2,
            drip_bytes=128,
        )
        assert not r["rebooted"]
        assert ("NET ERR 1/8. PRESS KEY", 1) in r["notices"], r["notices"]
        assert r["fs"] == orig_classic

        oversized_next = {
            "/updates/next.txt": next_resps["/updates/next.txt"],
            "/updates/1.6.2/SHATRANJ.nex": (200, nex_new + b"EXTRA_BYTES"),
        }
        r = run_scenario(
            bundle["next"],
            target="next",
            initial_fs=orig_next,
            responses=oversized_next,
            manual_mode=2,
            next_flow_on=False,
            drip_bytes=128,
        )
        assert not r["rebooted"]
        assert ("UPDATE FAILED. PRESS KEY", 1) in r["notices"], r["notices"]
        assert r["fs"] == orig_next

    print("[OK] Z80 updater integration suite passed all Classic, Next & TAP-autoloader scenarios")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
