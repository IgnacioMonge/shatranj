#!/usr/bin/env python3
"""Compare the wire texts of src/spectrum/session/transitions.inc, C and ASM.

app.c (which includes transitions.inc) is compiled with the production
resident flags twice: with the hand-written Z80 of session_tcp_move_reply(),
send_takeback_wire() and send_move_wire() (SESSION_WIRE_ASM=1) and with
their C reference (SESSION_WIRE_ASM=0). Both run under the harness of
c2asm_calls.Family, with the real spectrum_append_text() and
spectrum_append_u16() (asm/spectrum/text.asm), the real tcp_required() of
the unit (linked as compiled, left out of the ASM size) and the protocol
prefixes as src/common/protocol/game_protocol.c defines them. The senders
and handle_opponent_disconnected() are stubs that log, in call order, their
index, where the text lies and the text itself byte for byte, and the
session state; the senders return the scripted result. A case passes when
both logs, the result, SP, IX and IY match, no logged callee sees a deeper
stack under the ASM (per call), and the ASM reaches no deeper overall (0xA5
sentinels).

session_tcp_move_reply() pops its arguments, so both versions are entered
through a trampoline that pushes them from the case. The texts are checked
for the plies 0, 1, 9, 10, 99, 100, 999, 1000, 9999, 10000 and 65535, for
ACK and NACK, TAKEBACK and CANCEL TAKEBACK, every move length that fits the
24-byte text (0 to 12), and send results that succeed and fail.

A second pass marks every label and conditional branch of both versions;
every marker must be reached. A C-against-C run checks the harness first.
Seeded mutants of the ASM must each fail some case; a mutant that does not
assemble aborts the run.
"""

from __future__ import annotations

import random
import re

from c2asm_calls import (
    Family,
    Layout,
    instrument,
    pair_harness,
    pair_stub_text,
    vector_text,
)
from asm_harness import ROOT

ENTRIES = ("w22_reply", "send_takeback_wire", "send_move_wire")
RETURNS = (1, 1, 1)
REFERENCE = ("session_tcp_move_reply", "send_takeback_wire", "send_move_wire")
# tcp_required() is linked as compiled: last, so it can be moved out of the
# measured ASM.
LINKED = "tcp_required"
NATIVE = REFERENCE + (LINKED,)
STATE_SIZE = 16
CONTROL = 14
# The move text sits at 0x0004 (four NULs in front).
TEXT = 0x0000
MOVE = 0x04
DATA_SIZE = 0x14
MOVE_MAX = 12  # "MOVE 65535 " + 12 + NUL fills the 24-byte text
LAYOUT = Layout(
    variables=(("_netchesszx_session_state", STATE_SIZE),),
    args=4,
    li=0,
    data=DATA_SIZE,
    queue=2,
    mut_pairs=4,
)
BATCH = 100

STUBS = (
    ("_netchesszx_session_send_ack_move", "SWTEXT", "q"),
    ("_netchesszx_session_send_nack_move", "SWTEXT", "q"),
    ("_netchesszx_session_send_text", "WTEXT", "q"),
    ("_handle_opponent_disconnected", "", "v"),
)
LOAD = "    ld a,(hl)\n    inc hl\n    ld h,(hl)\n    ld l,a\n"
ARGUMENTS = {
    "": "",
    "WTEXT": "    call log_where\n    call log_str\n",
    # One caller-cleared text pointer.
    "SWTEXT": "    ld hl,(sp_probe)\n    inc hl\n    inc hl\n"
    + LOAD
    + "    call log_where\n    call log_str\n",
}
RESULTS = {"v": "    jp scramble\n", "q": "    jp stub_queue\n"}


