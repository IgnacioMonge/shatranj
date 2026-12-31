"""Run CX5 on the PC: translate its Z80 image to C, with the same T-states.

The translation is mechanical. Every instruction of the image becomes a C
statement that also adds its T-states, so a search gives the move, score, nodes
and time of `z80_harness.Z80Engine`. Bytes the engine patches are read from memory.
Anything not translated beforehand runs in a one-instruction interpreter made
from the same templates.

With THINK's page the frame interrupt is real: IM 2 is taken at the instruction
the emulator takes it at, so a search can be suspended and resumed anywhere.
"""

import ctypes
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

import build_engine
import z80_harness
from z80_harness import BUDGET, FRAME, Z80Engine
from gen_kpk import generate_kpk
import gen_nn32


@lru_cache(maxsize=8)
def _nn32_pages(model_path=None):
    mp = Path(model_path) if model_path is not None else gen_nn32.DEFAULT_MODEL
    return gen_nn32.build_pages(
        defines={"NN_BH_HI": build_engine.NEXT["WORK"] >> 8, "NN_STACK_OK_VAR": 0x6EFF},
        model_path=mp,
    )[0]

CACHE = Path(__file__).resolve().parents[1] / "build/cx5-native"
ENTRY, STUB = 0x2000, 0xC200
EXIT = STUB + 11  # after the DI that follows the CALL
NEXT_PAGES = 224  # 8K pages of a 2 MB Next: the table, its probe and KPK
# What a run keeps from one call to the next, in the order of Run.reg.
REGS = "a bc de hl ix iy fc fz pb a2 fc2 fz2 bc2 de2 hl2 ir ei".split()
R8 = ("(bc>>8)", "(bc&255)", "(de>>8)", "(de&255)", "(hl>>8)", "(hl&255)", None, "a")
RP = ("bc", "de", "hl", "sp")
COND = ("fz&255", "!(fz&255)", "!fc", "fc", "!PE", "PE", "!(fz&128)", "fz&128")
CZ, C_, Z_, P_ = 3, 1, 2, 4


def setr(i, value, index=None):
    if i == 7:
        return f"a={value};"
    if index and i in (4, 5):
        pair = index
    else:
        pair = ("bc", "bc", "de", "de", "hl", "hl")[i]
    if i & 1:
        return f"{pair}=({pair}&0xff00)|({value});"
    return f"{pair}=({pair}&255)|(({value})<<8);"


ALU = (
    ("{{unsigned v=({v}),t=a+v;{p1}a=t&255;fc=t>>8;fz=a;}}", "pb=((a^t)&(v^t)&128)?0:1;"),
    ("{{unsigned v=({v}),t=a+v+fc;{p1}a=t&255;fc=t>>8;fz=a;}}", "pb=((a^t)&(v^t)&128)?0:1;"),
    ("{{unsigned v=({v}),t=a-v;{p1}a=t&255;fc=(t>>8)&1;fz=a;}}", "pb=((a^v)&(a^t)&128)?0:1;"),
    ("{{unsigned v=({v}),t=a-v-fc;{p1}a=t&255;fc=(t>>8)&1;fz=a;}}", "pb=((a^v)&(a^t)&128)?0:1;"),
    ("a&=({v});fc=0;fz=a;{p1}", "pb=a;"),
    ("a^=({v});fc=0;fz=a;{p1}", "pb=a;"),
    ("a|=({v});fc=0;fz=a;{p1}", "pb=a;"),
    ("{{unsigned v=({v}),t=a-v;{p1}fc=(t>>8)&1;fz=t&255;}}", "pb=((a^v)&(a^t)&128)?0:1;"),
)
ROT = (
    "fc=v>>7;v=((v<<1)|fc)&255;",
    "fc=v&1;v=(v>>1)|(fc<<7);",
    "{unsigned t=v>>7;v=((v<<1)|fc)&255;fc=t;}",
    "{unsigned t=v&1;v=(v>>1)|(fc<<7);fc=t;}",
    "fc=v>>7;v=(v<<1)&255;",
    "fc=v&1;v=(v>>1)|(v&128);",
    "fc=v>>7;v=((v<<1)|1)&255;",
    "fc=v&1;v>>=1;",
)
PUSHF = "((fz&128)|((fz&255)?0:64)|PF|fc)"


class Code:
    """One instruction: C text, flag uses and definitions, and its successors."""

    def __init__(self, text, size, uses=0, defs=0, next=True, jumps=(), indirect=False):
        self.text, self.size, self.uses, self.defs = text, size, uses, defs
        self.next, self.jumps, self.indirect = next, jumps, indirect


class Static:
    """Operands known when translating, except the bytes the engine patches."""

    def __init__(self, mem, pc, dynamic, label="L", waits=False, vecs=()):
        self.mem, self.pc, self.dynamic, self.label, self.waits, self.vecs = mem, pc, dynamic, label, waits, vecs

    def op(self, i):
        return self.mem[self.pc + i]

    def n(self, i):
        at = self.pc + i
        return f"M[{at:#x}]" if at in self.dynamic else f"{self.mem[at]}"

    def nn(self, i):
        at = self.pc + i
        if at in self.dynamic or at + 1 in self.dynamic:
            return f"W({at:#x})"
        return f"{self.mem[at] | self.mem[at + 1] << 8:#x}"

    def d(self, i):
        at = self.pc + i
        if at in self.dynamic:
            return f"(int8_t)M[{at:#x}]"
        return str((self.mem[at] ^ 128) - 128)

    def after(self, i):
        return f"{self.pc + i:#x}"

    def jump(self, i, relative):
        """C text of a jump and its target when it is fixed."""
        if relative:
            at = self.pc + i
            if at in self.dynamic:
                return f"GO(({at + 1:#x} + (int8_t)M[{at:#x}])&0xffff);", ()
            to = at + 1 + (self.mem[at] ^ 128) - 128
        else:
            text = self.nn(i)
            if text[0] == "W":
                return f"GO({text});", ()
            to = int(text, 16)
        if to in self.vecs:
            return f"GO({to:#x});", ()
        return f"goto {self.label}{to:04x};", (to,)

    def fixed(self, to):
        return f"goto {self.label}{to:04x};", (to,)

    def repeat(self, one, more):
        """A block instruction: the loop stops where an interrupt is due."""
        w = "if(W1(pc))T+=2;" if self.waits else ""
        w16 = "T+=2*W1(pc);" if self.waits else ""
        return (f"for(;;){{{one}if(!({more}))break;T+=21;{w}LOOP({self.pc:#x})}}T+=16;{w16}",
                (self.pc + 2,))


class Dynamic(Static):
    """Operands of the interpreter: everything comes from memory at `pc`."""

    def __init__(self, prefix):
        self.prefix = prefix

    def op(self, i):
        return self.prefix[i]

    def n(self, i):
        return f"M[pc+{i}]"

    def nn(self, i):
        return f"W(pc+{i})"

    def d(self, i):
        return f"(int8_t)M[pc+{i}]"

    def after(self, i):
        return f"((pc+{i})&0xffff)"

    def jump(self, i, relative):
        if relative:
            return f"GO((pc+{i + 1}+(int8_t)M[pc+{i}])&0xffff);", ()
        return f"GO(W(pc+{i}));", ()

    def fixed(self, to):
        return f"GO({to});", ()

    def repeat(self, one, more):
        return f"{one}if({more}){{T+=21;GO(pc);}}T+=16;", ()


def address(text):
    """Absolute address of a fixed operand, or None."""
    return None if "pc" in text or text[0] == "W" else int(text, 16)


def load(where, wide=False):
    fixed = address(where)
    sync = "SYNC;" if fixed is None or fixed in (0x5C77, 0x5C78, 0x5C79) else ""
    return sync, f"{'W' if wide else 'R'}({where})"


