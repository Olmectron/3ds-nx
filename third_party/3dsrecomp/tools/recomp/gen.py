"""Function discovery and C emission for a 3DS ARM11 program.

Each guest function becomes `void f_XXXXXXXX(CPU *c, u32 entry)`. entry 0 starts at the function's address;
entry k > 0 resumes at the k-th return site (the instruction after a call) so the dispatcher can continue a guest
call chain whose host frames were unwound. Guest registers live in C locals inside a function and in the CPU struct
across calls. Direct calls are C calls followed by a check that the callee returned where expected; tail branches
and indirect jumps are `musttail` calls.
"""
import bisect
import os
import re
import struct
import sys
from collections import defaultdict

from . import arm
from . import thumb
from .ins import B, CALL, ICALL, JMP, SVC, UDF, OP, COND_C
from . import flags
from . import rtti


def fname(key):
    return ('t_%08x' if key & 1 else 'f_%08x') % (key & ~1)


_FUNCTION = re.compile(r'\b[ft]_[0-9a-f]{8}\b')  # (a name fname gives)


def code_head(names):
    """How a file of the program's C starts: the runtime's header and a prototype for each function the file names, in address order.
    Not guest.h, which has a prototype for every function of the program: it changes whenever one function appears or goes, and
    every file that included it was then compiled again (a large game's 557 files, 35 minutes, for 66 that had changed), besides
    costing each compile the reading of them all (213,000 lines: 1.5 of its 20 seconds and 280 MB). The compiled code is the same,
    byte for byte: a prototype nothing uses compiles to nothing."""
    return '#include "cpu.h"\n\n' + ''.join('void %s(CPU *c, u32 entry);\n' % n for n in sorted(names, key=lambda n: (n[2:], n[0]))) + '\n'


def setjmp_like(words, i):
    """whether the ARM code at word i is a setjmp: it saves lr and sp through r0 (stm r0 with them, or str to [r0]), then mov(s) r0, #0
    and bx lr with nothing between but more of the buffer (the VFP registers)"""
    lr_saved = sp_saved = False
    for j in range(i, min(i + 40, len(words))):
        w = words[j]
        if w >> 28 != 0xE:
            continue
        if w & 0x0E100000 == 0x08000000 and (w >> 16) & 0xF == 0:  # stm r0{!}, {...}
            lr_saved |= bool(w & 0x4000)
            sp_saved |= bool(w & 0x2000)
        elif w & 0x0C100000 == 0x04000000 and (w >> 16) & 0xF == 0:  # str rX, [r0, ...]
            rt = (w >> 12) & 0xF
            sp_saved |= rt == 13
            lr_saved |= rt == 14
        elif w in (0xE3A00000, 0xE3B00000):  # mov(s) r0, #0
            if not (lr_saved and sp_saved):
                return False
            for k in range(j + 1, min(j + 24, len(words))):
                x = words[k]
                if x == 0xE12FFF1E:  # bx lr
                    return True
                if x & 0x0E100000 == 0x08000000 and (x >> 16) & 0xF == 0 or x & 0x0F000000 == 0x0D000000 and (x >> 16) & 0xF == 0:
                    continue  # more of the buffer (vstm r0 / vstr)
                if x & 0x0E000000 == 0x0C000000 or x == 0xE1A00000:
                    continue
                return False
            return False
        elif w == 0xE12FFF1E or w & 0x0E000000 == 0x0A000000:  # bx lr or a branch before the zero: not it
            return False
    return False