def protocol_prefixes() -> str:
    source = (ROOT / "src/common/protocol/game_protocol.c").read_text(encoding="utf-8")
    out = []
    for name in (
        "NETCHESS_PROTO_MOVE_PREFIX",
        "NETCHESS_PROTO_TAKEBACK_PREFIX",
        "NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX",
        "NETCHESS_PROTO_TAKEBACK_ACK_SUFFIX",
    ):
        text = re.search(rf'const char {name}\[\] = "([^"]*)";', source).group(1)
        assert text and '"' not in text
        out.append(f'_{name}:\n    DEFM "{text}"\n    DEFB 0\n')
    return "".join(out), source


PREFIXES, PROTOCOL = protocol_prefixes()
# The ASM tells a MOVE text by its first letter.
assert re.search(r'NETCHESS_PROTO_MOVE_PREFIX\[\] = "M', PROTOCOL)
assert not re.search(r'NETCHESS_PROTO_(CANCEL_)?TAKEBACK_PREFIX\[\] = "M', PROTOCOL)
assert 'NETCHESS_PROTO_TAKEBACK_ACK_SUFFIX[] = " TK";' in PROTOCOL


def text_helpers() -> str:
    """The real append helpers and the copy loop they call, unlogged."""
    text = (ROOT / "asm/spectrum/text.asm").read_text(encoding="ascii")
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    copy = kernels[kernels.index("session_reply_copyz:") :]
    copy = copy[: copy.index("\n\n")]
    return text[text.index("_spectrum_append_text:") :] + "\n" + copy + "\n"


TRAMPOLINES = "".join(
    f"""; Case arguments: ack, then ply; the callee pops its own copy. The
; registers are scrambled before the call, and a byte is logged after it,
; so a callee that leans on the trampoline or returns past it shows up.
{label}:
    ld hl,4
    add hl,sp
    ld d,(hl)
    dec hl
    ld e,(hl)
    dec hl
    ld a,(hl)
    push de
    push af
    inc sp
    call scramble
    call {target}
    push af
    ld a,0x7e
    call log_a
    pop af
    ret
"""
    for label, target in (
        ("_w22_reply", "_session_tcp_move_reply"),
        ("_ref_w22_reply", "_ref_session_tcp_move_reply"),
    )
)
EXTRA = PREFIXES + text_helpers() + TRAMPOLINES


def wire_harness(cover: bool, entries) -> str:
    return pair_harness(
        LAYOUT,
        cover,
        entries,
        RETURNS,
        BATCH,
        log_size=300,
        depth_size=8,
        frame_size=6,
        extra=EXTRA,
        data_addr=TEXT,
    )


class WireFamily(Family):
    """tcp_required() goes in front of native_start: real code, outside the
    ASM size and the ASM branch count."""

    def text(self, native, reference, cover=False, self_check=False):
        at = native.index(f"_{LINKED}:")
        entries = [
            (f"_ref_{n}", f"_ref_{n}" if self_check else f"_{n}") for n in self.entries
        ]
        return vector_text(
            self.make_harness,
            self.stubs + native[at:],
            native[:at],
            reference,
            cover,
            entries,
        )

    def run_target(self, label, defines, native, reference, inputs, tmp):
        linked = native[native.index(f"_{LINKED}:") :]
        assert "_handle_opponent_disconnected" in linked, (label, linked)
        assert not re.search(r"stmr_|swr_", linked), (label, linked)
        branches, markers, asm_size, c_size = super().run_target(
            label, defines, native, reference, inputs, tmp
        )
        _, live, _ = instrument(linked, 0)
        return branches - len(live), markers, asm_size, c_size


# --- Cases -------------------------------------------------------------------

PLIES = (0, 1, 9, 10, 99, 100, 999, 1000, 9999, 10000, 65535)
ACKS = (0, 1, 2, 0x80, 0xFF)
SENDS = (0, 1, 2, 0x80, 0xFF)
CONTROLS = (0x83, 0x82, 0x03, 0x00, 0x01, 0x81, 0x84, 0xFF, 0xC3)
CHARS = b"abcdefgh12345678qrbnNBRQKOx=-+# "