def base(x, i=0, index=None):
    """Translate the unprefixed or DD/FD instruction at offset i."""
    op = x.op(i)
    xx, y, z = op >> 6, op >> 3 & 7, op & 7
    p, q = y >> 1, y & 1
    hl = index or "hl"
    rp = ("bc", "de", hl, "sp")
    extra = 4 if index else 0
    size = i + 1

    def reg(r):
        if index and r in (4, 5):
            return f"({index}>>8)" if r == 4 else f"({index}&255)"
        return R8[r]

    if index:
        place, psize, ptime = f"(({index}+{x.d(size)})&0xffff)", 1, 11
    else:
        place, psize, ptime = "hl", 0, 3

    def out(text, t, size=size, **kw):
        return Code(f"T+={t + extra};{text}", size, **kw)

    def branch(test, taken, t, also, n, use):
        text, jumps = taken
        return out(f"if({test}){{T+={also};{text}}}", t, n, uses=use, jumps=jumps,
                   indirect=not jumps)

    uses = (Z_, Z_, C_, C_, P_, P_, Z_, Z_)
    if xx == 1:
        if op == 0x76:
            return out("TRAP(1);", 4)
        if y == 6:
            return out(f"S8({place},{R8[z]});", 4 + ptime, size + psize)
        if z == 6:
            return out(setr(y, f"R({place})"), 4 + ptime, size + psize)
        return out(setr(y, reg(z), index), 4)
    if xx == 2:
        value, t, n = (f"R({place})", 4 + ptime, size + psize) if z == 6 else (reg(z), 4, size)
        c = alu(y, value, t + extra, n)
        return c
    if xx == 0:
        if z == 0:
            if y == 0:
                return out("", 4)
            if y == 1:
                return out("{unsigned t=a;a=a2;a2=t;t=fc;fc=fc2;fc2=t;t=fz;fz=fz2;fz2=t;}", 4,
                           uses=CZ, defs=CZ | P_)
            n = size + 1
            if y == 2:
                return branch("(bc=(bc-0x100)&0xffff)>>8", x.jump(size, True), 8, 5, n, 0)
            if y == 3:
                text, jumps = x.jump(size, True)
                return out(text, 12, n, next=False, jumps=jumps, indirect=not jumps)
            return branch(COND[y - 4], x.jump(size, True), 7, 5, n, uses[y - 4])
        if z == 1:
            if q == 0:
                return out(f"{rp[p]}={x.nn(size)};", 10, size + 2)
            return out(f"{{unsigned t={hl}+{rp[p]};fc=t>>16;{hl}=t&0xffff;}}", 11, defs=C_)
        if z == 2:
            if p < 2:
                where = RP[p]
                return out(f"S8({where},a);" if q == 0 else f"a=R({where});", 7)
            where, n = x.nn(size), size + 2
            wide = p == 2
            if q == 0:
                return out(f"S16({where},{hl});" if wide else f"S8({where},a);",
                           16 if wide else 13, n)
            sync, value = load(where, wide)
            return Code(f"{sync}T+={(16 if wide else 13) + extra};{hl if wide else 'a'}={value};", n)
        if z == 3:
            return out(f"{rp[p]}=({rp[p]}{'-' if q else '+'}1)&0xffff;", 6)
        if z in (4, 5):
            change, limit = ("+1", 128) if z == 4 else ("-1", 127)
            after = f"fz=v;pb=v=={limit}?0:1;"
            if y == 6:
                return out(f"{{unsigned q={place},v=(R(q){change})&255;S8(q,v);{after}}}",
                           8 + ptime if not index else 19, size + psize, defs=Z_ | P_)
            return out(f"{{unsigned v=({reg(y)}{change})&255;{setr(y, 'v', index)}{after}}}", 4,
                       defs=Z_ | P_)
        if z == 6:
            if y == 6:
                return out(f"S8({place},{x.n(size + psize)});", 15 if index else 10, size + psize + 1)
            return out(setr(y, x.n(size), index), 7, size + 1)
        if y < 4:
            return out(f"{{unsigned v=a;{ROT[y]}a=v;}}", 4, uses=C_ if y > 1 else 0, defs=C_)
        if y == 4:
            return out("TRAP(2);", 4)
        return out(("a^=255;", "fc=1;", "fc^=1;")[y - 5], 4, uses=C_ if y == 7 else 0,
                   defs=0 if y == 5 else C_)
    ret = "pc=W(sp);sp=(sp+2)&0xffff;GO(pc);"
    if z == 0:
        return out(f"if({COND[y]}){{T+=6;{ret}}}", 5, uses=uses[y], indirect=True)
    if z == 1:
        if q == 0:
            if p == 3:
                return out("{unsigned t=W(sp);sp=(sp+2)&0xffff;a=t>>8;fc=t&1;"
                           "fz=(t&64)?0:((t&128)|1);PV(t);}", 10, defs=CZ | P_)
            return out(f"{rp[p]}=W(sp);sp=(sp+2)&0xffff;", 10)
        if p == 0:
            return out(ret, 10, next=False, indirect=True)
        if p == 1:
            return out("{unsigned t=bc;bc=bc2;bc2=t;t=de;de=de2;de2=t;t=hl;hl=hl2;hl2=t;}", 4)
        if p == 2:
            return out(f"GO({hl});", 4, next=False, indirect=True)
        return out(f"sp={hl};", 6)
    if z == 2:
        return branch(COND[y], x.jump(size, False), 10, 0, size + 2, uses[y])
    if z == 3:
        if y == 0:
            text, jumps = x.jump(size, False)
            return out(text, 10, size + 2, next=False, jumps=jumps, indirect=not jumps)
        if y == 2:
            p = x.n(size)
            return out(f"PORT_OUT({p},a);" if p in ("227", "M[pc+1]") else "", 11, size + 1)
        if y == 3:
            return out(f"a=KEYS((a<<8)|{x.n(size)});", 11, size + 1)
        if y == 4:
            return out(f"{{unsigned t=W(sp);S16(sp,{hl});{hl}=t;}}", 19)
        if y == 5:
            return out("{unsigned t=de;de=hl;hl=t;}", 4)
        if y == 6:
            return Code("SYNC;T+=4;ei=0;", size)
        sh = 4  # an interrupt waits until the next instruction ends
        if type(x) is Static:
            sh = int(re.search(r"T\+=(\d+)|$", translate(Static(x.mem, x.pc + size, x.dynamic)).text)[1] or 4)
        return Code(f"T+=4;EI({sh});", size)
    push = "sp=(sp-2)&0xffff;S16(sp,{});"
    if z == 4 or (z == 5 and q and p == 0):
        text, jumps = x.jump(size, False)
        n = size + 2
        text = push.format(x.after(n)) + text
        if z == 5:
            c = out(text, 17, n, next=False, jumps=jumps, indirect=not jumps)
        else:
            c = out(f"if({COND[y]}){{T+=7;{text}}}", 10, n, uses=uses[y], jumps=jumps,
                    indirect=not jumps)
        c.call = True
        return c
    if z == 5:
        if p == 3:
            return out(push.format(f"(a<<8)|{PUSHF}"), 11, uses=CZ)
        return out(push.format(rp[p]), 11)
    if z == 6:
        return alu(y, x.n(size), 7, size + 1)
    text, jumps = x.fixed(y * 8)
    c = out(push.format(x.after(size)) + text, 11, next=False, jumps=jumps, indirect=not jumps)
    c.call = True
    return c


def alu(y, value, t, size):
    text, parity = ALU[y]
    return Code(f"T+={t};" + text.format(v=value, p1=parity.format(v=value)), size,
                uses=C_ if y in (1, 3) else 0, defs=7)


def bits(x, op, value, store, t, size):
    kind, y = op >> 6, op >> 3 & 7
    if kind == 1:
        return Code(f"T+={t[1]};fz={value}&{1 << y};pb=fz?1:0;", size, defs=Z_ | P_)
    if kind == 0:
        return Code(f"T+={t[0]};{{unsigned v={value};{ROT[y]}{store('v')}fz=v;pb=v;}}", size,
                    uses=C_ if y in (2, 3) else 0, defs=7)
    change = f"&{255 ^ 1 << y}" if kind == 2 else f"|{1 << y}"
    return Code(f"T+={t[0]};{store(f'({value}{change})')}", size)


def extended(x):
    op = x.op(1)
    xx, y, z = op >> 6, op >> 3 & 7, op & 7
    p, q = y >> 1, y & 1
    if op == 0x92:  # NEXTREG n,A
        return Code(f"PAGE({x.n(2)},a,0);", 3)
    if op == 0x91:  # NEXTREG n,n
        return Code(f"PAGE({x.n(2)},{x.n(3)},3);", 4)
    if op == 0x57:  # LD A,I
        return Code("T+=9;a=ir;fz=a;pb=ei?0:1;", 2, defs=Z_ | P_)
    if op == 0x30:  # Z80N MUL D,E
        return Code("T+=8;de=((de>>8)*(de&255))&0xffff;", 2)
    if op == 0x31:  # Z80N ADD HL,A
        return Code("T+=8;hl=(hl+a)&0xffff;", 2)
    if op == 0x32:  # Z80N ADD DE,A
        return Code("T+=8;de=(de+a)&0xffff;", 2)
    if op == 0x33:  # Z80N ADD BC,A
        return Code("T+=8;bc=(bc+a)&0xffff;", 2)
    if op == 0x2A:  # Z80N BSRL DE,B
        return Code("T+=8;de=((bc>>8)&31)<16?((de>>((bc>>8)&31))&0xffff):0;", 2)
    if op == 0x23:  # Z80N SWAPNIB
        return Code("T+=8;a=((a>>4)|(a<<4))&255;", 2)
    if xx == 1:
        if z == 0:
            return Code(f"T+=12;{{unsigned v=KEYS(bc);{'' if y == 6 else setr(y, 'v')}fz=v;pb=v;}}", 2,
                        defs=Z_ | P_)
        if z == 1:
            return Code("T+=12;", 2)
        if z == 2:
            rp = RP[p]
            sign = "+" if q else "-"
            over = f"(hl^t)&({rp}^t)" if q else f"(hl^{rp})&(hl^t)"
            return Code(f"T+=15;{{unsigned t=hl{sign}{rp}{sign}fc;pb=({over}&0x8000)?0:1;"
                        "fc=(t>>16)&1;hl=t&0xffff;fz=(hl>>8)|((hl&255)?1:0);}", 2, uses=C_, defs=7)
        if z == 3:
            where = x.nn(2)
            if q == 0:
                return Code(f"T+=20;S16({where},{RP[p]});", 4)
            sync, value = load(where, True)
            return Code(f"{sync}T+=20;{RP[p]}={value};", 4)
        if z == 4:
            return Code("T+=8;{unsigned v=a;pb=v==128?0:1;fc=v?1:0;a=(-v)&255;fz=a;}", 2, defs=7)
        if z == 5:
            return Code("T+=14;pc=W(sp);sp=(sp+2)&0xffff;GO(pc);", 2, next=False, indirect=True)
        if op in (0x67, 0x6F):
            text = ("S8(hl,((a&15)<<4)|(v>>4));a=(a&240)|(v&15);" if op == 0x67
                    else "S8(hl,((v<<4)&255)|(a&15));a=(a&240)|(v>>4);")
            return Code(f"T+=18;{{unsigned v=R(hl);{text}fz=a;pb=a;}}", 2, defs=Z_ | P_)
    if xx == 2 and y >= 4 and z < 2:
        # A repeat is one instruction per byte, as in the Z80: an interrupt fits between.
        step = "-1" if y & 1 else "+1"
        if z == 0:
            one, more = f"S8(de,R(hl));de=(de{step})&0xffff;", "bc"
        else:
            one, more = "v=(a-R(hl))&255;fz=v;", "bc&&v"
        one += f"hl=(hl{step})&0xffff;bc=(bc-1)&0xffff;pb=bc?0:1;"
        text, jumps = x.repeat(one, more) if y >= 6 else (one + "T+=16;", ())
        return Code(f"{{unsigned v;{text}}}", 2, defs=P_ | Z_ * z, jumps=jumps,
                    indirect=not jumps and y >= 6)
    return Code("TRAP(3);", 2)


def translate(x):
    op = x.op(0)
    if op == 0xCB:
        z = x.op(1) & 7
        if z == 6:
            return bits(x, x.op(1), "R(hl)", lambda v: f"S8(hl,{v});", (15, 12), 2)
        return bits(x, x.op(1), R8[z], lambda v: setr(z, v), (8, 8), 2)
    if op == 0xED:
        return extended(x)
    if op in (0xDD, 0xFD):
        index = "ix" if op == 0xDD else "iy"
        if x.op(1) == 0xCB:
            c = bits(x, x.op(3), "R(q)", lambda v: f"S8(q,{v});", (23, 20), 4)
            c.text = f"{{unsigned q=({index}+{x.d(2)})&0xffff;{c.text}}}"
            return c
        if x.op(1) in (0xDD, 0xED, 0xFD) or x.op(1) in (0xD9, 0xEB):
            return Code("TRAP(4);", 2)
        return base(x, 1, index)
    return base(x)


def interpreter():
    """A switch over every opcode, for patched instructions and unknown targets."""
    def cases(prefix, skip=(), middle=()):
        rows = []
        for op in range(256):
            if op in skip:
                continue
            c = translate(Dynamic([*prefix, *middle, op, 0, 0]))
            parity = "if(strict)TRAP(5);" if c.uses & P_ else ""
            known = "strict=0;" if "pb=" in c.text else "strict=1;" if c.defs & P_ else ""  # may the next one use P/V?
            tail = f"pc=(pc+{c.size})&0xffff;{known}NEXT;" if c.next else ""
            text = c.text.replace("GO(", "JUMP(")
            rows.append(f"case {op}:{parity}IWAIT({c.size});{text}{tail}")
        return "\n".join(rows)

    index = "\n".join(
        f"case {p}:if(M[pc+1]==0xcb)switch(M[pc+3]){{{cases([p, 0xCB], middle=[0])}}}\n"
        f"switch(M[pc+1]){{{cases([p], skip=[0xCB])}}}" for p in (0xDD, 0xFD))
    return (f"switch(M[pc]){{{cases([], skip=(0xCB, 0xDD, 0xED, 0xFD))}\n"
            f"case 0xcb:switch(M[pc+1]){{{cases([0xCB])}}}\n"
            f"case 0xed:switch(M[pc+1]){{{cases([0xED])}}}\n{index}}}")