class Analyzer:
    def __init__(self, image, log=print):
        self.img = image
        self.ctx = arm.Ctx(image.ro_read)
        self.cache = {}
        self.log = log
        self.funcs = {}          # key (addr | thumb) -> True
        self.rejected = set()
        self.notes = defaultdict(int)
        self.rel_tables = set()
        self.pc_rel_ptrs = set()
        self.extra = set()
        self.setjmp = set()      # the program's setjmp-like functions (find_setjmp)

    def find_setjmp(self):
        """The program's own setjmp (or its copies of it), by shape, and the return address of every direct call of one as an entry.
        The game's longjmp puts the registers back and jumps to that return address. Fast code can't be entered there from the
        dispatcher (the caller's saved registers and stack pointer are C locals of frames that are gone), so the rest of the calling
        function is made a part of its own, which the runtime calls and comes back to with the host's setjmp and longjmp
        (Emitter.emit_function's rt_jmp_tail, runtime/core.cpp). A fighting game stopped entering its fights without it (2026-12-05).
        Calls through a register or from a module aren't found here: those still go the dispatcher's way."""
        text = self.img.text
        words = struct.unpack_from('<%dI' % (len(text.data) // 4), text.data)
        # (a setjmp starts by storing registers through r0: stm r0{!}, {...} with lr or sp in it)
        starts = [k for k, w in enumerate(words) if w & 0xFFDF0000 == 0xE8800000 and w & 0x6000 and setjmp_like(words, k)]
        # the first of each run: the stores after the first one match the shape too
        self.setjmp = {text.addr + 4 * k for n, k in enumerate(starts) if not n or k - starts[n - 1] > 8}
        calls = 0
        for k, w in enumerate(words):
            if w & 0x0F000000 == 0x0B000000 and w >> 28 != 0xF:  # bl
                off = w & 0xFFFFFF
                if off & 0x800000:
                    off -= 0x1000000
                if text.addr + 4 * k + 8 + 4 * off in self.setjmp:
                    self.extra.add(text.addr + 4 * k + 4)
                    calls += 1
        if self.setjmp:
            self.log('setjmp-like functions: %s; %d direct calls of them' % (' '.join('%08x' % a for a in sorted(self.setjmp)), calls))

    def decode(self, addr, th):
        k = addr | th
        i = self.cache.get(k)
        if i is None:
            if not self.img.in_text(addr):
                return None
            if th:
                hw = self.img.read16(addr)
                hw2 = self.img.read16(addr + 2)
                if hw is None:
                    return None
                i = thumb.decode(addr, hw, hw2 if hw2 is not None else 0, self.ctx)
                self.fixup_thumb(i, hw)
            else:
                if addr & 3:
                    return None
                w = self.img.read32(addr)
                if w is None:
                    return None
                i = arm.decode(addr, w, self.ctx)
                if i.kind != OP or (w & 0x0FEF0000) == 0x008F0000:  # (what fixup_arm looks at: most instructions are neither)
                    self.fixup_arm(i)
            self.cache[k] = i
        return i

    def fixup_thumb(self, i, hw):
        # RVCT's Thumb switch through a helper: a `blx` to it with the case table right after the call. The helper jumps to the case,
        # so this is a jump through a table, and the table's bytes aren't code (switch8).
        if i.kind == CALL and not i.target & 1:
            ri = self.switch8_index(i.target)
            if ri is not None:
                self.switch8(i, ri)
        # `pop {..., rX}` then `bx rX`: Thumb's return through the popped lr (Thumb-1 code cannot pop pc and switch to
        # ARM). Returning is right for any `bx` (a caller whose return site does not match returns too, until the
        # dispatcher continues at pc); here it is the common case, and much cheaper than dispatching.
        if (hw & 0xFF87) == 0x4700 and i.kind == JMP and not i.ret:
            rm = (hw >> 3) & 15
            a = i.addr - 2
            prev = self.img.read16(a)
            while prev is not None and (prev & 0xFF80) == 0xB000:  # add sp, #n (a varargs function's pushed arguments)
                a -= 2
                prev = self.img.read16(a)
            if rm < 8 and prev is not None and (prev & 0xFF00) == 0xBC00 and (prev >> rm) & 1:
                i.ret = True
        # `ldr rX, [pc, #n]` then `add rX, pc`: a pc-relative pointer (a function, or the base of a table of
        # self-relative offsets such as an init array when the two are adjacent)
        if (hw & 0xFF78) == 0x4478 and not hw & 0x80:
            rx = hw & 7
            for back in range(1, 7):
                pa = i.addr - 2 * back
                p = self.img.read16(pa)
                if p is None:
                    break
                if (p & 0xFF00) == (0x4800 | (rx << 8)):
                    lit = self.img.ro_read(((pa + 4) & ~3) + (p & 0xFF) * 4)
                    if lit is not None:
                        v = (i.addr + 4 + lit) & 0xFFFFFFFF
                        self.pc_rel_ptrs.add(v)
                        if back == 1:
                            self.rel_tables.add(v)
                    break
                if (p & 7) == rx and (p >> 11) not in (0x1D, 0x1E, 0x1F) and (p & 0xF800) != 0x6000 and (p & 0xF800) != 0x9000:
                    break  # (rough) another 16-bit instruction writing rX: give up

    def switch8_index(self, t):
        """The index register of RVCT's Thumb switch helper (__ARM_common_switch8_thumb) if the ARM code at t is one, else None:
            ldrb ip, [lr, #-1]; cmp rI, ip; ldrbhs rI, [lr, ip]; ldrblo rI, [lr, rI]; add ip, lr, rI, lsl #1; bx ip"""
        w = [self.img.read32(t + 4 * k) for k in range(6)]
        if None in w or w[0] != 0xE55EC001:
            return None
        ri = (w[1] >> 16) & 15
        want = [0xE150000C | ri << 16, 0x27DE000C | ri << 12, 0x37DE0000 | ri << 12 | ri, 0xE08EC080 | ri, 0xE12FFF1C]
        return ri if ri < 12 and w[1:] == want else None

    def switch8(self, i, ri):
        """A `blx` to RVCT's Thumb switch helper, as the jump the helper makes. The table at the return address holds the count n, then
        n + 1 byte offsets in halfwords from lr (the table's second byte, with the Thumb bit); an index of n or more takes the last.
        The helper leaves the offset in rI, the target in ip and lr as the call set it, and its compare sets the flags."""
        img = self.img
        tab = i.link
        s = img.seg_of(tab)
        if s is None:
            return
        n = s.data[tab - s.addr]
        offs = s.data[tab + 1 - s.addr:tab + 2 + n - s.addr]
        lr = tab | 1
        targets = sorted({lr + 2 * o for o in offs})
        if len(offs) != n + 1 or not all(img.in_text(t & ~1) for t in targets):
            return
        i.kind = JMP
        i.jt = targets
        i.target = i.link = None
        cmp, _ = arm.dp_core(10, 1, 'a', 'b', None)
        base = arm.hx(lr)
        i.code = [f'{{ u32 a = r{ri}; u32 b = {n}u; {" ".join(cmp)} r{ri} = RD8({base} + (a < b ? a : b)); r12 = {base} + (r{ri} << 1); '
                  f'r14 = {base}; tpc = r12; }}']
        i.note = 'switch through %d cases' % n

    def fixup_arm(self, i):
        img = self.img
        if i.kind in (CALL, B) and not img.in_text(i.target & ~1):
            i.kind = UDF
            i.note = 'branch outside text'
            return
        if i.kind == CALL and not i.target & 1:
            # RVCT helpers taking an inline argument word after the BL: `ldr rX, [lr], #4` on entry
            f = img.read32(i.target)
            if f is not None and (f & 0x0FFF0FFF) == 0x049E0004 and (f >> 28) == 14:
                i.link = i.addr + 8
                i.size = 8
                i.note += ' (inline arg)'
        if i.kind == JMP and not i.ret:
            # `mov lr, pc` / `add lr, pc, #n` then a write to pc: an indirect call
            link = None
            # (game M3 sets lr three instructions before the jump, game L and game M6 too; another game eleven before, with
            # conditional instructions between: missed, the code after the jump was left out and the game stopped at its start)
            for back in range(1, 17):
                pa = i.addr - 4 * back
                p = img.read32(pa)
                if p is None:
                    break
                if p == 0xE1A0E00F:
                    link = pa + 8
                    break
                if (p & 0xFFFFF000) == 0xE28FE000:
                    link = pa + 8 + arm.ror(p & 0xFF, ((p >> 8) & 15) * 2)
                    break
                if (p >> 12) & 15 in (14, 15) or (p >> 25) & 7 in (4, 5):
                    break  # writes lr/pc or is a branch / ldm: stop looking
            if link is not None and link > i.addr and (back <= 2 or link == i.addr + 4):  # further back, only a return right after the jump
                i.kind = ICALL
                i.link = link
                i.size = link - i.addr
                i.note += ' (call via lr)'
        if i.kind == OP and (i.word & 0x0FEF0000) == 0x008F0000 and (i.word & 0xFF0) == 0:
            # `add rX, pc, rY` with rY loaded from a literal shortly before: a pc-relative code/data pointer
            ry = i.word & 15
            for back in (1, 2, 3, 4):
                p = img.read32(i.addr - 4 * back)
                if p is None:
                    break
                if (p & 0x0FFFF000) == (0x059F0000 | (ry << 12)):
                    lit = img.ro_read(i.addr - 4 * back + 8 + (p & 0xFFF))
                    if lit is not None:
                        self.pc_rel_ptrs.add((i.addr + 8 + lit) & 0xFFFFFFFF)
                    break
                if (p >> 12) & 15 == ry:
                    break
        if i.kind == OP and (i.word & 0x0FFF0FF0) == 0x008F0000 and (i.word >> 28) == 14:
            # `add rX, pc, rX` after `ldr rX, [pc, #n]`: a pc-relative table base (RVCT init arrays)
            rx = (i.word >> 12) & 15
            if (i.word >> 16) & 15 == 15 and i.word & 15 == rx:
                p = img.read32(i.addr - 4)
                if p is not None and (p & 0x0FFFF000) == (0x059F0000 | (rx << 12)):
                    lit = img.ro_read(i.addr - 4 + 8 + (p & 0xFFF))
                    if lit is not None:
                        self.rel_tables.add((i.addr + 8 + lit) & 0xFFFFFFFF)

    # ------------------------------------------------------------ jump tables
    def jump_table(self, i, th):
        """Targets of a recognised switch (list of keys), or None."""
        if th:
            return self.thumb_table(i)
        w = i.word
        a = i.addr
        kind = None
        if (w & 0x0FFFFFF0) == 0x079FF100:
            kind = 'ldr'
        elif (w & 0x0FFFFFF0) == 0x008FF100:
            kind = 'add'
        if kind is None:
            return None
        rm = w & 15
        if kind == 'add':
            t = self.byte_table(a, rm)
            if t is not None:
                return t
        n = None
        for back in range(1, 6):
            p = self.img.read32(a - 4 * back)
            if p is None:
                break
            if (p & 0x0FFFF000) == (0x03500000 | (rm << 16)):
                imm = arm.ror(p & 0xFF, ((p >> 8) & 15) * 2)
                if i.cond == 3:
                    n = imm
                elif i.cond == 9:
                    n = imm + 1
                break
        targets = []
        lim = n if n is not None else 1024
        for k in range(lim):
            if kind == 'ldr':
                t = self.img.read32(a + 8 + 4 * k)
                if t is None or not self.img.in_text(t & ~1):
                    if n is None:
                        break
                    return None
                targets.append(t if t & 1 else t & ~3)
            else:
                t = a + 8 + 4 * k
                targets.append(t)
                if n is None:
                    # unbounded: a run of unconditional branches, the last case may be inline code
                    e = self.img.read32(t)
                    if e is None or (e >> 24) != 0xEA:
                        break
        return targets if targets else None

    def thumb_table(self, i):
        """RVCT's Thumb switch on a table of byte (or halfword) offsets right after the jump:
            cmp rI, #n ; bhs default ; movs rX, rI ; add rX, pc ; ldrb rX, [rX, #k] ; adds rX, rX, rX ; add pc, rX
        (the halfword form indexes with `lsls rX, rI, #1` and loads with ldrh)."""
        img = self.img
        a = i.addr
        hw = img.read16(a)
        if hw is None or (hw & 0xFF87) != 0x4487:
            return None
        rx = (hw >> 3) & 15
        if rx > 7:
            return None
        h = [img.read16(a - 2 * k) for k in range(1, 5)]
        if None in h:
            return None
        if h[0] not in (0x1800 | rx << 6 | rx << 3 | rx, 0x0040 | rx << 3 | rx):  # adds rX, rX, rX / lsls rX, rX, #1
            return None
        if (h[1] & 0xF83F) == (0x7800 | rx << 3 | rx):
            size, k = 1, (h[1] >> 6) & 31
        elif (h[1] & 0xF83F) == (0x8800 | rx << 3 | rx):
            size, k = 2, ((h[1] >> 6) & 31) * 2
        else:
            return None
        if h[2] != (0x4478 | rx):  # add rX, pc
            return None
        if size == 1 and (h[3] & 0xFFC7) == rx:  # movs rX, rI
            ri = (h[3] >> 3) & 7
        elif size == 2 and (h[3] & 0xFFC7) == (0x0040 | rx):  # lsls rX, rI, #1
            ri = (h[3] >> 3) & 7
        else:
            return None
        n = None
        for back in range(5, 14):
            p = img.read16(a - 2 * back)
            if p is None:
                break
            if (p & 0xFF00) == (0x2800 | ri << 8):  # cmp rI, #n
                q = img.read16(a - 2 * back + 2)
                # the bhs/bcs to the default case (possibly a few instructions later)
                for f in range(a - 2 * back + 2, a - 8, 2):
                    q = img.read16(f)
                    if q is not None and (q & 0xFF00) == 0xD200:
                        n = p & 0xFF
                        break
                break
        if not n:
            return None
        tbase = a - 2 + k  # rX = idx + (address of `add rX, pc`) + 4
        targets = []
        for idx in range(n):
            if size == 1:
                s = img.seg_of(tbase + idx)
                if s is None:
                    return None
                v = s.data[tbase + idx - s.addr]
            else:
                v = img.read16(tbase + 2 * idx)
                if v is None:
                    return None
            t = a + 4 + 2 * v
            if not img.in_text(t):
                return None
            targets.append(t | 1)
        return targets

    @staticmethod
    def is_trap(i):
        """The permanently undefined instruction compilers emit for __builtin_trap (GCC: `udf #0`, 0xE7F000F0):
        a deliberate stop inside real code, not a sign that the bytes are data."""
        if i.thumb:
            return (i.word & 0xFF00) in (0xDE00, 0xBE00)  # udf, bkpt
        # bkpt, with any condition: armcc's assert checks end in one (game G, `cmp r0, r3; bkpthi`),
        # so a function holding it is still code
        return (i.word & 0xFFF000F0) == 0xE7F000F0 or (i.word & 0x0FF000F0) == 0x01200070

    def writes(self, a, r):
        """Does the ARM instruction at a (possibly) write register r?"""
        i = self.decode(a, 0)
        if i is None or i.kind not in (OP,):
            return i is None or (i.kind in (CALL, ICALL, SVC) and r in (0, 1, 2, 3, 12))
        pat = re.compile(r'\br%d\s*=(?!=)' % r)
        return any(pat.search(line) for line in i.code)

    def byte_table(self, a, rm):
        """GCC's compressed switch: `ldr[s]b rm, [rb, rx]` then `add pc, pc, rm, lsl #2`, the byte table at a
        literal-pool address in rb, its size from an earlier `cmp rx, #n` + `bhi`/`bcs` to the default case."""
        img = self.img
        p = img.read32(a - 4)
        if p is None or p >> 28 != 14 or (p >> 12) & 15 != rm:
            return None
        size, first = 1, 2
        if (p & 0x0FF00FF0) == 0x07D00000:
            signed = False
        elif (p & 0x0FF00FF0) == 0x019000D0:
            signed = True
        elif (p & 0x0FF00FF0) in (0x019000B0, 0x019000F0):
            # the halfword form, the entry at base + 2 * index: `add rb, rb, rx ; ldr[s]h rm, [rb, rx]` or
            # `add rx, rx, rx ; ldr[s]h rm, [rb, rx]` (GCC; a 3DS game's single-screen mod, 2026-12-08: a case of its file select
            # menu was never recompiled). The index's `cmp` and the base's literal load come before that add.
            signed = (p & 0xF0) == 0xF0
            size, first = 2, 3
            rb0, rx0 = (p >> 16) & 15, p & 15
            q = img.read32(a - 8)
            if q is None or q not in (0xE0800000 | rb0 << 16 | rb0 << 12 | rx0, 0xE0800000 | rx0 << 16 | rb0 << 12 | rb0,
                                      0xE0800000 | rx0 << 16 | rx0 << 12 | rx0):
                return None
        else:
            return None
        rb, rx = (p >> 16) & 15, p & 15
        n = base = None
        for back in range(first, 40):
            q = a - 4 * back
            w = img.read32(q)
            if w is None:
                return None
            if n is None and (w & 0x0FFFF000) == (0x03500000 | (rx << 16)) and w >> 28 == 14:
                imm = arm.ror(w & 0xFF, ((w >> 8) & 15) * 2)
                for f in range(q + 4, a - 4, 4):
                    b = self.decode(f, 0)
                    if b is not None and b.kind == B and b.cond in (2, 8):
                        n = imm + 1 if b.cond == 8 else imm
                        break
                if n is None:
                    return None
            elif n is None and self.writes(q, rx):
                return None
            if base is None and self.writes(q, rb):
                # ldr rb, [pc, #+-imm]: the literal pool can be behind the jump too (the halfword table above, `ldr r3, [pc, #-772]`)
                if (w & 0x0F7FF000) != (0x051F0000 | (rb << 12)) or w >> 28 != 14:
                    return None
                base = img.ro_read(q + 8 + ((w & 0xFFF) if w & 0x00800000 else -(w & 0xFFF)))
                if base is None:
                    return None
            if n is not None and base is not None:
                break
        if n is None or base is None or not 0 < n <= 1024:
            return None
        targets = []
        for k in range(n):
            if size == 2:
                v = img.read16(base + 2 * k)
                if v is None:
                    return None
                if signed and v >= 0x8000:
                    v -= 0x10000
            else:
                s = img.seg_of(base + k)
                if s is None:
                    return None
                v = s.data[base + k - s.addr]
                if signed and v >= 0x80:
                    v -= 0x100
            t = a + 8 + 4 * v
            if not img.in_text(t):
                return None
            targets.append(t)
        return targets

    # ------------------------------------------------------------ exploration
    def explore(self, entry, limit=None):
        """Instructions reachable from entry without crossing calls. Returns (insts dict, ok)."""
        th = entry & 1
        start = entry & ~1
        insts = {}
        work = [start]
        ok = True
        cache, funcs = self.cache, self.funcs
        while work:
            a = work.pop()
            if a in insts:
                continue
            i = cache.get(a | th)
            if i is None:
                i = self.decode(a, th)
                if i is None:
                    ok = False
                    continue
            insts[a] = i
            if limit and len(insts) > limit:
                return insts, ok
            kind = i.kind
            if kind == B:
                tk = i.target
                if (tk | th) not in funcs or tk == start:
                    work.append(tk)
            elif kind == JMP:
                if i.jt is None:
                    i.jt = self.jump_table(i, th)
                if i.jt:
                    for t in i.jt:
                        if (t & 1) == th and t not in insts:
                            work.append(t & ~1)
            elif kind == UDF and not self.is_trap(i):
                ok = False
            if i.cond != 14 or kind == OP or kind == CALL or kind == ICALL or kind == SVC:  # (Ins.falls_through)
                nxt = a + i.size
                if nxt != start and (nxt | th) in funcs:
                    continue  # tail call into the next function
                work.append(nxt)
        return insts, ok

    def gap_candidates(self, cov, lits):
        """Code addresses suggested by the parts of .text no function covers: pointers into .text stored there
        (tables), and whatever stands right after a function's last instruction. cov: the address of every instruction of
        the ARM functions; lits: the literals they load.
        discover gathers both as it explores each function. A function found later cuts an earlier one short, but what is
        cut off is the later function's own (the walk goes on from where it stopped, and stops nowhere else), so all of them
        together cover the same instructions as when each was explored; exploring every function again here to find that out
        was a sixth of discover's time."""
        img = self.img
        out = set()
        for text in img.texts:
            self.gap_scan(text, cov, lits, out)
        return out

    def gap_scan(self, text, cov, lits, out):
        img = self.img
        prev_end = False
        for off in range(0, text.size, 4):
            a = text.addr + off
            if a in cov:
                i = self.cache.get(a)
                prev_end = i is not None and not i.falls_through and i.kind != 'b'
                continue
            w = img.read32(a)
            if a in lits:
                prev_end = True
                continue
            if w is not None and img.in_text(w) and not w & 3:
                out.add(w)
            # The word after the end of a function: another function may start there that nothing known points at, with a
            # push {..., lr} or without one (a script engine's short natives, the slots a float library's exception routine
            # returns to). discover() keeps it only if it decodes and runs to an end.
            if prev_end and w is not None:
                out.add(a)
            prev_end = False

    def saves_lr(self, key):
        """Whether the code at key starts by saving lr, after at most a few register moves: push {..., lr} (ARM stmdb
        sp!, {..., lr} or str lr, [sp, #-4]!, Thumb push {..., lr}). Compilers save lr only at a function's entry."""
        th = key & 1
        a = key & ~1
        for _ in range(4):
            i = self.decode(a, th)
            if i is None or i.cond != 14:
                return False
            if th:
                return (i.word & 0xFF00) == 0xB500
            w = i.word
            if (w & 0xFFFF4000) == 0xE92D4000 or w == 0xE52DE004:
                return True
            # mov rd, rm (no shift, no flags) with rd not sp, lr or pc
            if (w & 0xFFF00FF0) != 0xE1A00000 or ((w >> 12) & 15) >= 13:
                return False
            a += 4
        return False

    def plausible_entry(self, key):
        th = key & 1
        a = key & ~1
        if not self.img.in_text(a) or (not th and a & 3):
            return False
        i = self.decode(a, th)
        if i is None or i.kind == UDF or i.cond != 14:
            return False
        insts, ok = self.explore(key, limit=20000)
        return ok

    def discover(self):
        img = self.img
        self.find_setjmp()
        queue = [img.entry]
        self.funcs[img.entry] = True
        for e in img.extra_entries:  # CRO OnLoad / OnExit / OnUnresolved
            if self.decode(e & ~1, e & 1) is not None:
                self.funcs[e] = True
                queue.append(e)
        candidates = set()
        # pointers in data/rodata into text
        for s in img.segments:
            if s in img.texts:
                continue
            d = s.data
            for v in set(struct.unpack_from('<%dI' % (len(d) // 4), d)):
                if img.in_text(v & ~1):
                    candidates.add(v)
        done = set()
        gap_done = False
        gaps = set()
        cov, lits = set(), set()  # for gap_candidates, until it has run
        lit_candidates = set()
        rounds = 0
        while True:
            rounds += 1
            while queue:
                f = queue.pop()
                if f in done:
                    continue
                done.add(f)
                insts, _ = self.explore(f)
                covers = not gap_done and not f & 1
                if covers:
                    cov.update(insts)
                for i in insts.values():
                    if i.kind == B:
                        # a branch to code that saves lr is a tail call to a function of its own (not code of this
                        # one): otherwise each function branching there would get a copy of it
                        t = i.target | (f & 1)
                        if t not in self.funcs and i.target != f & ~1 and self.saves_lr(t):
                            self.funcs[t] = True
                            queue.append(t)
                    if i.kind == CALL:
                        t = i.target
                        if t not in self.funcs:
                            if self.decode(t & ~1, t & 1) is None:
                                continue
                            self.funcs[t] = True
                            queue.append(t)
                    if i.reads_pc_lit is not None:
                        v = img.read32(i.reads_pc_lit)
                        if v is not None and img.in_text(v & ~1):
                            lit_candidates.add(v)
                        if covers:
                            lits.add(i.reads_pc_lit & ~3)
                    adr = i.word & 0x0FFF0000 if i.kind == OP and not i.thumb else 0
                    if adr in (0x028F0000, 0x024F0000):  # ADR: add rX, pc, #imm, or sub for a target behind it (a callback defined above its use)
                        imm = arm.ror(i.word & 0xFF, ((i.word >> 8) & 15) * 2)
                        v = (i.addr + 8 + (imm if adr == 0x028F0000 else -imm)) & 0xFFFFFFFF
                        if img.in_text(v & ~1):
                            lit_candidates.add(v)
            for v in self.pc_rel_ptrs:
                if img.in_text(v & ~1):
                    lit_candidates.add(v)
            for t in sorted(self.rel_tables):
                k = 0
                while True:
                    w = img.read32(t + 4 * k)
                    if w is None:
                        break
                    f = (t + 4 * k + w) & 0xFFFFFFFF
                    if not img.in_text(f & ~1) or (f & 3 and not f & 1):
                        break
                    lit_candidates.add(f)
                    k += 1
            added = 0
            for v in sorted(self.extra):
                if v not in self.funcs:
                    self.funcs[v] = True
                    queue.append(v)
                    added += 1
            for v in sorted(candidates | lit_candidates):
                if v in self.funcs or v in self.rejected:
                    continue
                if self.plausible_entry(v):
                    self.funcs[v] = True
                    queue.append(v)
                    added += 1
                else:
                    self.rejected.add(v)
            self.log('discovery round %d: %d functions (+%d from pointers)' % (rounds, len(self.funcs), added))
            if not queue and not gap_done:
                gap_done = True
                g = self.gap_candidates(cov, lits)
                del cov, lits
                for v in sorted(g):
                    if v in self.funcs or v in self.rejected:
                        continue
                    if self.plausible_entry(v):
                        self.funcs[v] = True
                        queue.append(v)
                        gaps.add(v)
                    else:
                        self.rejected.add(v)
                self.log('gap filling: +%d functions' % len(queue))
            if not queue:
                break
        # the functions code can reach through a pointer: their addresses appear as values (data, literal pools, adr,
        # relative tables), or something outside the program enters them (the entry point, the CRO header entries)
        # (and those listed as extra, found by the runtime, and the gap-filled ones, which no known code calls)
        self.pointed = set(candidates) | set(lit_candidates) | {img.entry} | set(img.extra_entries) | set(self.extra) | gaps
        # functions found later may cut earlier explorations: re-explore everything with final boundaries
        return sorted(self.funcs)


def mask_regs(m):
    return {r for r in range(16) if m >> r & 1}


def mask_vregs(m):
    return {v for v in range(32) if m >> (16 + v) & 1}


class Emitter:
    def __init__(self, an, outdir, per_file=400):
        self.an = an
        self.outdir = outdir
        self.per_file = per_file
        self.entries = []  # (key, fname, entry index)
        self.stats = defaultdict(int)
        self.undefined = []
        self.names = None  # every function's name (named: made when first asked for, the functions being all known by then)
        self.flag_opt = True
        self.flag_returning = set()
        self.flag_reading_entries = set()
        self.custom_in = {}   # functions outside the calling convention: registers they take from their caller (mask_regs, mask_vregs)
        self.custom_out = {}  # ... and registers they hand back
        self.override = {}
        # Wii U mode: trusts the ARM calling convention around calls and drops resume points, which shrinks and speeds up code.
        self.abi = False
        # Address ranges of hand-written code that keeps values in any register across its own calls (Mobiclip's video decoder). In Wii U
        # mode its functions alone are generated the safe way, with every register through memory at calls and a resume point at every
        # return site, so one decoder doesn't cost the whole game the fast code.
        self.safe_ranges = []
        self.cur_abi = False
        # RECOMP_PROBE=addr,addr,... (hex, when the game is generated): a debugging aid. The code at each of those instructions first
        # tells the runtime (rt_probe, core.cpp), which logs the registers there the first times and then how often: which way a
        # game's or a mod's code goes, without a debugger (a mod's menu on the wrong screen, 2026-12-08). Not for a game's release.
        self.probes = {int(x, 16) & ~1 for x in os.environ.get('RECOMP_PROBE', '').replace(' ', ',').split(',') if x.strip()}

    def is_safe(self, addr):
        return any(lo <= (addr & ~1) < hi for lo, hi in self.safe_ranges)

    # Safe-mode code reads every register back from c->r after a call, and fast code leaves c->r stale for the ones the calling convention
    # has it preserve (r4-r11 and sp: it keeps them in C locals). So where safe-mode code hands over to fast code, by a call or a tail jump,
    # those slots are kept across it. A target inside the safe ranges is left alone: its pieces may hand values back in any register.
    KEPT = (4, 5, 6, 7, 8, 9, 10, 11, 13)
    KEEP = 'u32 ' + ', '.join('k%d = c->r[%d]' % (r, r) for r in KEPT) + ';'
    BACK = ' '.join('c->r[%d] = k%d;' % (r, r) for r in KEPT)

    def back(self, target):
        """BACK for a call or jump from safe-mode code into fast code at target: the registers the target hands back on purpose
        (custom_out) are its results, not stale slots. A code patch's hook redoes the instruction it replaced: one code mod's
        at 0x0018b320 ends with add r4, r0, #0x100, and its caller, in game Z3's safe range, got its old r4 back (2026-12-07)"""
        mo = mask_regs(self.custom_out.get(target, 0) | self.custom_out.get(target & ~1, 0))
        return ' '.join('c->r[%d] = k%d;' % (r, r) for r in self.KEPT if r not in mo)

    def leaves_safe(self):
        """whether the function being emitted is safe-mode code in a build that also has fast code"""
        return bool(self.abi and self.safe_ranges and not self.cur_abi)

    def in_safe_c(self, expr):
        """C for: this guest address is inside a safe range"""
        return '(' + ' || '.join('((%s) & ~1u) - 0x%xu < 0x%xu' % (expr, lo, hi - lo) for lo, hi in self.safe_ranges) + ')'

    def emit_function(self, key):
        an = self.an
        th = key & 1
        start = key & ~1
        abi = self.cur_abi = self.abi and not self.is_safe(start)
        insts, _ = an.explore(key)
        addrs = sorted(insts)
        out_mask = self.custom_out.get(key, 0) if abi else 0
        self.override = {}
        fused = self.fuse_compares(insts, th, start) if self.flag_opt else {}
        try:
            return self._emit_function(key, insts, addrs, th, start, out_mask, fused)
        finally:
            for a, (cond, _) in fused.items():  # the instructions are shared with other functions: put them back
                insts[a].cond = cond

    # A signed condition (GE LT GT LE) right after the subtract or compare that set the flags, reached only from it, reads the
    # compare itself: "N != V" after a - b is "a < b" signed, which C can't see through the flag arithmetic, and N and V then
    # often die and are stripped. The Wii U spent about five instructions per such branch on it.
    SUB_FLAGS = (('u32 res = a - b;', 'vf = ((a ^ b) & (a ^ res)) >> 31;', 'slt = (s32)a < (s32)b;'),
                 ('u32 res = b - a;', 'vf = ((b ^ a) & (b ^ res)) >> 31;', 'slt = (s32)b < (s32)a;'))

    def fuse_compares(self, insts, th, start):
        if th:
            return {}
        targets = {start}
        for i in insts.values():
            if i.kind == B and i.target is not None:
                targets.add(i.target)
            if i.kind == JMP and i.jt:
                targets |= {t & ~1 for t in i.jt}
        fused = {}
        for a, i in insts.items():
            if i.cond not in (10, 11, 12, 13) or a in targets or (a | th) in self.an.funcs:
                continue
            p = insts.get(a - 4)  # the instruction right before (ARM only: 4 bytes each)
            if p is None or p.size != 4 or p.cond != 14 or p.kind != OP or not p.falls_through:
                continue
            txt = ' '.join(p.code)
            pat = next((f for f in self.SUB_FLAGS if f[0] in txt and f[1] in txt and txt.count('u32 res =') == 1), None)
            if not pat:
                continue
            fused[a] = (i.cond, (p.addr, pat))
            i.cond += 6  # 10..13 -> 16..19
        return fused

    def _emit_function(self, key, insts, addrs, th, start, out_mask, fused):
        abi = self.cur_abi
        an = self.an
        if self.flag_opt:
            lo = flags.liveness(insts, th, start, an.funcs, key in self.flag_returning, self.flag_reading_entries)
            for a, i in insts.items():
                c = flags.strip_dead(i, lo[a])
                if c is not None:
                    self.override[a] = c
                    self.stats['flag_strips'] += 1
        for _, (pa, pat) in fused.values():
            code = self.override.get(pa, insts[pa].code)
            self.override[pa] = [line.replace(pat[0], pat[0] + ' ' + pat[2], 1) for line in code]
            self.stats['fused_compares'] += 1
        labels = set([start])
        resume = []
        for a in addrs:
            i = insts[a]
            if i.kind == B and ((i.target | th) not in an.funcs or i.target == start):
                labels.add(i.target)
            if i.kind == JMP and i.jt:
                for t in i.jt:
                    if (t & 1) == th:
                        labels.add(t & ~1)
            if i.kind in (CALL, ICALL, SVC) and i.falls_through:
                nxt = a + i.size
                if nxt in insts:
                    if i.kind != SVC:
                        resume.append(nxt)
            if i.falls_through:
                labels.add(a + i.size) if False else None
        resume = [] if abi else sorted(set(resume))
        labels |= set(resume)
        regs = set()
        vregs = set()
        uses_flags = False
        uses_q = uses_ge = uses_fpsr = False
        for i in insts.values():
            regs |= i.regs()
            vregs |= i.vregs()
            txt = ' '.join(i.code)
            if not uses_flags and (i.cond != 14 or 'nf' in txt or 'zf' in txt or 'cf' in txt or 'vf' in txt):
                uses_flags = True
            if not uses_q and 'qf' in txt:
                uses_q = True
            if not uses_ge and 'ge' in txt.replace('ge(', ''):
                uses_ge = True
            if not uses_fpsr and 'fpsr' in txt:
                uses_fpsr = True
        regs.discard(15)
        # A piece that leaves by a branch into another one hands its registers on through c->r (SO before the tail call), so
        # what its first instruction pushes isn't only its own: a code patch's hook (the game branches into it mid-function: push
        # everything, call, pop everything, the instruction it replaced, branch back) loaded them as 0 and gave the rest of the
        # game's function zeros in r4-r11. one code mod's characters stood still and the pad did nothing (2026-12-07).
        leaves = abi and any((i.kind == B and ((i.target | th) in self.an.funcs) and i.target != start) or
                             (i.falls_through and i.addr + i.size not in insts) for i in insts.values())  # (falls into the next one)
        if abi and any(i.kind in (CALL, ICALL) for i in insts.values()):
            # Callees leave c->r stale for what the ABI lets them change, so anything that calls keeps its own sp. A piece
            # of a split function (no prologue of its own) must also carry every callee-saved register on to the next piece.
            regs.add(13)
            if leaves or not self.prologue_saved(start, th):
                regs |= set(range(4, 12))
        regs |= mask_regs(out_mask)  # kept in locals, so whatever it calls can't disturb them on the way back
        vregs |= mask_vregs(out_mask)
        regs = sorted(regs)
        vregs = sorted(vregs)
        self.cur_regs, self.cur_vregs = regs, vregs
        fn = fname(key)
        out = []
        so = ['c->r[%d] = r%d;' % (r, r) for r in regs]
        si = ['r%d = c->r[%d];' % (r, r) for r in regs]
        if uses_flags:
            so.append('c->nf = nf; c->zf = zf; c->cf = cf; c->vf = vf;')
            si.append('nf = c->nf; zf = c->zf; cf = c->cf; vf = c->vf;')
        if uses_q:
            so.append('c->qf = qf;')
            si.append('qf = c->qf;')
        if uses_ge:
            so.append('c->ge = ge;')
            si.append('ge = c->ge;')
        if uses_fpsr:
            so.append('c->fpscr = fpsr;')
            si.append('fpsr = c->fpscr;')
        for v in vregs:
            so.append('c->s[%d] = S%d;' % (v, v))
            si.append('S%d = c->s[%d];' % (v, v))
        out.append('void %s(CPU *c, u32 entry) {' % fn)
        decl = []
        unloaded = self.prologue_saved(start, th) - mask_regs(self.custom_in.get(key, 0) | out_mask) if abi and not leaves else set()
        if regs:
            decl.append('u32 ' + ', '.join(('r%d = 0' % r) if r in unloaded else 'r%d = c->r[%d]' % (r, r) for r in regs) + ';')
        if uses_flags and abi and key not in self.flag_returning and key not in self.flag_reading_entries:
            decl.append('u32 nf = 0, zf = 0, cf = 0, vf = 0;')
        elif uses_flags:
            decl.append('u32 nf = c->nf, zf = c->zf, cf = c->cf, vf = c->vf;')
        if uses_q:
            decl.append('u32 qf = c->qf;')
        if uses_ge:
            decl.append('u32 ge = c->ge;')
        if uses_fpsr:
            decl.append('u32 fpsr = c->fpscr;')
        if vregs:
            decl.append('float ' + ', '.join('S%d = c->s[%d]' % (v, v) for v in vregs) + ';')
        if fused:
            decl.append('u32 slt = 0;')
        # lr on entry, which an indirect jump back to is this function's return. A function's part after a call is a function of its own
        # (a return point), and lr there is that call's: the part before hands its own lr0 on (c->pad, entry 0x80000000) when it goes on
        # into it. game K game K's `pop {r3}; bx r3` returns went through the dispatcher without it, and the callers above them
        # were lost to it one by one: no code at 0x0028a5e0, then at 0x00258480 (2026-11-22).
        decl.append('const u32 lr0 = entry == 0x80000000u ? c->pad : c->r[14]; (void)lr0;')
        decl.append('u32 tpc = 0; u8 *const M = MEMBASE; (void)M; (void)tpc;')
        out += ['  ' + d for d in decl]
        out.append('#define SO() do { %s } while (0)' % ' '.join(so))
        out.append('#define SI() do { %s } while (0)' % ' '.join(si))
        if abi:
            def sync(fmt, wanted_r, wanted_s, extra):
                return ' '.join([fmt[0] % (r, r) for r in regs if r in wanted_r] + [fmt[1] % (v, v) for v in vregs if v in wanted_s] + extra)
            store, load = ('c->r[%d] = r%d;', 'c->s[%d] = S%d;'), ('r%d = c->r[%d];', 'S%d = c->s[%d];')
            store_extra = (['c->qf = qf;'] if uses_q else []) + (['c->ge = ge;'] if uses_ge else []) + (['c->fpscr = fpsr;'] if uses_fpsr else [])
            load_extra = (['qf = c->qf;'] if uses_q else []) + (['ge = c->ge;'] if uses_ge else []) + (['fpsr = c->fpscr;'] if uses_fpsr else [])
            flag_store = ['c->nf = nf; c->zf = zf; c->cf = cf; c->vf = vf;'] if uses_flags else []
            flag_load = ['nf = c->nf; zf = c->zf; cf = c->cf; vf = c->vf;'] if uses_flags else []
            out.append('#define SOC() do { %s } while (0)' % sync(store, {0, 1, 2, 3, 12, 13, 14}, set(range(16)), store_extra))
            out.append('#define SIC() do { %s } while (0)' % sync(load, {0, 1, 2, 3, 12}, {0, 1, 2, 3}, load_extra))
            out.append('#define SICF() do { SIC(); %s } while (0)' % ' '.join(flag_load))
            # s16-s31 go back too: a split callee's tail calls left its working values in c->s, and a split caller reads its own from there
            out.append('#define SOR() do { %s } while (0)' % sync(store, {0, 1, 2, 3} | mask_regs(out_mask),
                                                                  {0, 1, 2, 3} | set(range(16, 32)) | mask_vregs(out_mask),
                                                                  store_extra + (flag_store if key in self.flag_returning else [])))
        else:
            out.append('#define SOC() SO()\n#define SIC() SI()\n#define SICF() SI()\n#define SOR() SO()')
        if resume:
            out.append('  switch (entry) {')
            for k, a in enumerate(resume, 1):
                out.append('  case %d: goto L_%x;' % (k, a))
                self.entries.append(((a | th), fn, k))
            out.append('  default: break;\n  }')
        self.entries.append((key, fn, 0))
        if addrs and addrs[0] != start:
            out.append('  goto L_%x;' % start)
        prev_falls = None
        for idx, a in enumerate(addrs):
            i = insts[a]
            if prev_falls is not None and prev_falls != a:
                out.append('  goto L_%x;' % prev_falls)
            if a in labels:
                out.append('L_%x:' % a)
            if a in self.probes:  # (RECOMP_PROBE: the registers in the CPU first, as at a call)
                out.append('  { void rt_probe(CPU *, u32); SO(); rt_probe(c, 0x%xu); }' % (a | th))
            out.append(self.emit_ins(i, key, insts))
            prev_falls = None
            if i.falls_through:
                nxt = a + i.size
                if nxt in insts:
                    prev_falls = nxt
                else:
                    # a tail call into the following function
                    if self.leaves_safe() and not self.is_safe(nxt):
                        out.append('  { SO(); %s %s(c, 0); %s return; }' % (self.KEEP, fname(nxt | th), self.back(nxt | th)))
                    elif abi and i.kind == CALL and i.target in an.setjmp:
                        # the game's setjmp has just returned: the rest of this function through the runtime, which comes back to it
                        # when the game's longjmp asks for this return address (Analyzer.find_setjmp)
                        out.append('  c->pad = lr0; SO(); { void rt_jmp_tail(CPU *, void (*)(CPU *, u32)); rt_jmp_tail(c, %s); } return;'
                                   % fname(nxt | th))
                        self.stats['setjmp_calls'] += 1
                    else:
                        out.append('  c->pad = lr0; SO(); __attribute__((musttail)) return %s(c, 0x80000000u);' % fname(nxt | th))
                    self.stats['fallthrough_tail'] += 1
        if prev_falls is not None:
            out.append('  goto L_%x;' % prev_falls)
        out.append('#undef SO\n#undef SI\n#undef SOC\n#undef SIC\n#undef SICF\n#undef SOR\n}')
        self.stats['functions'] += 1
        self.stats['instructions'] += len(insts)
        return '\n'.join(out)

    def emit_ins(self, i, key, insts):
        th = key & 1
        an = self.an
        body = []
        body += self.override.get(i.addr, i.code)
        if i.kind == OP:
            pass
        elif i.kind == B:
            t = i.target
            if (t | th) in an.funcs and t != (key & ~1) and self.leaves_safe() and not self.is_safe(t):
                body.append('{ SO(); %s %s(c, 0); %s return; }' % (self.KEEP, fname(t | th), self.back(t | th)))
            elif (t | th) in an.funcs and t != (key & ~1):
                body.append('c->pad = lr0; SO(); __attribute__((musttail)) return %s(c, 0x80000000u);' % fname(t | th))
            elif t <= i.addr:
                # a loop: give way if an interrupt readied a higher-priority thread (a busy wait for that
                # thread would otherwise never end; the 3DS kernel preempts). The registers stay in this host thread's
                # locals while it waits and nothing else reads or changes them, so only pc is stored (for thread dumps):
                # spilling them all made every loop's cold path big, and the code is far larger than the cache
                body.append('if (__builtin_expect(rt_preempt_flag, 0)) { c->pc = 0x%xu; rt_preempt(c); } '
                            'goto L_%x;' % (t | th, t))
                self.stats['loop_checks'] += 1
            else:
                body.append('goto L_%x;' % t)
        elif i.kind == CALL and i.target not in an.funcs:
            # a call to something discovery rejected (outside the code, or code reached only from data that
            # was decoded as instructions): go through the dispatcher, which reports it if it is ever reached
            body.append('SO(); c->pc = 0x%xu; rt_dispatch(c, 0); SI(); if (__builtin_expect(c->pc != 0x%xu, 0)) return;' % (
                i.target, i.link | th))
        elif i.kind == CALL and self.cur_abi and self.is_safe(i.target):
            # Into safe-mode code from fast code: it gets every register, and may come back through the dispatcher any number of times
            # (its pieces return to each other in ways the calling convention doesn't describe) before it returns here.
            # It may also leave this function for it: a mod's hook, called with `bl` from the game's code, that ends by popping this
            # function's frame or by branching to its epilogue returns to this function's caller, not here. The loop then ran the caller's
            # return address as if it were more of the hook. game Z1's single-screen mod has seven such hooks (0x4191e4, 0x373ab0, 0x2d84c8,
            # 0x42bf48, 0x2e27c0, 0x42c714, 0x3a75f0). The hook's code restored the saved registers into the CPU itself (2026-12-08).
            body.append('SO(); %s(c, 0); while (__builtin_expect(c->pc != 0x%xu, 0)) { if (c->pc == lr0) return; rt_dispatch(c, 0); } SI();' % (
                fname(i.target), i.link | th))
            self.stats['calls_into_safe'] += 1
        elif i.kind == CALL and self.leaves_safe() and not self.is_safe(i.target):
            body.append('{ SO(); %s %s(c, 0); %s if (__builtin_expect(c->pc != 0x%xu, 0)) return; SI(); }' % (
                self.KEEP, fname(i.target), self.back(i.target), i.link | th))
            self.stats['calls_out_of_safe'] += 1
        elif i.kind == ICALL and self.leaves_safe():
            body.append('{ SO(); c->pc = tpc; if (%s) rt_dispatch(c, 0); else { %s rt_dispatch(c, 0); %s } '
                        'if (__builtin_expect(c->pc != 0x%xu, 0)) return; SI(); }' % (self.in_safe_c('tpc'), self.KEEP, self.BACK, i.link | th))
        elif i.kind == CALL:
            # A callee that reads flags on entry is split-off code, so it gets a full sync; so does one that returns flags.
            before = 'SO' if i.target in self.flag_reading_entries or i.target in self.flag_returning else 'SOC'
            after = 'SICF' if i.target in self.flag_returning else 'SIC'
            give, take = self.custom_sync(i.target)
            body.append('%s();%s %s(c, 0); %s();%s if (__builtin_expect(c->pc != 0x%xu, 0)) return;' % (
                before, give, fname(i.target), after, take, i.link | th))
        elif i.kind == ICALL and self.cur_abi and self.safe_ranges:
            # A call through a register that lands in safe-mode code, from fast code: as the direct call above, with every register and
            # the dispatcher until it's back. game K game K calls its sound decoder (hand-written, calls made with `add lr, pc`
            # and a branch) through a table: its pieces returned through this function's frame and its callers', which took each for
            # a return of their own and left, and the game stopped at 0x0028a5e0, then at 0x00258480 (2026-11-22).
            body.append('if (__builtin_expect(%s, 0)) { SO(); c->pc = tpc; rt_dispatch(c, 0); while (__builtin_expect(c->pc != 0x%xu, 0)) '
                        'rt_dispatch(c, 0); SI(); } else { SOC(); c->pc = tpc; rt_dispatch(c, 0); SIC(); '
                        'if (__builtin_expect(c->pc != 0x%xu, 0)) return; }' % (self.in_safe_c('tpc'), i.link | th, i.link | th))
            self.stats['calls_into_safe'] += 1
        elif i.kind == ICALL:
            body.append('SOC(); c->pc = tpc; rt_dispatch(c, 0); SIC(); if (__builtin_expect(c->pc != 0x%xu, 0)) return;' % (
                i.link | th))
        elif i.kind == JMP:
            if i.jt:
                cases = ' '.join('case 0x%xu: goto L_%x;' % (t, t & ~1) for t in sorted(set(i.jt)) if (t & 1) == th)
                body.append('switch (tpc) { %s default: break; }' % cases)
                self.stats['jump_tables'] += 1
            if i.ret:
                body.append('c->pc = tpc; SOR(); return;')
            else:
                # a jump to where this function was called from is its return, whichever register kept the address: game M3's
                # hand-written decoder returns with `mov pc, r6`, which went through the dispatcher and lost its caller
                if self.leaves_safe():
                    body.append('if (tpc == lr0) { c->pc = tpc; SOR(); return; } c->pc = tpc; SO(); '
                                'if (%s) __attribute__((musttail)) return rt_dispatch(c, 0); { %s rt_dispatch(c, 0); %s return; }' % (
                                    self.in_safe_c('tpc'), self.KEEP, self.BACK))
                else:
                    body.append('if (tpc == lr0) { c->pc = tpc; SOR(); return; } c->pc = tpc; SO(); __attribute__((musttail)) return rt_dispatch(c, 0);')
                self.stats['indirect_jumps'] += 1
        elif i.kind == SVC:
            body.append('SO(); c->pc = 0x%xu; rt_svc(c, 0x%x); SI();' % (i.addr + i.size, i.imm))
        elif i.kind == UDF:
            body.append('SO(); rt_undefined(c, 0x%xu, 0x%xu); SI();' % (i.addr | th, i.word))
            self.undefined.append((i.addr, i.word, i.note))
        s = ' '.join(body)
        cc = i.cond_c
        note = i.note.replace('*/', '')
        if cc:
            return '  if (%s) { %s } /* %x: %s */' % (cc, s, i.addr, note)
        return '  %s /* %x: %s */' % (s, i.addr, note)

    def custom_sync(self, target):
        """What a call to a function outside the calling convention also passes, and takes back. What it hands back is passed too: on a path
        that doesn't write it, the callee hands back what it was given (game M3's directory reads took a stale r7 as their count)"""
        mi, mo = self.custom_in.get(target, 0), self.custom_out.get(target, 0)
        if not mi and not mo:
            return '', ''
        give = ''.join(' c->r[%d] = r%d;' % (r, r) for r in self.cur_regs if r in mask_regs(mi | mo)) + ''.join(' c->s[%d] = S%d;' % (v, v) for v in self.cur_vregs if v in mask_vregs(mi | mo))
        take = ''.join(' r%d = c->r[%d];' % (r, r) for r in self.cur_regs if r in mask_regs(mo)) + ''.join(' S%d = c->s[%d];' % (v, v) for v in self.cur_vregs if v in mask_vregs(mo))
        return give, take

    def prologue_saved(self, start, th):
        """Callee-saved registers the first instruction pushes. Their caller keeps its own copy in a local, so they aren't loaded."""
        first = self.an.decode(start, th)
        if first is None:
            return set()
        w = first.word
        if th:
            return {r for r in range(4, 8) if w & (1 << r)} if (w & 0xFE00) == 0xB400 else set()
        return {r for r in range(4, 12) if w & (1 << r)} if (w & 0xFFFF0000) == 0xE92D0000 else set()

    # ------------------------------------------------------------ whole-program analysis
    # The steps below decide things about every function from every other one (which functions hand flags back, which read them on
    # entry, which keep to no calling convention). What they need from one function is read from it once (function_facts), by any
    # process, and the steps then work on those facts alone: nothing here explores a function a second time. Before 2026-12-05 each
    # step explored every function again and the flag step ran its liveness over all of them five times or more, which was most of
    # the hour the largest game took.

    def head_reads_flags(self, a, th):
        """whether the code at a reads a flag before it sets them, within four instructions"""
        seq = []
        for _ in range(4):
            n = self.an.decode(a, th)
            seq.append(n)
            if n is None:
                break
            a += n.size
        return flags.reads_flags_first(seq)

    def function_facts(self, key):
        """One function's part of the whole-program steps, from its code and the set of functions alone:
        (the functions it calls and then reads flags from, where it leaves into another function, whether its entry reads flags,
        flag_demand with nothing known yet, convention_facts with --abi)"""
        an = self.an
        th = key & 1
        start = key & ~1
        insts, _ = an.explore(key)
        returning = set()
        tails = set()
        for i in insts.values():
            if i.kind == CALL and self.head_reads_flags(i.link, th):
                returning.add(i.target)
            if i.kind == B and (i.target | th) in an.funcs and i.target != start:
                tails.add(i.target | th)
            if i.falls_through and (i.addr + i.size) not in insts:
                tails.add((i.addr + i.size) | th)
        return (sorted(returning), sorted(tails), self.head_reads_flags(start, th), self.flag_demand(key, insts, False, ()),
                self.convention_facts(key, insts) if self.abi else None)

    def flag_demand(self, key, insts, returns_flags, reading_tails):
        """What one function's flag liveness asks of the others: (the functions it calls with a flag live after the call, whether a
        flag is live at its entry). returns_flags: its callers read flags after it; reading_tails: the functions it leaves into that
        read flags on entry, and the functions it calls that do (the flags pass into the call). Both only ever add to the answer,
        which is what lets solve_flags ask again only where one changed."""
        an = self.an
        start = key & ~1
        lo = flags.liveness(insts, key & 1, start, an.funcs, returns_flags, reading_tails)
        calls = sorted({i.target for a, i in insts.items() if i.kind == CALL and lo[a] and i.target in an.funcs})
        first = insts.get(start)
        entry = False
        if first is not None:
            r, w = flags.rw(first)
            if first.kind == CALL and first.target in reading_tails:
                entry = True
            elif first.kind in (CALL, ICALL):
                entry = bool(flags.COND_READS[first.cond])
            else:
                entry = bool((lo[start] & ~(w if first.cond == 14 else 0)) | r)
        return calls, entry

    def solve_flags(self, keys, facts, ask):
        """The functions that return flags and the entries that read them. Flags are computed and passed only for the functions
        marked here, so the marks must be exact: a read of a flag can be any distance after the call or the entry, past the short
        window function_facts looks at. RVCT's early-outs do this: cmp; bcs body; return, with the body testing the same flags
        several instructions past its push.
        Every rule only adds marks, and a mark only makes a function's liveness ask for more, so the marks are the smallest set
        closed under the rules whatever the order they are applied in: a function is asked again (ask: flag_demand for a list of
        (key, returns_flags, reading_tails)) only when one of the two things its answer depends on changed.
        A function that reads flags on entry also takes them from the calls into it that have flags live after them (a mod's hook
        standing in for one instruction of the game, flags.liveness): those callers are asked again when it is marked."""
        funcs = self.an.funcs
        fr, fre, tails = set(), set(), {}
        users = defaultdict(list)  # a function -> the functions that leave into it
        callees, callers = defaultdict(set), defaultdict(set)  # the calls made with flags live after them, both ways
        for k, f in zip(keys, facts):
            fr.update(f[0])
            if f[1]:
                tails[k] = f[1]
                for t in f[1]:
                    users[t].append(k)
            if f[2]:
                fre.add(k)

        def close(new):
            """what a flag-returning function leaves into returns flags on its behalf"""
            work = list(new)
            while work:
                for t in tails.get(work.pop(), ()):
                    if t not in fr:
                        fr.add(t)
                        new.add(t)
                        work.append(t)

        def asked(k):
            return k in fr, tuple(sorted({t for t in tails.get(k, ()) if t in fre} | {t for t in callees.get(k, ()) if t in fre}))

        new_fr, new_fre = set(fr), set(fre)
        close(new_fr)
        last = {}  # what each function was last asked with; (False, ()) if it isn't here
        todo, answers = keys, [f[3] for f in facts]
        while True:
            for k, (calls, entry) in zip(todo, answers):
                callees[k].update(calls)
                for t in calls:
                    callers[t].add(k)
                    if t not in fr:
                        fr.add(t)
                        new_fr.add(t)
                if entry and k not in fre:
                    fre.add(k)
                    new_fre.add(k)
            close(new_fr)
            again = {k for k in new_fr if k in funcs} | {k for t in new_fre for k in users.get(t, ())} | {k for t in new_fre for k in callers.get(t, ())}
            new_fr, new_fre = set(), set()
            jobs = [(k,) + asked(k) for k in sorted(again)]
            jobs = [j for j in jobs if j[1:] != last.get(j[0], (False, ()))]
            if not jobs:
                break
            for j in jobs:
                last[j[0]] = j[1:]
            todo, answers = [j[0] for j in jobs], ask(jobs)
        return fr, fre, tails

    # the registers a function may read or change without it meaning anything (see solve_convention)
    RESERVED = sum(1 << r for r in range(4, 12)) | sum(1 << (16 + v) for v in range(16, 32))
    SCRATCH = (1 << 12) | sum(1 << (16 + v) for v in range(4, 16))
    LOW_THUMB = ~sum(1 << r for r in range(8, 12))  # Thumb saves r8-r11 by moving them to low registers, and rarely uses them otherwise

    def convention_facts(self, key, insts):
        """One function's part of solve_convention: ((read before anything defines them, written, saved) as register masks, the
        functions it calls, [(a function it calls, the scratch registers it reads right after the call before writing them)])"""
        an = self.an
        th, start = key & 1, key & ~1
        defined = {start: 0}
        work = [start]
        reads = wrote = saved = 0
        while work:
            a = work.pop()
            i = insts.get(a)
            if i is None:
                continue
            st = defined[a]
            rd, wr = reg_rw(i)
            n = i.note
            if n.startswith('stm r13!') or n.startswith('vstm sp!') or n == 'push' or (n.startswith('str ') and '[r13' in n):  # a save
                # a save doesn't define the register: code that reads it after the push still reads its caller's value. A code
                # patch's hooks do this (push everything, mov r0, r6, call): read as defined, r6 came in as 0 (2026-12-07)
                # Only what still holds the caller's value is saved: a hook that redoes the instruction it replaced before its push
                # (one code mod's at 0x003168fc: mov r4, r1, then push everything) hands that register back changed (2026-12-07)
                saved |= rd & ~st
            else:
                reads |= rd & ~st
            st |= wr
            wrote |= wr
            succ = []
            if i.kind == B and not ((i.target | th) in an.funcs and i.target != start):
                succ.append(i.target)
            if i.kind == JMP and i.jt:
                succ += [t & ~1 for t in i.jt if (t & 1) == th]
            if i.falls_through:
                succ.append(a + i.size)
            for b in succ:
                if b in insts:
                    old = defined.get(b)
                    new = st if old is None else old & st
                    if new != old:
                        defined[b] = new
                        work.append(b)
        if th:
            reads &= self.LOW_THUMB
            wrote &= self.LOW_THUMB
        called = set()
        after = {}
        for i in insts.values():
            if i.kind != CALL or i.target not in an.funcs:
                continue
            called.add(i.target)
            a, have, read = i.link, 0, 0
            for _ in range(24):
                n = insts.get(a & ~1)
                if n is None or n.kind != OP:
                    break
                rd, wr = reg_rw(n)
                read |= rd & self.SCRATCH & ~have
                if n.cond == 14:
                    have |= wr
                a = n.addr + n.size
            if read:
                after[i.target] = after.get(i.target, 0) | read
        return (reads, wrote, saved), sorted(called), sorted(after.items())

    def solve_convention(self, keys, facts, tails):
        """Hand-written code doesn't always keep to the calling convention: RVCT's soft float helpers, for one, pass values in r4-r8. --abi
        keeps those registers in the caller's locals, so the call sites of such a function pass what it reads and take back what it changes.
        Only those: a function's other registers in c->r may be stale, as ordinary callees leave them. A false alarm costs a load or a store."""
        reserved = self.RESERVED
        sums = {k: f[4][0] for k, f in zip(keys, facts)}
        called = set()
        after = {}
        for f in facts:
            called.update(f[4][1])
            for t, read in f[4][2]:
                after[t] = after.get(t, 0) | read
        eff_in = {k: v[0] & reserved for k, v in sums.items()}
        eff_out = {k: v[1] & ~v[2] & reserved for k, v in sums.items()}
        eff_wrote = {k: v[1] for k, v in sums.items()}
        # what a function leaves into reads, returns and writes on its behalf: a function is looked at again when one it leaves
        # into changed (going over all of them until nothing changed was seconds for a large game: its chains of pieces are long)
        users = defaultdict(list)
        for k, ts in tails.items():
            if k in sums:
                for t in ts:
                    if t in sums:
                        users[t].append(k)
        work = [k for k in tails if k in sums]
        queued = set(work)
        while work:
            k = work.pop()
            queued.discard(k)
            r, w, sv = sums[k]
            ni, no, nw = eff_in[k], eff_out[k], eff_wrote[k]
            for t in tails[k]:
                if t in sums:
                    ni |= eff_in[t] & ~w & ~sv
                    no |= eff_out[t] & ~sv
                    nw |= eff_wrote[t]
            if ni != eff_in[k] or no != eff_out[k] or nw != eff_wrote[k]:
                eff_in[k], eff_out[k], eff_wrote[k] = ni, no, nw
                for u in users.get(k, ()):
                    if u not in queued:
                        queued.add(u)
                        work.append(u)
        cin = {k: eff_in[k] for k in called if eff_in[k]}
        cout = {k: eff_out[k] for k in called if eff_out[k]}
        # results in scratch registers: the caller reads one right after the call, and the callee writes it
        for t, read in after.items():
            got = read & eff_wrote[t]
            if got:
                cout[t] = cout.get(t, 0) | got
        # what they tail-call returns on their behalf
        work = list(cout)
        while work:
            k = work.pop()
            for t in tails.get(k, ()):
                if t in sums and cout[k] & ~cout.get(t, 0):
                    cout[t] = cout.get(t, 0) | cout[k]
                    work.append(t)
        return cin, cout

    # ------------------------------------------------------------ the work one process does for a batch of functions
    # (tools/recomp/par.py runs these in other processes; with one process, run() calls them here)
    def do_facts(self, keys):
        return [self.function_facts(k) for k in keys]

    def do_demand(self, jobs):
        return [self.flag_demand(k, self.an.explore(k)[0], returns_flags, reading_tails) for k, returns_flags, reading_tails in jobs]

    def do_marks(self, marks):
        self.flag_returning, self.flag_reading_entries, self.custom_in, self.custom_out = marks

    def named(self, src):
        """the program's functions that a piece of C names (the ones it defines among them), for its file's prototypes"""
        if self.names is None:
            self.names = {fname(k) for k in self.an.funcs}
        return sorted(self.names.intersection(_FUNCTION.findall(src)))

    def do_emit(self, keys):
        """(the functions' C with an empty line between them, each one's length, the functions each one names, the table entries,
        the counts, the undefined instructions) of a batch: one text, not one per function, is much less for the process that puts
        the files together to take in"""
        self.entries, self.stats, self.undefined = [], defaultdict(int), []
        srcs = [self.emit_function(k) for k in keys]
        return '\n\n'.join(srcs), [len(s) for s in srcs], [self.named(s) for s in srcs], self.entries, dict(self.stats), self.undefined

    BATCH = 48  # functions a process takes at a time

    def run(self, keys, pool=None):
        """Writes the program's C. pool: par.Pool with processes to share the per-function work with (None: all of it here). The
        files are the same either way, byte for byte: every function's part is a function of the program and the marks alone, and
        the parts are put together here in the functions' order."""
        if pool is None:
            from . import par
            pool = par.Local(self)
        def batches(items):
            return [items[n:n + self.BATCH] for n in range(0, len(items), self.BATCH)]
        if self.flag_opt:
            facts = [f for part in pool.run('facts', batches(keys)) for f in part]
            fr, fre, tails = self.solve_flags(keys, facts, lambda jobs: [a for part in pool.run('demand', batches(jobs)) for a in part])
            cin, cout = {}, {}
            if self.abi:
                cin, cout = self.solve_convention(keys, facts, tails)
                print('functions outside the calling convention: %d take registers, %d hand them back' % (len(cin), len(cout)))
            print('flag-returning functions: %d, entries reading flags: %d' % (len(fr), len(fre)))
            del facts
            self.do_marks((fr, fre, cin, cout))
            pool.tell('marks', (fr, fre, cin, cout))
        os.makedirs(self.outdir, exist_ok=True)
        for f in os.listdir(self.outdir):
            if f.startswith('code_') and f.endswith('.c'):
                os.remove(os.path.join(self.outdir, f))
        files = []
        chunk = []
        uses = set()  # the functions the file being put together names
        n = 0
        def flush():
            nonlocal chunk, n
            if not chunk:
                return
            path = os.path.join(self.outdir, 'code_%03d.c' % n)
            with open(path, 'w') as f:
                f.write(code_head(uses))
                f.write('\n\n'.join(chunk))
                f.write('\n')
            files.append(path)
            n += 1
            chunk = []
            uses.clear()
        size = 0
        entries, stats, undefined = [], defaultdict(int), []
        for text, lengths, names, part_entries, part_stats, part_undefined in pool.run('emit', batches(keys)):
            entries += part_entries
            undefined += part_undefined
            for name, count in part_stats.items():
                stats[name] += count
            # a file ends after the function that takes it past 1.5 MB: the batch's text is cut there, and only there.
            # (So a function that appears or goes moves the ends of the files after it, until one falls where it was: with a large
            # program's real lengths, 1 file changed in half the cases, 5 on average, 17 of 556 or fewer in 95%. Ends tied to
            # address lines would make that 1, but put every function in other company, so every file would compile again once.)
            start = at = 0
            for length, named in zip(lengths, names):
                at += length
                size += length
                uses.update(named)
                if size > 1_500_000:
                    chunk.append(text[start:at])
                    flush()
                    size = 0
                    start = at + 2
                at += 2  # (the empty line between two functions)
            if start < len(text):
                chunk.append(text[start:])
        flush()
        self.entries, self.stats, self.undefined = entries, stats, undefined
        # every function's prototype, for table.c, which names them all (the code files have their own: code_head)
        with open(os.path.join(self.outdir, 'guest.h'), 'w') as f:
            f.write('#pragma once\n#include "cpu.h"\n\n')
            for k in keys:
                f.write('void %s(CPU *c, u32 entry);\n' % fname(k))
        ents = sorted(set(self.entries))  # a resume site shared by several functions: the same pick every run
        seen = set()
        with open(os.path.join(self.outdir, 'table.c'), 'w') as f:
            f.write('#include "guest.h"\n\nconst GuestEntry guest_entries[] = {\n')
            cnt = 0
            for addr, fn, k in ents:
                if addr in seen:
                    continue
                seen.add(addr)
                f.write('  {0x%xu, %s, %d},\n' % (addr, fn, k))
                cnt += 1
            f.write('};\nconst u32 guest_entry_count = %d;\n' % cnt)
            cros = self.an.img.cros
            if cros:
                f.write('\nconst u32 guest_has_static_module = 1;\n')
            if cros and cros.mods:
                # the slots the runtime's ldr:ro moves each CRO module's code to (tools/recomp/cro.py)
                f.write('\nconst GuestCro guest_cros[] = {\n')
                for m in cros.mods:
                    f.write('  {"%s", 0x%xu, 0x%xu},\n' % (m.name, m.base, m.slot_size()))
                f.write('};\nconst u32 guest_cro_count = %d;\n' % len(cros.mods))
            # classes by name, for profiles that find addresses through RTTI (tools/recomp/rtti.py)
            cls = sorted(rtti.classes(self.an.img).items())
            if cls:
                f.write('\nconst GuestClass guest_classes[] = {\n')
                for name, vptr in cls:
                    f.write('  {"%s", 0x%xu},\n' % (name, vptr))
                f.write('};\nconst u32 guest_class_count = %d;\n' % len(cls))
        files.append(os.path.join(self.outdir, 'table.c'))
        return files


_REG = re.compile(r'(?<![\w>\[])(r|S)(\d+)\b')


def reg_rw(i):
    """(registers and VFP registers an instruction's C reads, those it writes) as masks: r0-r15 in bits 0-15, S0-S31 above them"""
    m = i.regrw
    if m is None:
        txt = ' '.join(i.code)
        wr = rd = 0
        for m in _REG.finditer(txt):
            bit = 1 << (int(m.group(2)) + (16 if m.group(1) == 'S' else 0))
            if txt[m.end():m.end() + 3] == ' = ':  # the left side of an assignment
                wr |= bit
            else:
                rd |= bit
        m = i.regrw = (rd, wr)
    return m


def jobs_wanted(arg):
    """how many processes: --jobs, else RECOMP_JOBS, else every logical CPU"""
    n = arg or int(os.environ.get('RECOMP_JOBS') or 0)
    if not n:
        # (a packaged app's "python" is the app itself, which may not start as a helper process: one process there unless asked)
        n = 1 if getattr(sys, 'frozen', False) else os.cpu_count() or 1
    return max(1, n)


def whole_pieces(an, keys, ranges, log=print):
    """The safe ranges, each end moved up so that it doesn't cut a function between two of its pieces. A range given by a margin
    (the video decoder's) ends at any address: game Z1's ended at 0x4c60fc, the return address of a blx in the function at
    0x4c60c0 and a piece of its own. The first piece, safe, fell into the second, fast, as into a function that keeps the calling
    convention: it put back r4-r11 and sp as they were before, over the ones the second piece had just popped, and the caller went
    on with a stack pointer 32 bytes low. The game ended at "jump to 00000000" when a chest's item was taken (2026-12-09)."""
    starts = sorted(set(k & ~1 for k in keys))
    out = []

    def unframed(key):
        # A piece of the function before it, not a function of its own that happens to follow a call that never returns: it
        # saves no lr at its start, yet takes registers off the stack (ldm sp!, {...}; Thumb pop). Without this test game K's
        # range grew by 360 KB of functions that end in such calls.
        if an.saves_lr(key):
            return False
        insts, _ = an.explore(key)
        if key & 1:
            return any((i.word & 0xFE00) == 0xBC00 for i in insts.values())
        return any((i.word & 0x0FFF0000) == 0x08BD0000 for i in insts.values())
    for lo, hi in ranges:
        while True:
            more = hi
            for k in keys:
                start, th = k & ~1, k & 1
                if not lo <= start < hi:
                    continue
                insts, _ = an.explore(k)
                for a, i in insts.items():
                    nxt = a + i.size
                    if i.falls_through and nxt not in insts and nxt >= hi and (nxt | th) in an.funcs and unframed(nxt | th):
                        # the piece it falls into, up to the next function's start
                        j = bisect.bisect_right(starts, nxt)
                        more = max(more, starts[j] if j < len(starts) else nxt + 4)
            if more == hi:
                break
            log('safe range %x-%x: its end cut a function in two, moved to %x' % (lo, hi, more))
            hi = more
        out.append((lo, hi))
    # The same away from a range's end: a mod's hook that goes back into the middle of the game's function it was hooked from
    # (one code mod's at 0x8762ec, back to 0x174e0c) runs on into that function's next piece, which pops the frame.
    # That piece is made safe as well, as a range of its own.
    while True:
        new = set()
        for k in keys:
            start, th = k & ~1, k & 1
            if not any(lo <= start < hi for lo, hi in out):
                continue
            insts, _ = an.explore(k)
            for a, i in insts.items():
                nxt = a + i.size
                if (i.falls_through and nxt not in insts and (nxt | th) in an.funcs
                        and not any(lo <= nxt < hi for lo, hi in out) and unframed(nxt | th)):
                    j = bisect.bisect_right(starts, nxt)
                    new.add((nxt, starts[j] if j < len(starts) else nxt + 4))
        if not new:
            break
        for lo, hi in sorted(new):
            log('safe range %x-%x added: safe code runs on into this piece of a function' % (lo, hi))
        out += sorted(new)
    return out


def main():
    import argparse
    from .image import Image
    ap = argparse.ArgumentParser()
    ap.add_argument('gamedir')
    ap.add_argument('outdir')
    ap.add_argument('--extra', action='append', default=[], help='file listing extra function addresses')
    ap.add_argument('--lazy', help='only emit the function at this address (and new functions it calls)')
    ap.add_argument('--lazy-out', help='C file for --lazy')
    ap.add_argument('--abi', action='store_true', help='Wii U mode: trust the calling convention, drop resume points')
    ap.add_argument('--safe-range', action='append', default=[], metavar='LO-HI',
                    help='with --abi: generate the functions in this address range (hex) the safe way; may be given more than once')
    ap.add_argument('--jobs', type=int, default=0,
                    help='processes to share the work with (default: RECOMP_JOBS, else every logical CPU); the output is the same for any number')
    args = ap.parse_args()
    if args.lazy:
        return lazy(args)
    pool = None
    if jobs_wanted(args.jobs) > 1:
        # (started first: they read the program while this process finds its functions)
        from . import par
        pool = par.Pool(jobs_wanted(args.jobs), args.gamedir)
    img = Image(args.gamedir)
    an = Analyzer(img)
    for path in args.extra:
        if os.path.exists(path):
            for line in open(path):
                line = line.split('#')[0].strip()
                if line:
                    an.extra.add(int(line, 16))
    keys = an.discover()
    em = Emitter(an, args.outdir)
    em.abi = args.abi
    em.safe_ranges = whole_pieces(an, keys, [tuple(int(x, 16) for x in r.split('-')) for r in args.safe_range])
    if pool:
        pool.tell('program', (keys, sorted(an.setjmp), em.abi, em.safe_ranges, em.flag_opt))
        an.cache.clear()  # (the other processes decode what they are given: this one is done with its instructions)
    files = em.run(keys, pool)
    if pool:
        pool.close()
    with open(os.path.join(args.outdir, 'funcs.txt'), 'w') as f:
        for k in keys:
            f.write('%x\n' % k)
    # the others are reached only by direct calls and branches of the program's code (every caller is known)
    with open(os.path.join(args.outdir, 'pointed.txt'), 'w') as f:
        for k in keys:
            if k in an.pointed:
                f.write('%x\n' % k)
    print('functions: %d, entries: %d, files: %d' % (len(keys), len(em.entries), len(files)))
    for k, v in sorted(em.stats.items()):
        print('  %s: %d' % (k, v))
    if em.undefined:
        from collections import Counter
        cnt = Counter(n for _, _, n in em.undefined)
        print('undefined instructions in reachable code: %d' % len(em.undefined))
        for k, v in cnt.most_common(30):
            print('   %5d %s' % (v, k))


def lazy(args):
    """Emits one C file with a function the full build lacks, for the runtime to load as a dylib."""
    from .image import Image
    img = Image(args.gamedir)
    an = Analyzer(img, log=lambda *a: None)
    known = set()
    for line in open(os.path.join(args.outdir, 'funcs.txt')):
        known.add(int(line, 16))
    for k in known:
        an.funcs[k] = True
    root = int(args.lazy, 16)
    new = []
    queue = [root]
    an.funcs[root] = True
    while queue:
        f = queue.pop()
        new.append(f)
        insts, _ = an.explore(f)
        for i in insts.values():
            if i.kind == CALL and i.target not in an.funcs and an.decode(i.target & ~1, i.target & 1):
                an.funcs[i.target] = True
                queue.append(i.target)
    em = Emitter(an, args.outdir)
    em.flag_opt = False
    srcs = [em.emit_function(k) for k in new]
    with open(args.lazy_out, 'w') as f:
        f.write('#include "guest.h"\n\n')
        for k in new:
            f.write('void %s(CPU *c, u32 entry);\n' % fname(k))
        f.write('\n'.join(srcs))
        ents = sorted(set(em.entries), key=lambda e: e[0])
        f.write('\nconst GuestEntry guest_lazy_entries[] = {\n')
        for addr, fn, k in ents:
            f.write('  {0x%xu, %s, %d},\n' % (addr, fn, k))
        f.write('};\nconst u32 guest_lazy_count = %d;\n' % len(ents))
    print('lazy: %d functions from %x' % (len(new), root))


if __name__ == '__main__':
    main()