def move_text(rng: random.Random, length: int) -> bytes:
    return bytes(rng.choice(CHARS) for _ in range(length))


def mutations(rng: random.Random) -> list[tuple[int, int, int]]:
    if rng.random() < 0.5:
        return []
    return [
        (call, rng.randrange(STATE_SIZE), rng.choice((0x01, 0x80, 0xFF)))
        for call in range(LAYOUT.mut_pairs)
        if rng.random() < 0.4
    ]


def case(rng, kind, ply, send, ack=0, control=None, move=b"", mut=None) -> bytes:
    state = bytearray(rng.randrange(256) for _ in range(STATE_SIZE))
    if control is not None:
        state[CONTROL] = control
    junk = rng.randrange(256)
    if kind == 0:
        args = bytes((ack,)) + ply.to_bytes(2, "little") + bytes((junk,))
    elif kind == 1:
        args = ply.to_bytes(2, "little") + bytes((junk, rng.randrange(256)))
    else:
        args = ply.to_bytes(2, "little") + (TEXT + MOVE).to_bytes(2, "little")
    data = bytearray(DATA_SIZE)
    data[MOVE : MOVE + len(move)] = move
    return LAYOUT.record(
        kind,
        rng.randrange(65536),
        args,
        {"_netchesszx_session_state": int.from_bytes(state, "little")},
        data=bytes(data),
        queue=bytes((send, rng.randrange(256))),
        mut=mutations(rng) if mut is None else mut,
    )


def directed(rng: random.Random) -> list[tuple[str, bytes]]:
    out = []
    for ply in PLIES:
        for ack in ACKS:
            for send in SENDS:
                out.append(
                    (
                        f"reply ack{ack:x} p{ply} s{send:x}",
                        case(rng, 0, ply, send, ack=ack),
                    )
                )
        for control in CONTROLS:
            for send in (0, 1, 0x80):
                out.append(
                    (
                        f"takeback c{control:x} p{ply} s{send:x}",
                        case(rng, 1, ply, send, control=control),
                    )
                )
        for length in range(MOVE_MAX + 1):
            for send in (0, 1, 0xFF):
                out.append(
                    (
                        f"move l{length} p{ply} s{send:x}",
                        case(rng, 2, ply, send, move=move_text(rng, length)),
                    )
                )
    return out


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = directed(rng)
    for n in range(1500):
        kind = rng.randrange(3)
        ply = rng.choice(PLIES + (rng.randrange(65536),) * 4)
        send = rng.choice(SENDS + (rng.randrange(256),))
        result.append(
            (
                f"random-{n}",
                case(
                    rng,
                    kind,
                    ply,
                    send,
                    ack=rng.choice(ACKS + (rng.randrange(256),)),
                    control=rng.choice(CONTROLS + (rng.randrange(256),)),
                    move=move_text(rng, rng.randrange(MOVE_MAX + 1)),
                ),
            )
        )
    # Mixed order: the mutant probe (the first batches) then covers every kind.
    rng.shuffle(result)
    return result