PRELUDE = r"""
#include <stdint.h>
#include <string.h>
#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif
typedef struct Run Run;
typedef int (*HookFn)(uint8_t *M, Run *r);
struct Run {
    uint64_t t, tick, stop;
    uint32_t keys, pc, why, sp;
    uint64_t slow;
    uint32_t reg[%(regs)d];
    uint8_t *tt;
    uint32_t tt_base, tt_pages, tt_cur, frame_t, page_t;
    uint64_t tt_switches;
    uint64_t hook_fn;
    uint64_t *prof;
    uint8_t *net;
};
#define FRAME (r->frame_t)
#define PE (!__builtin_parity(pb&255))
#define TRAP(n) do{r->why=n;goto leave;}while(0)
#if %(think)d
// INT is taken at the first instruction boundary of its 32 T, not right after EI.
// Translated code runs to the next label when the interrupt is further than that.
// A suspended search needs P/V back: PUSH AF and POP AF carry it.
static uint8_t resumed[65536];
#define PF (PE?4:0)
#define PV(t) pb=((t)&4)?0:1
#define RESUMED(x) resumed[x]
#define SYNC
#define EI(sh) do{ei=1;eit=T;}while(0)
#define KEYS(p) 255u
#define NEAR(n,x) if(__builtin_expect(T+n>=tick,0)){pc=x;strict=0;goto again;}
#define LOOP(x) NEAR(0,x)
#define IRQ if(T>=tick){if(tick>=r->stop)TRAP(10);if(T>=tick+32)tick+=FRAME;\
else if(ei&&T!=eit){resumed[pc]=1;ei=0;T+=19;sp=(sp-2)&0xffff;S16(sp,pc);pc=W(ir<<8|255);tick+=FRAME;}}
#else
#define PF 0
#define PV(t)
#define RESUMED(x) 0
#define SYNC do{while(ei&&T>=tick){T+=96;tick+=FRAME;++*(uint16_t*)(M+0x5c78);}}while(0)
#define EI(sh) do{SYNC;ei=1;while(T+(sh)>=tick+32)tick+=FRAME;}while(0)
#define KEYS(p) ({SYNC;(tick-FRAME>=r->stop||key(r->keys,(p)>>8))?254u:255u;})
#define NEAR(n,x)
#define LOOP(x)
#define IRQ
#endif
#define GO(x) do{pc=(x);goto *TAB_AT(pc);}while(0)
#define JUMP(x) do{pc=(x);NEXT;}while(0)
#define NEXT do{const void*tgt_=TAB_AT(pc);if(tgt_!=&&interpret)goto *tgt_;if(RESUMED(pc))strict=0;goto again;}while(0)
static inline int key(uint32_t k,unsigned h){return h==(k&255)||h==(k>>8&255);}
%(memory)s
"""
FLAT = r"""
#define W1(x) 0u
#define IWAIT(n)
#define R(x) ((unsigned)M[x])
#define W(x) ({uint16_t w_;memcpy(&w_,M+(x),2);(unsigned)w_;})
#define WF(x) W(x)
#define PAGE(n,v,ex) TRAP(6)
#define TAB_AT(x) tab[x]
// A store that would change a byte translated as a constant stops the run.
#define S8(x,v) do{unsigned x_=(x),v_=(v);if(__builtin_expect(fixed[x_]&&M[x_]!=v_&&!HIDDEN(x_),0)){r->pc=x_;r->why=7;goto leave;}M[x_]=v_;}while(0)
#define S16(x,v) do{unsigned y_=(x),w_=(v);S8(y_,w_&255);S8((y_+1)&0xffff,w_>>8);}while(0)
"""
PAGED = r"""
#if %(waits)d
#define W1(x) ((((unsigned)(x)<0x2000)||((unsigned)(x)>=0x4000))?1u:0u)
#define W2(x) (W1(x)+W1(((unsigned)(x)+1)&0xffff))
#define IWAIT(n) T+=(unsigned)(n)*W1(pc)
#define R(x) ({unsigned a_=(x);T+=W1(a_);(unsigned)M[a_];})
#define W(x) ({unsigned a_=(x);uint16_t w_;T+=W2(a_);memcpy(&w_,M+a_,2);(unsigned)w_;})
#define WF(x) ({uint16_t w_;memcpy(&w_,M+(x),2);(unsigned)w_;})
#else
#define W1(x) 0u
#define IWAIT(n)
#define R(x) ((unsigned)M[x])
#define W(x) ({uint16_t w_;memcpy(&w_,M+(x),2);(unsigned)w_;})
#define WF(x) W(x)
#endif
#define PAGE_SW(slot_m,pg,base,dst,defpg,ex) do{unsigned np_=(pg)&255;if((slot_m)!=np_){if((slot_m)==(defpg))memcpy(dst,M+(base),8192);else if(r->tt&&(slot_m)<r->tt_pages)memcpy(r->tt+(size_t)(slot_m)*8192,M+(base),8192);if(np_==(defpg))memcpy(M+(base),dst,8192);else{if(!r->tt||np_>=r->tt_pages)TRAP(6);memcpy(M+(base),r->tt+(size_t)np_*8192,8192);}(slot_m)=np_;}T+=r->page_t?(r->page_t+(ex)):0;}while(0)
#define PAGE(n,v,ex) do{unsigned reg_=(n);if(reg_==0x50){if(!r->tt)TRAP(6);unsigned nxt_=((v)-r->tt_base)&255;if(nxt_>=r->tt_pages)TRAP(6);if(r->tt_cur!=nxt_){if(r->tt_cur<r->tt_pages)memcpy(r->tt+(size_t)r->tt_cur*8192,M,8192);memcpy(M,r->tt+(size_t)nxt_*8192,8192);r->tt_cur=nxt_;}r->tt_switches++;T+=r->page_t?(r->page_t+(ex)):0;}else if(reg_==0x54){PAGE_SW(mmu4,v,0x8000,p90_buf,90,ex);}else if(reg_==0x56){PAGE_SW(mmu6,v,0xC000,p0_buf,0,ex);}else if(reg_==0x57){PAGE_SW(mmu7,v,0xE000,p1_buf,1,ex);}else TRAP(6);}while(0)
#if %(nn32)d
#define TAB_AT(x) ((mmu4==104&&(unsigned)((x)-0x8000)<0x2000)?tab104[(x)-0x8000]:(mmu4==105&&(unsigned)((x)-0x8000)<0x2000)?tab105[(x)-0x8000]:tab[x])
#else
#define TAB_AT(x) tab[x]
#endif
#define S8(x,v) do{unsigned x_=(x),v_=(v);if(W1(x_))T+=1;if(__builtin_expect(fixed[x_]&&(mmu4==90||x_<0x8000||x_>=0xA000)&&M[x_]!=v_,0)){r->pc=x_;r->why=7;goto leave;}M[x_]=v_;}while(0)
#define S16(x,v) do{unsigned y_=(x),w_=(v);S8(y_,w_&255);S8((y_+1)&0xffff,w_>>8);}while(0)
"""


def _emit_block(mem, seeds, dynamic, alternates, inside, label, think, hook_pcs, profile, waits, vecs=(), prof_base=0):
    """Translate one contiguous/fixed code space starting at `seeds`."""
    hooks = set(hook_pcs)
    codes = {}
    todo = list(seeds)
    returns = set()
    while todo:
        pc = todo.pop()
        if pc in codes:
            continue
        if not inside(pc):
            codes[pc] = [(None, Code(f"pc={pc};goto interpret;", 1, next=False, indirect=True))]
            continue
        variants = [(None, translate(Static(mem, pc, dynamic, label=label, waits=waits, vecs=vecs)))]
        if pc in alternates:
            variants = []
            for op in sorted(alternates[pc]):
                other = bytearray(mem)
                other[pc : pc + len(op)] = op
                variants.append((op, translate(Static(other, pc, dynamic, label=label, waits=waits, vecs=vecs))))
        if waits and not (0x2000 <= pc < 0x4000):
            for _, c in variants:
                c.text = f"T+={c.size};" + c.text
        codes[pc] = variants
        for _, c in variants:
            todo.extend(c.jumps)
            if c.next or hasattr(c, "call"):
                todo.append(pc + c.size)
            if hasattr(c, "call"):
                returns.add(pc + c.size)
    entries = returns | set(seeds) | (set(alternates) & codes.keys())
    order = sorted(codes)
    live = dict.fromkeys(order, 0)
    anywhere = 0
    changed = True
    while changed:
        changed = False
        for pc in reversed(order):
            need = 0
            for op, c in codes[pc]:
                after = 0
                if c.next:
                    after |= live.get(pc + c.size, 0)
                for to in c.jumps:
                    after |= live[to]
                if c.indirect:
                    after |= anywhere
                need |= c.uses | (after & ~c.defs)
                if pc in alternates or pc in hooks:
                    need |= CZ | P_
            if need != live[pc]:
                live[pc] = need
                changed = True
        total = CZ
        for pc in entries:
            total |= live[pc]
        if total != anywhere:
            anywhere, changed = total, True
    for pc in order:
        for op, c in codes[pc]:
            after = live.get(pc + c.size, 0) if c.next else 0
            for to in c.jumps:
                after |= live[to]
            if c.indirect or pc in alternates or pc in hooks:
                after |= anywhere
            if not after & P_:
                c.text = re.sub(r"pb=[^;]*;", "", c.text)
                if not after & Z_:
                    c.text = re.sub(r"fz=[^;]*;", "", c.text)
    labels = set(entries) | (hooks & set(order))
    for i, pc in enumerate(order):
        for _, c in codes[pc]:
            labels.update(c.jumps)
            after = pc + c.size
            if c.next and (i + 1 == len(order) or order[i + 1] != after or pc in alternates):
                labels.add(after)
    near, far = {}, 0
    for i, pc in reversed(list(enumerate(order))):
        if order[i + 1 : i + 2] and order[i + 1] in labels:
            far = 0
        far += max(sum(map(int, re.findall(r"T\+=(\d+)", c.text))) for _, c in codes[pc])
        near[pc] = far
    body = []
    save_regs = "".join(f"r->reg[{i}]={n};" for i, n in enumerate(REGS))
    load_regs = "".join(f"{n}=r->reg[{i}];" for i, n in enumerate(REGS))
    for i, pc in enumerate(order):
        if pc in labels:
            prof_step = f"if(prof){{prof[last_pc]+=T-last_t;last_t=T;last_pc={pc + prof_base:#x};}}" if profile else ""
            hook_step = (
                f"if(__builtin_expect(r->hook_fn!=0,0)){{{save_regs}r->t=T;r->sp=sp;r->pc={pc:#x};"
                f"int hr_=((HookFn)(uintptr_t)r->hook_fn)(M,r);{load_regs}T=r->t;sp=r->sp;"
                f"if(r->why)goto leave;if(hr_){{pc=W(sp);sp=(sp+2)&0xffff;GO(pc);}}}}"
                if pc in hooks else ""
            )
            lbl = f"{label}{pc:04x}:;{prof_step}{hook_step}NEAR({near[pc]},{pc:#x})"
        else:
            lbl = ""
        rows = []
        for op, c in codes[pc]:
            after = pc + c.size
            text = c.text
            if c.next and (i + 1 == len(order) or order[i + 1] != after or op is not None):
                text += f"goto {label}{after:04x};"
            if op is not None:
                size = len(op)
                test = "||".join(f"M[{pc + k:#x}]!={op[k]}" for k in range(size))
                text = f"if(!({test})){{{text}}}"
            rows.append(text)
        if pc in alternates:
            rows.append(f"pc={pc:#x};goto interpret;")
        body.append(lbl + "".join(rows))
    return codes, entries, body


def generate(mem, seeds, dynamic, alternates, think=False, tt_mode=False, hook_pcs=(), profile=False, bank13=None, nn32_p104=None, nn32_p105=None, waits=False, net=False):
    """C source for the code reachable from the seeds."""
    code_lo = 0x2000 if tt_mode else 0x1000
    inside = lambda pc: code_lo <= pc < 0xC000 and any(mem[pc : pc + 4])
    vecs = (0x8000, 0x8020, 0x8023, 0x8026) if nn32_p104 is not None else ()
    # Z8 shared 0-wait BRAM Page 14 NNUE inner loops (auto-detected by opcode signature at 0x212D).
    nn_p14_vecs = (
        (0x212D, 0x222E, 0x2B1E, 0x3140, 0x3211, 0x3400)
        if (nn32_p104 is not None and tt_mode and bytes(mem[0x212D:0x2130]) == b"\x0a\x96\x2c")
        else ()
    )
    all_seeds = tuple(seeds) + nn_p14_vecs
    codes, entries, body = _emit_block(mem, all_seeds, dynamic, alternates, inside, "L", think, hook_pcs, profile, waits, vecs=vecs)
    if nn32_p104 is not None:
        nn_mem = bytearray(mem)
        nn_mem[0x8000:0xA000] = nn32_p104
        inside_nn = lambda pc: 0x8000 <= pc < 0xA000 and any(nn_mem[pc : pc + 4])
        _, entries_nn, body_nn = _emit_block(nn_mem, (0x8000, 0x8020, 0x8023, 0x8026), (), {}, inside_nn, "N", think, (), profile, waits, vecs=nn_p14_vecs, prof_base=0x8000)
        tab104_items = ",".join(f"[{pc - 0x8000:#x}]=&&N{pc:04x}" for pc in sorted(entries_nn))
        tab104_decl = f"static const void*const tab104[8192]={{[0 ... 8191]=&&interpret,{tab104_items}}};"
        if nn32_p105 is not None:
            nn5_mem = bytearray(mem)
            nn5_mem[0x8000:0xA000] = nn32_p105
            inside_nn5 = lambda pc: 0x8000 <= pc < 0xA000 and any(nn5_mem[pc : pc + 4])
            _, entries_nn5, body_nn5 = _emit_block(nn5_mem, (0x8000, 0x8020, 0x8023), (), {}, inside_nn5, "P", think, (), profile, waits, prof_base=0xA000)
            tab105_items = ",".join(f"[{pc - 0x8000:#x}]=&&P{pc:04x}" for pc in sorted(entries_nn5))
            tab104_decl += f"\nstatic const void*const tab105[8192]={{[0 ... 8191]=&&interpret,{tab105_items}}};"
            nn_body_str = "\n".join(body_nn) + "\n" + "\n".join(body_nn5)
        else:
            tab104_decl += "\nstatic const void*const tab105[8192]={[0 ... 8191]=&&interpret};"
            nn_body_str = "\n".join(body_nn)
    else:
        tab104_decl = ""
        nn_body_str = ""
    fixed = [0] * 65536
    for pc, variants in codes.items():
        if pc in alternates or not inside(pc):
            continue
        for _, c in variants:
            for at in range(pc, pc + c.size):
                if at not in dynamic:
                    fixed[at] = 1
    for pc in alternates:
        if not inside(pc):
            continue
        for op, c in codes.get(pc, ()):
            for at in range(pc, pc + c.size):
                fixed[at] = int(at >= pc + len(op) and at not in dynamic)
    loops_decl = ""
    if net:  # with the engine's bank mapped, other data lives at the addresses of the net's code
        loops_decl = f"EXPORT const uint8_t loops[]={{{','.join(map(str, net_loops(mem[0x2000:0x4000])))}}};\n"
        for at, size in build_engine.CLASSIC_NET_CODE:
            fixed[at : at + size] = [0] * size
    if bank13 is not None:
        bank_decl = (
            f"static const uint8_t b13[8192]={{{','.join(map(str, bank13))}}};\n"
            "static uint8_t b14[8192];\n"
            "#define PORT_OUT(p,v) do{if(((p)&255)==0xe3){unsigned nv_=(v)&255;"
            "if(nv_==0x8d){if(bank!=13){if(bank!=14)TRAP(11);memcpy(b14,M+0x2000,8192);memcpy(M+0x2000,b13,8192);bank=13;}}"
            "else if(nv_>=0x85&&nv_<=0x8a){if(bank!=(nv_&15)){if(bank==13||!r->net)TRAP(11);memcpy(bank==14?b14:NETB,M+0x2000,8192);bank=nv_&15;memcpy(M+0x2000,NETB,8192);}}"
            "else if(nv_==0x8e){if(bank!=14){if(HIDDEN(0x2000))memcpy(NETB,M+0x2000,8192);memcpy(M+0x2000,b14,8192);bank=14;}}"
            "else if(nv_==0x00){if(bank!=14)TRAP(11);}"
            "else TRAP(11);}}while(0)\n"
            "#define NETB (r->net+(bank-5)*8192)\n"  # divMMC banks 5..10
            "#define HIDDEN(x) (bank<11&&(x)>>13==1)\n"  # the translated code there is not mapped
        )
        bank_init = "unsigned bank=14;"
        bank_exit = "if(bank!=14){memcpy(M+0x2000,b14,8192);if(!r->why)r->why=12;}"
    else:
        bank_decl = "#define PORT_OUT(p,v) ((void)0)\n#define HIDDEN(x) 0\n"
        bank_init = ""
        bank_exit = ""
    if tt_mode:
        mmu_init = "unsigned mmu4=90,mmu6=0,mmu7=1;uint8_t p90_buf[8192],p0_buf[8192],p1_buf[8192];"
        tt_flush = (
            "if(mmu4!=90){if(r->tt&&mmu4<r->tt_pages)memcpy(r->tt+(size_t)mmu4*8192,M+0x8000,8192);memcpy(M+0x8000,p90_buf,8192);}"
            "if(mmu6!=0)memcpy(M+0xC000,p0_buf,8192);"
            "if(mmu7!=1){if(r->tt&&mmu7<r->tt_pages)memcpy(r->tt+(size_t)mmu7*8192,M+0xE000,8192);memcpy(M+0xE000,p1_buf,8192);}"
            "if(r->tt&&r->tt_cur<r->tt_pages)memcpy(r->tt+(size_t)r->tt_cur*8192,M,8192);"
        )
    else:
        mmu_init = ""
        tt_flush = ""
    table = ",".join(f"[{pc:#x}]=&&L{pc:04x}" for pc in sorted(entries))
    save_regs = "".join(f"r->reg[{i}]={n};" for i, n in enumerate(REGS))
    prof_decl = "uint64_t*prof=r->prof;unsigned last_pc=0;uint64_t last_t=T;" if profile else ""
    prof_flush = "if(prof)prof[last_pc]+=T-last_t;" if profile else ""
    mem_macros = (PAGED if tt_mode else FLAT) % {"waits": int(bool(waits)), "nn32": int(nn32_p104 is not None)}
    source = PRELUDE % {"memory": mem_macros, "regs": len(REGS), "think": bool(think)} + f"""
static const uint8_t fixed[65536]={{{','.join(map(str, fixed))}}};
static const uint8_t base[65536]={{{','.join(str(b if f else 0) for b, f in zip(mem, fixed))}}};
static uint32_t places[4096];
{bank_decl}{loops_decl}EXPORT void misses(uint32_t*out){{memcpy(out,places,sizeof places);}}
EXPORT int intact(const uint8_t*M){{
for(unsigned i=0;i<65536;i++)if(fixed[i]&&M[i]!=base[i])return i;return 0;}}
EXPORT void run(uint8_t*restrict M,Run*r){{
static const void*const tab[65536]={{[0 ... 65535]=&&interpret,{table},[{EXIT - 1:#x}]=&&again,[{EXIT:#x}]=&&done}};
{tab104_decl}
unsigned {",".join(f"{n}=r->reg[{i}]" for i, n in enumerate(REGS))};
unsigned sp=r->sp,pc,strict=1;uint64_t T=r->t,tick=r->tick,eit=-1;{mmu_init}{bank_init}
{prof_decl}
// The stub's LD A,n / LD I,A / IM 2 / EI / CALL nn; its DI runs on the way back.
a=ir=M[{STUB + 1:#x}];T+=45;ei=1;sp=(sp-2)&0xffff;M[sp]={(EXIT - 1) & 255};M[sp+1]={EXIT - 1 >> 8};
pc=WF({STUB + 8:#x});goto *tab[pc];
interpret:strict=!RESUMED(pc);if(strict){{r->slow++;places[r->slow&4095]=pc|M[pc]<<16|(unsigned)M[pc+1]<<24;}}
again:IRQ;
{interpreter()}
TRAP(8);
{chr(10).join(body)}
{nn_body_str}
TRAP(9);
done:{save_regs}
leave:{bank_exit}SYNC;{prof_flush}{tt_flush}r->t=T;r->tick=tick;r->sp=sp;if(r->why!=7)r->pc=pc;
}}
"""
    return source, codes


def opcode(mem, pc):
    return bytes(mem[pc : pc + (2 if mem[pc] in (0xCB, 0xDD, 0xED, 0xFD) else 1)])


class Run(ctypes.Structure):
    _fields_ = [("t", ctypes.c_uint64), ("tick", ctypes.c_uint64), ("stop", ctypes.c_uint64),
                ("keys", ctypes.c_uint32), ("pc", ctypes.c_uint32), ("why", ctypes.c_uint32),
                ("sp", ctypes.c_uint32), ("slow", ctypes.c_uint64),
                ("reg", ctypes.c_uint32 * len(REGS)),
                ("tt", ctypes.c_void_p),
                ("tt_base", ctypes.c_uint32), ("tt_pages", ctypes.c_uint32),
                ("tt_cur", ctypes.c_uint32), ("frame_t", ctypes.c_uint32),
                ("page_t", ctypes.c_uint32), ("tt_switches", ctypes.c_uint64),
                ("hook_fn", ctypes.c_uint64), ("prof", ctypes.c_void_p),
                ("net", ctypes.c_void_p)]

    def __init__(self, **fields):
        fields.setdefault("sp", 0xFDF0)
        fields.setdefault("frame_t", FRAME)
        fields.setdefault("tt_cur", 0xFFFFFFFF)
        super().__init__(**fields)
        self.reg[REGS.index("fz")] = self.reg[REGS.index("fz2")] = 1  # Z clear