# (description, pattern, replacement) on the ASM text; each must match once
# and fail some case.
MUTANTS = (
    # session_tcp_move_reply
    ("ack byte", r"pop\s+bc\s+dec\s+sp\s+pop\s+af", "pop bc\n    pop af\n    dec sp"),
    ("ply word", r"pop\s+de(\s+push\s+bc\s+ld\s+hl,-9)", r"pop hl\1"),
    ("reply text size", r"ld\s+hl,-9", "ld hl,-8"),
    ("takeback tag", r"ld\s+de,_NETCHESS_PROTO_TAKEBACK_ACK_SUFFIX",
     "ld de,_NETCHESS_PROTO_TAKEBACK_ACK_SUFFIX+1"),
    ("sender argument", r"(ld\s+sp,hl\s+)push\s+hl(\s+push\s+af)", r"\1push de\2"),
    (
        "ack kept",
        r"push\s+af(\s+push\s+de\s+push\s+hl\s+call\s+_spectrum_append_u16)",
        r"push bc\1",
    ),
    ("ack test", r"jr\s+z,stmr_nack", "jr nz,stmr_nack"),
    (
        "ack sender",
        r"call\s+_netchesszx_session_send_ack_move",
        "call _netchesszx_session_send_nack_move",
    ),
    (
        "nack sender",
        r"call\s+_netchesszx_session_send_nack_move",
        "call _netchesszx_session_send_ack_move",
    ),
    ("reply frame", r"stmr_sent:\s+inc\s+sp", "stmr_sent:"),
    ("tcp_required", r"jp\s+_tcp_required", "ret"),
    # send_takeback_wire, send_move_wire
    (
        "takeback prefix",
        r"ld\s+de,_NETCHESS_PROTO_TAKEBACK_PREFIX",
        "ld de,_NETCHESS_PROTO_MOVE_PREFIX",
    ),
    (
        "control byte",
        r"ld\s+a,\(_netchesszx_session_state\+14\)",
        "ld a,(_netchesszx_session_state+13)",
    ),
    ("cancel state", r"cp\s+0x83", "cp 0x82"),
    ("cancel test", r"jr\s+nz,swr_build", "jr z,swr_build"),
    (
        "cancel prefix",
        r"ld\s+de,_NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX",
        "ld de,_NETCHESS_PROTO_TAKEBACK_PREFIX",
    ),
    (
        "cancel jump",
        r"(ld\s+de,_NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX\s+)jr\s+swr_build",
        r"\1nop",
    ),
    (
        "move prefix",
        r"ld\s+de,_NETCHESS_PROTO_MOVE_PREFIX",
        "ld de,_NETCHESS_PROTO_TAKEBACK_PREFIX",
    ),
    ("wire text size", r"ld\s+hl,-24", "ld hl,-20"),
    ("text end", r"ex\s+de,hl(\s+call\s+_netchesszx_asm_ld_hl_ix4)", r"nop\1"),
    (
        "ply argument",
        r"call\s+_netchesszx_asm_ld_hl_ix4",
        "call _netchesszx_asm_ld_hl_ix6",
    ),
    ("MOVE letter", r"cp\s+0x4d", "cp 0x54"),
    ("MOVE test", r"jr\s+nz,swr_send", "jr z,swr_send"),
    ("space", r"ld\s+\(hl\),0x20", "ld (hl),0x2d"),
    ("space kept", r"(ld\s+\(hl\),0x20\s+)inc\s+hl", r"\1nop"),
    (
        "move argument",
        r"call\s+_netchesszx_asm_ld_de_ix6",
        "ld e,(ix+4)\n    ld d,(ix+5)",
    ),
    ("sent text", r"(swr_send:\s+)ld\s+hl,0", r"\1ld hl,1"),
    (
        "call order",
        r"push\s+de\s+push\s+hl\s+call\s+_spectrum_append_text\s+ex\s+de,hl\s+"
        r"call\s+_netchesszx_asm_ld_hl_ix4\s+push\s+hl\s+push\s+de\s+"
        r"call\s+_spectrum_append_u16",
        "push de\n    ex de,hl\n    call _netchesszx_asm_ld_hl_ix4\n    push hl\n"
        "    push de\n    call _spectrum_append_u16\n    pop de\n    push de\n"
        "    push hl\n    call _spectrum_append_text",
    ),
)

FAMILY = WireFamily(
    "wire",
    "SESSION_WIRE_ASM",
    ENTRIES,
    RETURNS,
    NATIVE,
    REFERENCE,
    wire_harness,
    pair_stub_text(STUBS, ARGUMENTS, RESULTS),
    MUTANTS,
    BATCH,
    probe_batches=8,
    facts=False,
)


def main() -> int:
    return FAMILY.main(cases(random.Random(0x3A1E)))


if __name__ == "__main__":
    raise SystemExit(main())