def plan(mem, facts, bank13=None, nn32_p104=None, nn32_p105=None, waits=False):
    """Find patched bytes: the ones a fixed-address store of the code can reach."""
    dynamic = set(facts["dynamic"])
    alternates = {int(pc): {bytes.fromhex(op) for op in ops} for pc, ops in facts["ops"].items()}
    seeds = [ENTRY, *facts["seeds"]]
    tt_mode = facts.get("tt_mode", False)
    hook_pcs = tuple(facts.get("hook_pcs", ()))
    profile = facts.get("profile", False)
    while True:
        source, codes = generate(mem, seeds, dynamic, alternates, facts.get("think"),
                                 tt_mode=tt_mode, hook_pcs=hook_pcs, profile=profile,
                                 bank13=bank13, nn32_p104=nn32_p104, nn32_p105=nn32_p105, waits=waits, net=facts.get("net", False))
        starts, inside = set(codes), {}
        for pc, variants in codes.items():
            for op, c in variants:
                for at in range(pc, pc + c.size):
                    inside.setdefault(at, set()).add((pc, at < pc + len(op or opcode(mem, pc))))
        written = set(facts["written"])
        for variants in codes.values():
            for _, c in variants:
                for width, at in re.findall(r"S(8|16)\((0x[0-9a-f]+),", c.text):
                    written.update(range(int(at, 16), int(at, 16) + int(width) // 8))
        before = len(dynamic), len(alternates)
        for at in written & set(inside):
            for pc, is_op in inside[at]:
                if is_op:
                    alternates.setdefault(pc, set()).add(opcode(mem, pc))
                else:
                    dynamic.add(at)
        if before == (len(dynamic), len(alternates)):
            return source, alternates


def compile_c(source, level="-O2"):
    name = hashlib.sha256((sys.platform + level + source).encode()).hexdigest()[:20]
    CACHE.mkdir(parents=True, exist_ok=True)
    ext = ".dylib" if sys.platform == "darwin" else (".dll" if sys.platform == "win32" else ".so")
    target = CACHE / f"{name}{ext}"
    if not target.exists():
        path = CACHE / f"{name}.c"
        path.write_text(source, encoding="ascii")
        made = CACHE / f"{name}.tmp{ext}"
        if sys.platform == "darwin":
            cmd = ["clang", level, "-w", "-fno-strict-aliasing", "-shared", "-fPIC", "-o", made, path]
        elif sys.platform == "win32":
            cmd = ["gcc", level, "-fno-gcse", "-w", "-march=x86-64-v3", "-fno-strict-aliasing", "-shared",
                   "-static", "-o", made, path]
        else:
            cmd = ["cc", level, "-w", "-fno-strict-aliasing", "-shared", "-fPIC", "-o", made, path]
        subprocess.run(cmd, check=True)
        made.replace(target)
    return target


def net_loops(bank):
    """The code inside a bank of the Classic net."""
    return b"".join(bank[at - 0x2000 : at - 0x2000 + size] for at, size in build_engine.CLASSIC_NET_CODE)


def check_loops(code, net):
    """The banks in use must hold the code that was translated."""
    for at in range(0, len(net or b""), 8192):
        bank = bytes(net[at : at + 8192])
        if bank[0x1890:0x1894] == build_engine.CLASSIC_NET_MARK:
            mine = net_loops(bank)
            if bytes((ctypes.c_uint8 * len(mine)).in_dll(code, "loops")) != mine:
                raise ValueError(f"The net's code differs from the translated one at {at:#x}")


def library(path):
    code = ctypes.CDLL(str(path))
    code.run.argtypes = [ctypes.c_void_p, ctypes.POINTER(Run)]
    code.run.restype = None
    code.intact.argtypes = [ctypes.c_char_p]
    return code


@lru_cache(maxsize=None)
def blank_pages(base, count, nn32_model=None):
    """MMU pages at reset: garbage, KPK bitbase (92..94), and NN32 pages (v2 or NQV3)."""
    pages = bytearray(b"\xa5" * (count * 8192))
    at = (build_engine.NEXT["KPK_PAGE"] - base) * 8192
    if 0 <= at < len(pages):
        kpk = generate_kpk()
        pages[at : at + len(kpk)] = kpk
    nn_map = _nn32_pages(nn32_model)
    for pg, data in nn_map.items():
        off = (pg - base) * 8192
        if 0 <= off and off + len(data) <= len(pages):
            pages[off : off + len(data)] = data
    return bytes(pages)


NEXT_TUNE_FIELDS = (
    "P_STAT1", "P_RAZOR", "P_FUT1", "P_FUT2", "P_FUT3",
    "P_ASP", "P_STB_M1", "P_UNC_M1", "P_DROP", "P_STAT2",
)
NEXT_CFG_FIELDS = (
    "P_VP", "P_VN", "P_VB", "P_VR", "P_VQ",
    "P_NULL", "P_NULLR", "STAT_CAP",
    "P_LMRFROM", "P_LMRRATE", "P_LMP1", "P_LMP2", "P_LMPRATE", "P_QS",
)


def _next_image_offset(addr: int) -> int:
    if 0x2000 <= addr < 0x4000:
        return addr - 0x2000
    if 0x7000 <= addr < 0x7800:
        return 0x3000 + (addr - 0x7000)
    if 0x9000 <= addr < 0x9000 + build_engine.NEXT_HIGH:
        return 0x5000 + (addr - 0x9000)
    raise ValueError(f"Address {addr:#06x} is outside shatranj-next image")


def _encode_tune_row(spec, base_row: bytes) -> bytes:
    row_len = len(base_row)
    assert row_len in (9, 10)
    if isinstance(spec, dict):
        row = bytearray(base_row)
        for k, v in spec.items():
            if k not in NEXT_TUNE_FIELDS[:row_len]:
                raise ValueError(f"Unknown tune field {k!r}; expected {NEXT_TUNE_FIELDS[:row_len]}")
            idx = NEXT_TUNE_FIELDS.index(k)
            iv = int(v)
            if not (0 <= iv <= 255):
                raise ValueError(f"Tune field {k}={iv} out of 0..255")
            row[idx] = iv
        if row_len == 10 and "P_STAT1" in spec and "P_STAT2" not in spec:
            row[9] = min(255, 2 * row[0])
    else:
        vals = [int(v) for v in spec]
        if len(vals) == 9 and row_len == 10:
            vals.append(min(255, 2 * vals[0]))
        elif len(vals) != row_len:
            raise ValueError(f"Expected {row_len} (or 9) values per tune row, got {len(vals)}")
        for v in vals:
            if not (0 <= v <= 255):
                raise ValueError(f"Tune value {v} out of 0..255")
        row = bytearray(vals)
    if row[6] == 0 or row[7] == 0:
        raise ValueError("P_STB_M1 and P_UNC_M1 must be >= 1 (djnz counter)")
    return bytes(row)


def _encode_cfg(spec, base_cfg: bytes) -> bytes:
    cfg_len = len(base_cfg)
    assert cfg_len in (14, 15)
    fields = NEXT_CFG_FIELDS + (("CHK_CAP",) if cfg_len == 15 else ())
    if isinstance(spec, (bytes, bytearray)):
        if len(spec) == 14 and cfg_len == 15:
            cfg = bytearray(spec) + bytearray(base_cfg[14:15])
        elif len(spec) == cfg_len:
            cfg = bytearray(spec)
        else:
            raise ValueError(f"Raw cfg must be {cfg_len} bytes, got {len(spec)}")
    elif isinstance(spec, dict):
        cfg = bytearray(base_cfg)
        for k, v in spec.items():
            if k == "CHK_CAP" and cfg_len == 14:
                if int(v) != 0:
                    raise ValueError("CHK_CAP != 0 was removed in Z7 after Gate-2 REJECT (#135)")
                continue
            if k not in fields:
                raise ValueError(f"Unknown cfg field {k!r}; expected {fields}")
            iv = int(v)
            if k == "CHK_CAP" and iv == 255:
                iv = 12
            if not (0 <= iv <= 255):
                raise ValueError(f"Cfg field {k}={iv} out of 0..255")
            cfg[fields.index(k)] = iv
    else:
        vals = [int(v) for v in spec]
        if len(vals) == 14 and cfg_len == 15:
            vals.append(base_cfg[14])
        elif len(vals) != cfg_len:
            raise ValueError(f"Expected {cfg_len} cfg values, got {len(vals)}")
        for v in vals:
            if not (0 <= v <= 255):
                raise ValueError(f"Cfg value {v} out of 0..255")
        cfg = bytearray(vals)
        if cfg_len == 15 and cfg[14] == 255:
            cfg[14] = 12
    # Safety invariants: P_NULL >= P_NULLR (no underflow in null_move.inc), P_LMRFROM/P_LMP2/P_QS >= 1.
    if cfg[5] < cfg[6]:
        raise ValueError(f"P_NULL ({cfg[5]}) must be >= P_NULLR ({cfg[6]})")
    if cfg[7] < 1:
        raise ValueError(f"STAT_CAP ({cfg[7]}) must be >= 1 (1=OFF)")
    if cfg[8] < 1 or cfg[11] < 1 or not (1 <= cfg[13] <= 12):
        raise ValueError(f"Invalid P_LMRFROM={cfg[8]} / P_LMP2={cfg[11]} / P_QS={cfg[13]}")
    if cfg_len == 15 and cfg[14] > 12:
        raise ValueError(f"CHK_CAP ({cfg[14]}) must be in 0..12 (or 255->12) to keep S_LEFT <= 13 <= 15")
    return bytes(cfg)


_CFG_FLAG_ALIASES = (
    ("TT_PURE", "tt_pure"),
    ("TT_GUARD", "tt_guard"),
    ("LMR2_M", "lmr2_m"),
    ("P_LMR2", "lmr2_m"),
    ("LMR2_D", "lmr2_d"),
    ("FAST_ONE_LEGAL", "fast_one_legal"),
    ("FIX_17WRAP", "fix_17wrap"),
    ("PCLK_ON", "pclk_on"),
)


def patch_next_image(
    image: bytes,
    symbols: dict[str, int],
    *,
    tune_rows=None,
    tune_on: bool | int | None = None,
    cfg=None,
    cfg_on: bool | int | None = None,
    margin: int | None = None,
    cache_on: bool | int | None = None,
    tt_pure: bool | int | None = None,
    tt_guard: int | None = None,
    lmr2_m: int | None = None,
    lmr2_d: int | None = None,
    fast_one_legal: int | None = None,
    fix_17wrap: bool | int | None = None,
    pclk_on: bool | int | None = None,
    pclk_scale=None,
    frames: int | None = None,
) -> bytes:
    """Patch shatranj-next runtime data bytes (no DLL recompilation required).

    Frozen Next images support `frames`, `margin`, `cache_on`, `tt_pure`,
    `fast_one_legal`, `fix_17wrap`, `pclk_on`, and `pclk_scale` (7 bytes).
    Legacy Z4..Z8 `tune_rows`/`cfg`/`tt_guard`/`lmr2_*` options remain supported
    only when the target image defines those symbols.
    """
    if len(image) != build_engine.NEXT_SIZE:
        raise ValueError(f"Expected {build_engine.NEXT_SIZE}-byte Next image, got {len(image)}")
    buf = bytearray(image)
    row_len = 10 if "nn_cfg_tab" in symbols else 9
    cfg_len = 15 if "cx_chk_cap" in symbols else 14
    flag_vals = {
        "tt_pure": tt_pure,
        "tt_guard": tt_guard,
        "lmr2_m": lmr2_m,
        "lmr2_d": lmr2_d,
        "fast_one_legal": fast_one_legal,
        "fix_17wrap": fix_17wrap,
        "pclk_on": pclk_on,
    }
    if isinstance(cfg, dict):
        cfg_copy = None
        for alias, fname in _CFG_FLAG_ALIASES:
            if alias in cfg:
                if cfg_copy is None:
                    cfg_copy = dict(cfg)
                val = cfg_copy.pop(alias)
                if flag_vals[fname] is None:
                    flag_vals[fname] = val
        if cfg_copy is not None:
            cfg = cfg_copy or None
    tt_pure = flag_vals["tt_pure"]
    tt_guard = flag_vals["tt_guard"]
    lmr2_m = flag_vals["lmr2_m"]
    lmr2_d = flag_vals["lmr2_d"]
    fast_one_legal = flag_vals["fast_one_legal"]
    fix_17wrap = flag_vals["fix_17wrap"]
    pclk_on = flag_vals["pclk_on"]
    if frames is not None:
        if not (1 <= int(frames) <= 65535):
            raise ValueError(f"frames={frames} out of 1..65535")
        struct.pack_into("<H", buf, _next_image_offset(0x2006), int(frames))
    if margin is not None:
        if not (0 <= int(margin) <= 255):
            raise ValueError(f"margin={margin} out of 0..255")
        buf[_next_image_offset(symbols["nn_margin_val"])] = int(margin)
    if cache_on is not None:
        buf[_next_image_offset(symbols["nn_cache_on"])] = 1 if cache_on else 0
    if tt_pure is not None:
        buf[_next_image_offset(symbols["nn_tt_pure"])] = 1 if tt_pure else 0
    if tt_guard is not None:
        iv = int(tt_guard)
        if iv not in (0, 1, 2):
            raise ValueError(f"tt_guard={iv} must be 0, 1, or 2")
        buf[_next_image_offset(symbols["nn_tt_guard"])] = iv
    if lmr2_m is not None:
        iv = int(lmr2_m)
        if not (0 <= iv <= 255):
            raise ValueError(f"lmr2_m={iv} must be 0..255 (0=OFF)")
        buf[_next_image_offset(symbols["nn_lmr2_m"])] = iv
    if lmr2_d is not None:
        iv = int(lmr2_d)
        if not (3 <= iv <= 9):
            raise ValueError(f"lmr2_d={iv} must be 3..9 (default 5)")
        buf[_next_image_offset(symbols["nn_lmr2_d"])] = iv
    if fast_one_legal is not None:
        iv = int(fast_one_legal)
        if not (0 <= iv <= 6):
            raise ValueError(f"fast_one_legal={iv} must be 0..6")
        buf[_next_image_offset(symbols["nn_fast_1leg"])] = iv
    if fix_17wrap is not None:
        buf[_next_image_offset(symbols["nn_fix17"])] = 1 if fix_17wrap else 0
    if pclk_on is not None:
        buf[_next_image_offset(symbols["nn_pclk_on"])] = 1 if pclk_on else 0
    if pclk_scale is not None:
        vals = [int(v) for v in pclk_scale]
        if len(vals) != 7 or any(not (1 <= v <= 255) for v in vals):
            raise ValueError(f"pclk_scale must be 7 ints in 1..255, got {vals}")
        off = _next_image_offset(symbols["nn_pclk_scale"])
        buf[off : off + 7] = bytes(vals)
    if cfg is not None:
        cfg_off = _next_image_offset(symbols["nn_cfg_tab"])
        cur_cfg = bytes(buf[cfg_off : cfg_off + cfg_len])
        buf[cfg_off : cfg_off + cfg_len] = _encode_cfg(cfg, cur_cfg)
        if cfg_on is None:
            cfg_on = 1
    if cfg_on is not None:
        buf[_next_image_offset(symbols["nn_cfg_on"])] = 1 if cfg_on else 0
    if tune_rows is not None:
        tab_off = _next_image_offset(symbols["nn_tune_tab"])
        tab_sz = 7 * row_len
        if isinstance(tune_rows, (bytes, bytearray)):
            if len(tune_rows) == 63 and row_len == 10:
                for r in range(7):
                    cur = bytes(buf[tab_off + r * 10 : tab_off + (r + 1) * 10])
                    buf[tab_off + r * 10 : tab_off + (r + 1) * 10] = _encode_tune_row(
                        tune_rows[r * 9 : (r + 1) * 9], cur
                    )
            elif len(tune_rows) == tab_sz:
                for r in range(7):
                    _encode_tune_row(tune_rows[r * row_len : (r + 1) * row_len], bytes(row_len))
                buf[tab_off : tab_off + tab_sz] = tune_rows
            else:
                raise ValueError(f"Raw tune_rows must be {tab_sz} (or 63) bytes, got {len(tune_rows)}")
        elif isinstance(tune_rows, dict) and all(isinstance(k, int) for k in tune_rows):
            for r, spec in tune_rows.items():
                if not (0 <= r < 7):
                    raise ValueError(f"Tune row index {r} out of 0..6")
                cur = bytes(buf[tab_off + r * row_len : tab_off + (r + 1) * row_len])
                buf[tab_off + r * row_len : tab_off + (r + 1) * row_len] = _encode_tune_row(spec, cur)
        elif isinstance(tune_rows, dict) or (
            hasattr(tune_rows, "__len__") and len(tune_rows) in (9, 10) and all(isinstance(x, int) for x in tune_rows)
        ):
            for r in range(7):
                cur = bytes(buf[tab_off + r * row_len : tab_off + (r + 1) * row_len])
                buf[tab_off + r * row_len : tab_off + (r + 1) * row_len] = _encode_tune_row(tune_rows, cur)
        else:
            rows = list(tune_rows)
            if len(rows) != 7:
                raise ValueError(f"Expected 7 tune rows, got {len(rows)}")
            for r, spec in enumerate(rows):
                cur = bytes(buf[tab_off + r * row_len : tab_off + (r + 1) * row_len])
                buf[tab_off + r * row_len : tab_off + (r + 1) * row_len] = _encode_tune_row(spec, cur)
        if tune_on is None:
            tune_on = 1
    if tune_on is not None:
        buf[_next_image_offset(symbols["nn_tune_on"])] = 1 if tune_on else 0
    return bytes(buf)


def phase_row_for(position: bytes) -> int:
    """Return 7-bucket phase index matching NQV3 6f + KPK: 0..5 nets, 6 = <=7p KPK."""
    text = bytes(position[:64])
    count = 64 - text.count(b".")
    if count <= 7:
        return 6
    has_q = (b"Q" in text) or (b"q" in text)
    if count <= 16:
        return 0 if has_q else 1
    if count <= 24:
        return 2 if has_q else 3
    return 4 if count <= 28 else 5


def phase_frames_for(position: bytes, plan) -> int:
    """Host-side nominal P_FRAMES (0x2006) by root phase (0 B engine cost).

    `plan` accepts:
      - int: constant frames
      - 3-seq: (le16, 17..24, ge25)  [Classic 193500ae style]
      - 6-seq: (net0..net5)          [<=7p uses net1 (8-16 -Q)]
      - 7-seq: (net0..net5, kpk_le7) [full 7-bucket control]
    """
    if isinstance(plan, int):
        return plan
    row = phase_row_for(position)
    n = len(plan)
    if n == 7:
        return int(plan[row])
    if n == 6:
        return int(plan[1 if row == 6 else row])
    if n == 3:
        if row in (0, 1, 6):
            return int(plan[0])
        if row in (2, 3):
            return int(plan[1])
        return int(plan[2])
    raise ValueError(f"phase_frames plan must be int or length 3, 6, or 7 (got {n})")


class NativeEngine(Z80Engine):
    """Drop-in replacement of Z80Engine without guard, observers or memory traps.

    One translation serves every image that differs from its own only in bytes
    read from memory: data, and the operands listed in `extra` when it was built.
    """

    def __init__(self, file, code=None, *, tt_base=0, tt_pages=None, frame_t=FRAME,
                 page_t=17, keep_tt=False, hook_fn=0, hook_pcs=(), profile=False, waits=False, net=None,
                 nn32_model=None, phase_frames=None, net_layout="auto"):
        net = self._net_init = build_engine.net_sets(net) if net else None
        self.net_layout = build_engine.resolve_net_layout(len(net) // 49152, net_layout) if net else net_layout
        self.net = (ctypes.c_uint8 * len(net)).from_buffer_copy(net) if net else None  # divMMC banks 5..10, for each net
        self.image = file if isinstance(file, bytes) else Path(file).read_bytes()
        self.tt_base = tt_base
        self.tt_pages = (NEXT_PAGES if len(self.image) == build_engine.NEXT_SIZE else 0) if tt_pages is None else tt_pages
        self.frame_t = frame_t
        self.page_t = page_t
        self.keep_tt = keep_tt
        self.hook_fn = hook_fn
        self.hook_pcs = tuple(hook_pcs)
        self.profile = profile
        self.waits = waits
        self.nn32_model = str(Path(nn32_model).resolve()) if nn32_model is not None else None
        self.phase_frames = phase_frames
        self.tt_switches = 0
        self.prof_buf = (ctypes.c_uint64 * 81920)() if profile else None
        self.keys = ()
        self.reset()
        self.code = code or library(build(
            self.image, tt_base=self.tt_base, tt_pages=self.tt_pages,
            frame_t=self.frame_t, page_t=self.page_t,
            hook_pcs=self.hook_pcs, profile=self.profile, waits=self.waits, net=net,
            nn32_model=self.nn32_model, net_layout=self.net_layout,
        ))
        at = self.code.intact(bytes(loaded(self.image)))
        if at:
            raise ValueError(f"Image differs from the translated one at {at:#06x}")
        check_loops(self.code, net)
        self.slow = 0

    def reset(self):
        super().reset()
        if self.tt_pages:
            self.tt_buf = (ctypes.c_uint8 * (self.tt_pages * 8192)).from_buffer_copy(
                blank_pages(self.tt_base, self.tt_pages, self.nn32_model)
            )
            self.tt_cur = 0xFFFFFFFF
        else:
            self.tt_buf = None
            self.tt_cur = 0xFFFFFFFF
        if self.prof_buf is not None:
            ctypes.memset(self.prof_buf, 0, ctypes.sizeof(self.prof_buf))
        if self.net is not None:
            ctypes.memmove(self.net, self._net_init, len(self._net_init))

    def set_next_tune(
        self, symbols, *, tune_rows=None, tune_on=None, cfg=None, cfg_on=None,
        margin=None, cache_on=None, tt_pure=None, tt_guard=None, lmr2_m=None,
        lmr2_d=None, fast_one_legal=None, fix_17wrap=None, pclk_on=None,
        pclk_scale=None, frames=None,
    ):
        """Mutate Next runtime tune/cfg tables & flags in RAM without recompiling the DLL."""
        alias_set = {fname for alias, fname in _CFG_FLAG_ALIASES if isinstance(cfg, dict) and alias in cfg}
        patched = patch_next_image(
            self.image, symbols, tune_rows=tune_rows, tune_on=tune_on,
            cfg=cfg, cfg_on=cfg_on, margin=margin, cache_on=cache_on,
            tt_pure=tt_pure, tt_guard=tt_guard, lmr2_m=lmr2_m, lmr2_d=lmr2_d,
            fast_one_legal=fast_one_legal, fix_17wrap=fix_17wrap, pclk_on=pclk_on,
            pclk_scale=pclk_scale, frames=frames,
        )
        at = self.code.intact(bytes(loaded(patched)))
        if at:
            raise ValueError(f"Patched Next image differs from translated code at {at:#06x}")
        self.image = patched
        row_len = 10 if "nn_cfg_tab" in symbols else 9
        cfg_len = 15 if "cx_chk_cap" in symbols else 14
        # Mirror updated data bytes into live spans so ongoing keep_tt sessions pick them up immediately.
        new_spans = z80_harness.memory_map(patched)
        addrs = []
        if frames is not None:
            addrs.append((0x2006, 2))
        if margin is not None:
            addrs.append((symbols["nn_margin_val"], 1))
        if cache_on is not None:
            addrs.append((symbols["nn_cache_on"], 1))
        if tt_pure is not None or "tt_pure" in alias_set:
            addrs.append((symbols["nn_tt_pure"], 1))
        if tt_guard is not None or "tt_guard" in alias_set:
            addrs.append((symbols["nn_tt_guard"], 1))
        if lmr2_m is not None or "lmr2_m" in alias_set:
            addrs.append((symbols["nn_lmr2_m"], 1))
        if lmr2_d is not None or "lmr2_d" in alias_set:
            addrs.append((symbols["nn_lmr2_d"], 1))
        if fast_one_legal is not None or "fast_one_legal" in alias_set:
            addrs.append((symbols["nn_fast_1leg"], 1))
        if fix_17wrap is not None or "fix_17wrap" in alias_set:
            addrs.append((symbols["nn_fix17"], 1))
        if pclk_on is not None or "pclk_on" in alias_set:
            addrs.append((symbols["nn_pclk_on"], 1))
        if pclk_scale is not None:
            addrs.append((symbols["nn_pclk_scale"], 7))
        if cfg is not None:
            addrs.append((symbols["nn_cfg_tab"], cfg_len))
        if cfg_on is not None or cfg is not None:
            addrs.append((symbols["nn_cfg_on"], 1))
        if tune_rows is not None:
            addrs.append((symbols["nn_tune_tab"], 7 * row_len))
        if tune_on is not None or tune_rows is not None:
            addrs.append((symbols["nn_tune_on"], 1))
        updated = []
        for (base, cur_data), (_, ref_data) in zip(self.spans, new_spans):
            b = bytearray(cur_data)
            for addr, length in addrs:
                if base <= addr and addr + length <= base + len(b):
                    off = addr - base
                    b[off : off + length] = ref_data[off : off + length]
            updated.append((base, bytes(b)))
        self.spans = updated

    def net_set(self, position):
        """Offset of the banks that the host has loaded (1, 3, 4, 6, 7-lt8, 7-split, or 8 nets)."""
        n = len(self.net) // 49152
        return 49152 * build_engine.select_net(position, n, self.net_layout)

    def execute(self, position, cycles=BUDGET, depth=None, start=0):
        mem = bytearray(65536)
        mem[0x1000:0xC000] = b"\xa5" * 0xB000
        if self.tt_pages:
            if not self.keep_tt:
                ctypes.memmove(
                    self.tt_buf,
                    blank_pages(self.tt_base, self.tt_pages, self.nn32_model),
                    ctypes.sizeof(self.tt_buf),
                )
                self.tt_cur = 0xFFFFFFFF
            mem[0:0x2000] = b"\xa5" * 0x2000
            if self.tt_cur < self.tt_pages:
                off = self.tt_cur * 8192
                mem[0:0x2000] = bytes(self.tt_buf[off : off + 8192])
        for address, data in self.spans:
            mem[address : address + len(data)] = data
        im2_page = 0x7E if len(self.image) == build_engine.NEXT_SIZE else 0xFE if self.net else 0xC0  # 0xFE: as THINK
        mem[STUB : STUB + 11] = bytes((0x3E, im2_page)) + bytes.fromhex("ed47 ed5e fb cd0020 f3")
        mem[0x2010:0x2053] = position
        limit = struct.unpack_from("<H", mem, 0x2006)[0]
        target_frames = (
            phase_frames_for(position, self.phase_frames) if self.phase_frames is not None else limit
        )
        frames = min(target_frames, cycles // self.frame_t - 5)
        if frames < 1:
            raise ValueError("Insufficient budget for the frame clock")
        struct.pack_into("<H", mem, 0x2006, frames)
        depths = mem[0x2009]
        if depth is not None:
            mem[0x2009] = depth
        struct.pack_into("<H", mem, 0x5C78, start)
        keys = [*self.keys, 0x100, 0x100][:2]
        state = Run(
            tick=self.frame_t,
            stop=cycles - 5 * self.frame_t,
            frame_t=self.frame_t,
            page_t=self.page_t,
            tt=ctypes.addressof(self.tt_buf) if self.tt_buf is not None else None,
            tt_base=self.tt_base,
            tt_pages=self.tt_pages,
            tt_cur=self.tt_cur,
            hook_fn=self.hook_fn,
            prof=ctypes.addressof(self.prof_buf) if self.prof_buf is not None else None,
            net=ctypes.addressof(self.net) + self.net_set(position) if self.net is not None else None,
            keys=sum((k & 255 if k < 256 else 1) << 8 * i for i, k in enumerate(keys)),
        )
        self.memory = mem
        self.code.run((ctypes.c_char * 65536).from_buffer(mem), ctypes.byref(state))
        self.state = state
        self.slow += state.slow
        self.tt_cur = state.tt_cur
        self.tt_switches = state.tt_switches
        if state.why or state.sp != 0xFDF0:
            raise RuntimeError(f"CX5 native: trap {state.why} at {state.pc:#06x}")
        struct.pack_into("<H", mem, 0x2006, limit)
        mem[0x2009] = depths
        self.spans = [(a, bytes(mem[a : a + len(data)])) for a, data in self.spans]
        self.elapsed = state.t
        self.frames = (struct.unpack_from("<H", mem, 0x5C78)[0] - start) & 65535
        self.depth, self.status, self.nodes = struct.unpack_from("<BBI", mem, 0x200A)
        self.score = struct.unpack_from("<h", mem, 0x2059)[0]
        self.move = bytes(mem[0x2053:0x2059]).split(b"\0")[0].decode("ascii")
        return self.move, state.t

    def exercise(self, number, position):
        self.execute(position, depth=(None, 4, 6)[number % 3])


def think_memory(image, symbols):
    """RAM of a Classic game with the engine mapped and no opening book."""
    mem = bytearray(65536)
    mem[0x2000:0x4000] = image[:8192]
    mem[0x9000 : 0x9000 + build_engine.CLASSIC_HIGH] = image[8192 : 8192 + build_engine.CLASSIC_HIGH]
    mem[build_engine.CLASSIC_THINK_AT : build_engine.CLASSIC_WINDOW_END] = image[build_engine.CLASSIC_SIZE :]
    mem[0xFE00:0xFF01] = b"\xfd" * 257
    mem[0xFDFD] = 0xC3  # JP (0xFDFE): the frame routine or think_isr
    isr = symbols["frame_clock_isr"]
    struct.pack_into("<H", mem, 0xFDFE, isr)
    mem[isr : isr + 12] = mem[0x2121:0x212D]  # the game's routine counts frames like cpu_isr
    book = symbols["book_call"]
    mem[book : book + 3] = b"\xaf\x3c\xc9"  # XOR A / INC A / RET: not in the book
    mem[STUB : STUB + 11] = bytes.fromhex("3efe ed47 ed5e fb cd0000 f3")
    mem[symbols["_netchesszx_cpu_level"]] = 14  # LEVEL 9
    mem[symbols["_spectrum_gui_side_panels_visible_state"]] = 1
    return mem


class ThinkEngine:
    """CX5 with THINK's page: `call` runs one of its routines, as the game does.

    `image` is the Classic engine followed by the page; `symbols` has both maps.
    `mem` is the game's RAM: the caller sets the board and reads the answers.
    """

    def __init__(self, image, symbols, code=None, net=None):
        self.symbols = symbols
        self.start = think_memory(image, symbols)
        self.banks = net = build_engine.net_sets(net) if net else None
        self.code = code or library(build(image, symbols=symbols, net=net))
        at = self.code.intact(bytes(self.start))
        if at:
            raise ValueError(f"Image differs from the translated one at {at:#06x}")
        check_loops(self.code, net)

    def reset(self):
        """A new game."""
        self.mem = bytearray(self.start)
        self.buffer = (ctypes.c_char * 65536).from_buffer(self.mem)
        self.net = (ctypes.c_uint8 * 49152).from_buffer_copy(self.banks) if self.banks else None  # divMMC banks 5..10
        self.state = Run(net=ctypes.addressof(self.net) if self.net is not None else None)
        self.call("load")

    def call(self, op, tick=FRAME, de=None):
        """T-states of one routine; the frame interrupt first comes at `tick`."""
        state = self.state
        struct.pack_into("<H", self.mem, STUB + 8, self.symbols[op])
        state.t, state.tick, state.sp = 0, tick, 0xFDF0
        state.stop = FRAME * (1100 if op == "search" else 3)  # LEVEL 9 may take 1020 frames
        if de is not None:
            state.reg[REGS.index("de")] = de
        self.code.run(self.buffer, ctypes.byref(state))
        if state.why or state.sp != 0xFDF0:
            raise RuntimeError(f"CX5 native: trap {state.why} at {state.pc:#06x} in {op}")
        return state.t

    def exercise(self, number, position):
        reply, self.last = getattr(self, "last", position), position
        self.mem[self.symbols["_netchesszx_cpu_level"]] = 10 + number % 5
        drill(self, position, reply, (reply, position)[number % 2], (40, 3, 150)[number % 3])


class Z80Think(ThinkEngine):
    """The same routines on the emulator, to check ThinkEngine against."""

    def __init__(self, image, symbols, net=None):
        self.symbols = symbols
        self.start = think_memory(image, symbols)
        self.bank13 = _classic_bank13(image)
        self.banks = build_engine.net_sets(net)[:49152] if net else None

    def reset(self):
        self.cpu = z80_harness.z80.Z80Machine()
        self.mem = self.cpu.memory
        self.mem[:] = self.start
        self.cpu.set_breakpoint(EXIT)
        self.cpu.set_input_callback(lambda port: 255)
        if self.bank13 is not None:
            self.cpu.set_output_callback(z80_harness.divmmc(self.cpu, self.bank13, self.banks))
        self.call("load")

    def call(self, op, tick=FRAME, de=None):
        cpu = self.cpu
        struct.pack_into("<H", self.mem, STUB + 8, self.symbols[op])
        cpu.pc, cpu.sp = STUB, 0xFDF0
        if de is not None:
            cpu.de = de
        elapsed = 0
        while cpu.pc != EXIT:  # the interrupt clock of Z80Engine.execute
            before = cpu.frame_tick
            cpu.ticks_to_stop = tick - elapsed
            cpu.run()
            elapsed += (cpu.frame_tick - before) % 100000
            if elapsed >= tick:
                while elapsed < tick + 32 and cpu.pc != EXIT:
                    before = cpu.frame_tick
                    accepted = cpu.on_handle_active_int()
                    if not accepted:
                        cpu.ticks_to_stop = 1
                        cpu.run()
                    elapsed += (cpu.frame_tick - before) % 100000
                    if accepted:
                        break
                tick += FRAME
        return elapsed


def drill(engine, position, reply, asked, slices):
    """One turn of a game with THINK, and what each call left.

    THINK guesses the move from `position`, thinks on `reply` for some idle
    frames and then has to answer `asked`: a hit when it is `reply`.
    """
    symbols, mem = engine.symbols, engine.mem
    seen = []

    def board(snap):
        mem[0x5F60:0x5FA0] = snap[:64]
        at = symbols["_side_to_move"]
        mem[at : at + 3] = snap[64:]

    def call(op, **how):
        seen.append((op, engine.call(op, **how), mem[symbols["ponder_state"]],
                     bytes(mem[0x2053:0x205B]), bytes(mem[0x200A:0x2010]), bytes(mem[0x5C78:0x5C7A])))

    board(position)
    call("turn")
    for _ in range(slices):
        state = mem[symbols["ponder_state"]]
        if state == 2:
            call("turn")
            board(reply)
            call("reply")
        elif state == 4:
            break
        call("slice", tick=FRAME - 5454)  # the game polls the keyboard first
    mem[0xC300:0xC343] = asked
    call("search", de=0xC300)
    return seen


def think_image(shatranj_root=build_engine.ROOT, net=False):
    """The Classic engine with THINK's page, the symbols of both and, if asked for, the banks of its net.

    The addresses of the game's own variables are those of one firmware build:
    any free RAM serves, because none of the game's code runs here.
    """
    target = "shatranj-classic-net" if net else "shatranj-classic"
    image, *banks, text = build_engine.shatranj_classic_net() if net else build_engine.shatranj_classic()
    symbols = build_engine.map_symbols(text)
    game = {"frame_clock_isr": 0xC649, "ponder_state": 0x65C0, "ponder_undo": 0x65C1,
            "ponder_move": 0x65C6, "_side_to_move": 0xE413, "_castle_rights": 0xE414,
            "_ep_square": 0xE415, "_netchesszx_cpu_level": 0xE44F,
            "_spectrum_gui_side_panels_visible_state": 0xE47D,
            "_spectrum_net_runtime_wait_frame_plain": 0xC227}
    with tempfile.TemporaryDirectory(prefix="cx5_think_") as tmp:
        folder = Path(tmp)
        (folder / "cx5_classic.inc").write_bytes(build_engine.target_include(symbols, target))
        (folder / "classic_think_defs.asm").write_text(
            "".join(f"PUBLIC {name}\nDEFC {name} = {value:#x}\n" for name, value in game.items()))
        (folder / "think.asm").write_text('INCLUDE "asm/spectrum/think_classic_page.asm"\n')
        subprocess.run(["z88dk-z80asm", "-b", "-m", f"-I={Path(shatranj_root).resolve()}", "think.asm"],
                       cwd=folder, check=True)
        page = (folder / "think.bin").read_bytes()
        symbols |= build_engine.parse_map(folder / "think.map")
    return image[:build_engine.CLASSIC_SIZE] + page, symbols, *banks


def loaded(image):
    mem = bytearray(65536)
    for address, data in build_engine.memory_map(image):
        mem[address : address + len(data)] = data
    return mem


def training():
    """Random legal positions, only to exercise the code."""
    import random
    import sys

    sys.path.insert(0, str(CACHE.parent / "pychess"))
    import chess

    rng = random.Random(1)
    while True:
        board = chess.Board()
        for _ in range(rng.randrange(120)):
            if not board.is_game_over():
                board.push(rng.choice(list(board.legal_moves)))
        if not board.is_game_over():
            yield z80_harness.snapshot(board)


def _classic_bank13(image):
    sizes = (
        build_engine.CLASSIC_SIZE,
        build_engine.CLASSIC_SIZE + build_engine.CLASSIC_WINDOW_END - build_engine.CLASSIC_THINK_AT,
    )
    if len(image) not in sizes:
        return None
    bank = bytearray(8192)
    off = build_engine.CLASSIC_RELAC_AT - 0x2000
    bank[off : off + build_engine.CLASSIC_RELAC_SIZE] = build_engine.classic_relac()[0]
    return bytes(bank)


def study(mem, facts, make, positions=300, bank13=None, nn32_p104=None, nn32_p105=None, waits=False):
    """Learn what an image patches and where its indirect jumps go.

    `make` gives the engine that runs a translation of `mem`.
    """
    extra_eg = ()
    if nn32_p104 is not None:
        # Random 0..119-ply training() games never reach <=7p; seed KPK/endgame paths so slow == 0 on 2..32p.
        extra_eg = tuple(
            z80_harness.fen_to_snapshot(f)
            for f in (
                "8/8/4k3/8/4P3/4K3/8/8 w - - 0 1",            # 3p pure KPK
                "8/8/3k4/8/2K1B3/5N2/8/8 w - - 0 1",         # 4p KBNK
                "6k1/5p2/6p1/8/8/6P1/5P2/4R1K1 w - - 0 1",   # 7p R+2P vs 2P
                "4k3/4p3/8/8/3Q4/8/4P3/4K3 w - - 0 1",       # 5p Q+P vs P
            )
        )
    while True:
        source, alternates = plan(mem, facts, bank13, nn32_p104=nn32_p104, nn32_p105=nn32_p105, waits=waits)
        engine = make(library(compile_c(source, "-O0")))
        new, fresh, known = False, True, set(facts["written"])
        seq = (*extra_eg, *(pos for _, pos in zip(range(positions), training())))
        for i, position in enumerate(seq):
            try:
                if fresh:
                    engine.reset()
                    fresh = False
                engine.exercise(i, position)
            except RuntimeError:
                if engine.state.why != 7:
                    raise
                if engine.state.pc in known:  # already translated as a byte that changes
                    raise
                facts["written"].append(engine.state.pc)
                new = fresh = True
        seen = (ctypes.c_uint32 * 4096)()
        engine.code.misses(seen)
        for v in set(seen) - {0}:
            pc, now = v & 0xFFFF, bytes([v >> 16 & 255, v >> 24 & 255])
            now = opcode(now, 0)
            if pc in alternates:
                if now not in alternates[pc]:
                    alternates[pc].add(now)
                    facts["ops"].setdefault(str(pc), []).append(now.hex())
                    new = True
            elif pc not in facts["seeds"]:
                facts["seeds"].append(pc)
                new = True
        if not new:
            return facts
        facts["written"] = sorted(set(facts["written"]))


def build(image, extra=(), level="-O2", symbols=None, *,
          tt_base=0, tt_pages=None, frame_t=FRAME, page_t=17, hook_pcs=(), profile=False, waits=False, net=None,
          nn32_model=None, net_layout="auto"):
    """Compiled translation of an image, from the cache when it exists.

    `extra` lists addresses whose bytes other images will change. With
    `symbols` the image carries THINK's page and takes real interrupts.
    """
    if tt_pages is None:
        tt_pages = NEXT_PAGES if (not symbols and len(image) == build_engine.NEXT_SIZE) else 0
    tt_mode = bool(tt_pages)
    mp = str(Path(nn32_model).resolve()) if nn32_model is not None else None
    bp = blank_pages(0, NEXT_PAGES, mp) if (tt_mode and tt_pages >= 106 and tt_base == 0) else None
    nn32_p104 = bp[104 * 8192 : 105 * 8192] if bp is not None else None
    nn32_p105 = bp[105 * 8192 : 106 * 8192] if bp is not None else None
    hook_pcs = tuple(sorted(set(hook_pcs)))
    bank13 = _classic_bank13(image)
    key = image + repr((sorted(extra), tt_mode, hook_pcs, profile, bool(nn32_p104), bool(nn32_p105), bool(waits))).encode() + (bank13 or b"") + (nn32_p104 or b"") + (nn32_p105 or b"")
    if net:
        key += b"net" + net_loops(net) + net[0x1890:0x1894]  # without its mark the net stays off, and its code untranslated
    if symbols:
        key += json.dumps(symbols, sort_keys=True).encode()
        mem = think_memory(image, symbols)
        entries = "load", "turn", "reply", "slice", "search", "think_isr"
        seeds = [symbols[name] for name in entries]  # reached from untranslated code
        make = lambda code: ThinkEngine(image, symbols, code, net)
    else:
        mem, seeds = loaded(image), []
        make = lambda code: NativeEngine(
            image, code, tt_base=tt_base, tt_pages=tt_pages,
            frame_t=frame_t, page_t=page_t, profile=False, waits=waits, net=net,
            nn32_model=mp, net_layout=net_layout,
        )
    if net:
        for at, size in build_engine.CLASSIC_NET_CODE:
            mem[at : at + size] = net[at - 0x2000 : at - 0x2000 + size]
    note = CACHE / f"{hashlib.sha256(key).hexdigest()[:20]}.json"
    if not note.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        facts = {"dynamic": [], "ops": {}, "seeds": seeds, "written": sorted(extra),
                 "think": bool(symbols), "tt_mode": tt_mode,
                 "hook_pcs": list(hook_pcs), "profile": profile, "net": bool(net)}
        note.write_text(json.dumps(study(mem, facts, make, bank13=bank13, nn32_p104=nn32_p104, nn32_p105=nn32_p105, waits=waits)))
    facts = json.loads(note.read_text())
    facts["tt_mode"] = tt_mode
    facts["hook_pcs"] = list(hook_pcs)
    facts["profile"] = profile
    return compile_c(plan(mem, facts, bank13, nn32_p104=nn32_p104, nn32_p105=nn32_p105, waits=waits)[0], level)


def compare(engines, positions, depths):
    for number, position in enumerate(positions):
        answers = []
        for engine in engines:
            engine.reset()
            engine.execute(position, depth=depths[number % 2])
            answers.append((engine.move, engine.score, engine.depth, engine.nodes,
                            engine.elapsed, engine.frames, engine.status))
        assert answers[0] == answers[1], (number, answers)


if __name__ == "__main__":
    # Self-check: the reference image, twelve positions, against the emulator, and six with the Classic net.
    import argparse
    from itertools import islice

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shatranj", type=Path, help="also check THINK using this Shatranj source tree")
    args = parser.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / "reference.bin"
    path.write_bytes(build_engine.assemble_shatranj()[0])
    compare((NativeEngine(path), Z80Engine(path)), islice(training(), 12), (None, 5))
    print("[OK] CX5 native plays 12 positions like the emulator")
    image, banks, _ = build_engine.shatranj_classic_net()
    compare((NativeEngine(image, net=banks), Z80Engine(image, net=banks)), islice(training(), 6), (None, 5))
    print("[OK] CX5 native with the Classic net plays 6 positions like the emulator")
    # With THINK: four turns of a game, every call against the emulator.
    if args.shatranj is None:
        sys.exit(0)
    boards = list(islice(training(), 12))
    for net in (False, True):
        image, symbols, *banks = think_image(args.shatranj, net)
        engines = ThinkEngine(image, symbols, None, *banks), Z80Think(image, symbols, *banks)
        for engine in engines:
            engine.reset()
        for number in range(4):
            position, reply, other = boards[3 * number : 3 * number + 3]
            answers = [drill(engine, position, reply, (reply, other)[number % 2], (150, 30)[number % 2])
                       for engine in engines]
            assert answers[0] == answers[1], (number, answers)
        print(f"[OK] CX5 native with THINK{' and the net' if net else ''} plays 4 turns like the emulator")
