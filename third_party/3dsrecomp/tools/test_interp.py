#!/usr/bin/env python3
"""Differential test of the interpreter (runtime/interp.cpp) against the recompiler's own lowering: random instruction blocks
run through the generated C and through the interpreter, from the same registers and memory, and everything is compared.
Then the instructions that change the flow (branches, calls, returns), against what they must do.

usage: python -m tools.test_interp [count] [seed] [class,...]     (CC / CXX: the host compilers, gcc and g++ by default)
"""
import os
import random
import struct
import subprocess
import sys
import tempfile
import types

# (tools.test_cpu compares with Unicorn and imports it at the top: this test needs only its instruction generators)
for name in ('unicorn', 'unicorn.arm_const'):
    if name not in sys.modules:
        try:
            __import__(name)
        except ImportError:
            m = types.ModuleType(name)
            m.Uc = m.UC_ARCH_ARM = m.UC_MODE_ARM = m.UC_HOOK_CODE = m.arm_const = None
            sys.modules[name] = m

from tools import test_cpu as T  # noqa: E402
from tools.recomp import arm, thumb  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE, SCRATCH, SCRATCH_SIZE = T.CODE, T.SCRATCH, T.SCRATCH_SIZE

MAIN = r'''
enum { INTERP_OP, INTERP_JUMP, INTERP_CALL, INTERP_BRANCH, INTERP_SVC, INTERP_UNDEFINED };
int rt_interp_step(CPU *c, u32 pc, u32 *next, u32 *aux);
static void set(CPU *c, const u32 *buf, const u8 *pat) {
    memset(c, 0, sizeof *c);
    for (int i = 0; i < 15; i++) c->r[i] = buf[i];
    u32 f = buf[15];
    c->nf = (f >> 4) & 1; c->zf = (f >> 3) & 1; c->cf = (f >> 2) & 1; c->vf = (f >> 1) & 1; c->qf = f & 1; c->ge = (f >> 5) & 15;
    memcpy(c->s, buf + 16, 128);
    c->fpscr = buf[48];
    for (int i = 0; i < 0x10000; i += 256) memcpy(g_mem + 0x10000 + i, pat, 256);
}
int main(int argc, char **argv) {
    /* (the whole guest address space, as the runtime has it: a block of random instructions may read or write anywhere) */
    /* (one for each side: what a block writes outside the scratch area stays, and the other side must not find it) */
    u8 *mem[2];
    for (int i = 0; i < 2; i++) {
        mem[i] = mmap(0, (1ull << 32) + 0x10000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON | MAP_NORESERVE, -1, 0);
        if (mem[i] == MAP_FAILED) { printf("no memory"); return 1; }
    }
    FILE *in = fopen(argv[1], "rb");
    int bad = 0;
    for (int k = 0; k < (int)(sizeof tests / sizeof *tests); k++) {
        u32 buf[49];
        u8 pat[256];
        fread(buf, 4, 49, in);
        fread(pat, 1, 256, in);
        CPU a, b;
        g_mem = mem[0];
        set(&a, buf, pat);
        tests[k](&a);
        const u8 *kept = mem[0] + 0x10000;
        g_mem = mem[1];
        set(&b, buf, pat);
        const int th = codes[k][0], n = codes[k][1];
        u32 pc = 0x100000 | th;
        const char *why = 0;
        for (int i = 0; i < n; i++) {
            if (th) *(u16 *)(g_mem + 0x100000 + 2 * i) = (u16)codes[k][2 + i];
            else *(u32 *)(g_mem + 0x100000 + 4 * i) = codes[k][2 + i];
        }
        for (int i = 0; i < n && !why; i++) {
            u32 next = 0, aux = 0;
            int kind = rt_interp_step(&b, pc, &next, &aux);
            if (kind != INTERP_OP) why = kind == INTERP_UNDEFINED ? "undefined" : "not straight-line";
            else if (next != pc + (th ? 2 : 4)) why = "next";
            pc = next;
        }
        if (!why) {
            for (int i = 0; i < 15 && !why; i++) if (a.r[i] != b.r[i]) why = "a register";
            if (!why && (a.nf != b.nf || a.zf != b.zf || a.cf != b.cf || a.vf != b.vf)) why = "nzcv";
            if (!why && (a.qf != b.qf || a.ge != b.ge)) why = "q or ge";
            if (!why && a.fpscr != b.fpscr) why = "fpscr";
            if (!why && memcmp(a.s, b.s, 128)) why = "a VFP register";
            if (!why && memcmp(kept, g_mem + 0x10000, 0x10000)) why = "memory";
        }
        if (why) {
            bad++;
            printf("%d %s\n", k, why);
            for (int i = 0; i < 15; i++) if (a.r[i] != b.r[i]) printf("  r%d generated %08x interpreted %08x\n", i, a.r[i], b.r[i]);
            printf("  nzcvq ge generated %u%u%u%u%u %x interpreted %u%u%u%u%u %x\n", a.nf, a.zf, a.cf, a.vf, a.qf, a.ge, b.nf, b.zf, b.cf, b.vf, b.qf, b.ge);
            for (int i = 0; i < 32; i++) if (memcmp(&a.s[i], &b.s[i], 4)) printf("  s%d generated %08x interpreted %08x\n", i, F2U(a.s[i]), F2U(b.s[i]));
        }
    }
    printf("done %d\n", bad);
    return 0;
}
'''

# the flow: (name, thumb, words, registers set, expected kind, expected next, expected aux or None, registers expected)
FLOW = [
    ('b forward', 0, [0xEA000002], {}, 'BRANCH', CODE + 16, None, {}),
    ('b backward', 0, [0xEAFFFFFC], {}, 'BRANCH', CODE - 8, None, {}),
    ('bne not taken (zf set)', 0, [0x1A000002], {'zf': 1}, 'OP', CODE + 4, None, {}),
    ('bl', 0, [0xEB000010], {}, 'CALL', CODE + 8 + 0x40, CODE + 4, {14: CODE + 4}),
    ('blx to Thumb, H set', 0, [0xFB000010], {}, 'CALL', (CODE + 8 + 0x40 + 2) | 1, CODE + 4, {14: CODE + 4}),
    ('bx lr', 0, [0xE12FFF1E], {14: 0x00123455}, 'JUMP', 0x00123455, None, {}),
    ('blx r3', 0, [0xE12FFF33], {3: 0x00200001}, 'CALL', 0x00200001, CODE + 4, {14: CODE + 4}),
    ('mov pc, lr', 0, [0xE1A0F00E], {14: 0x00123458}, 'JUMP', 0x00123458, None, {}),
    ('pop {r4, pc}', 0, [0xE8BD8010], {13: SCRATCH + 0x100}, 'JUMP', None, None, {13: SCRATCH + 0x108}),
    ('ldr pc, [sp], #4', 0, [0xE49DF004], {13: SCRATCH + 0x100}, 'JUMP', None, None, {13: SCRATCH + 0x104}),
    ('add pc, pc, r0, lsl #2', 0, [0xE08FF100], {0: 3}, 'JUMP', CODE + 8 + 12, None, {}),
    ('svc 0x32', 0, [0xEF000032], {}, 'SVC', CODE + 4, 0x32, {}),
    ('movw (not ARMv6)', 0, [0xE3001234], {}, 'UNDEFINED', None, 0xE3001234, {}),
    ('thumb b', 1, [0xE002], {}, 'BRANCH', (CODE + 4 + 4) | 1, None, {}),
    ('thumb beq taken', 1, [0xD0FE], {'zf': 1}, 'BRANCH', (CODE + 4 - 4) | 1, None, {}),
    ('thumb beq not taken', 1, [0xD0FE], {'zf': 0}, 'OP', (CODE + 2) | 1, None, {}),
    ('thumb bl pair', 1, [0xF000, 0xF810], {}, 'CALL', (CODE + 4 + 0x20) | 1, (CODE + 4) | 1, {14: (CODE + 4) | 1}),
    ('thumb blx pair to ARM', 1, [0xF000, 0xE810], {}, 'CALL', (CODE + 4 + 0x20) & ~3, (CODE + 4) | 1, {14: (CODE + 4) | 1}),
    ('thumb bx lr', 1, [0x4770], {14: 0x00123454}, 'JUMP', 0x00123454, None, {}),
    ('thumb blx r2', 1, [0x4790], {2: 0x00300000}, 'CALL', 0x00300000, (CODE + 2) | 1, {14: (CODE + 2) | 1}),
    ('thumb pop {r0, pc}', 1, [0xBD01], {13: SCRATCH + 0x100}, 'JUMP', None, None, {13: SCRATCH + 0x108}),
    ('thumb mov pc, r1', 1, [0x468F], {1: 0x00111110}, 'JUMP', 0x00111111, None, {}),
    ('thumb svc 9', 1, [0xDF09], {}, 'SVC', (CODE + 2) | 1, 9, {}),
]
KINDS = ['OP', 'JUMP', 'CALL', 'BRANCH', 'SVC', 'UNDEFINED']

FLOW_MAIN = r'''
enum { INTERP_OP, INTERP_JUMP, INTERP_CALL, INTERP_BRANCH, INTERP_SVC, INTERP_UNDEFINED };
int rt_interp_step(CPU *c, u32 pc, u32 *next, u32 *aux);
int main(void) {
    g_mem = calloc(1, 0x200000);
    for (int k = 0; k < (int)(sizeof flow / sizeof *flow); k++) {
        CPU c;
        memset(&c, 0, sizeof c);
        for (int i = 0; i < 15; i++) c.r[i] = flow[k].r[i];
        c.zf = flow[k].zf;
        for (u32 a = 0; a < 0x10000; a += 4) *(u32 *)(g_mem + 0x10000 + a) = 0x00400000 + a;  /* what a pop finds */
        const int th = flow[k].thumb;
        for (int i = 0; i < 2; i++) {
            if (th) *(u16 *)(g_mem + 0x100000 + 2 * i) = (u16)flow[k].w[i];
            else *(u32 *)(g_mem + 0x100000 + 4 * i) = flow[k].w[i];
        }
        u32 next = 0, aux = 0;
        int kind = rt_interp_step(&c, 0x100000 | th, &next, &aux);
        printf("%d %d %08x %08x", k, kind, next, aux);
        for (int i = 0; i < 15; i++) printf(" %08x", c.r[i]);
        printf("\n");
    }
    return 0;
}
'''


def build(tmp, name, csrc):
    cc, cxx = os.environ.get('CC', 'gcc'), os.environ.get('CXX', 'g++')
    rt = os.path.join(ROOT, 'runtime')
    cpath = os.path.join(tmp, name + '.c')
    with open(cpath, 'w', newline='') as f:
        f.write(csrc)
    subprocess.check_call([cc, '-O1', '-w', '-ffp-contract=off', '-I', rt, '-c', cpath, '-o', os.path.join(tmp, name + '.o')])
    io = os.path.join(tmp, 'interp.o')
    if not os.path.exists(io):
        subprocess.check_call([cxx, '-O2', '-w', '-std=gnu++17', '-I', rt, '-c', os.path.join(rt, 'interp.cpp'), '-o', io])
    exe = os.path.join(tmp, name + ('.exe' if os.name == 'nt' else ''))
    subprocess.check_call([cxx, os.path.join(tmp, name + '.o'), io, '-lm', '-o', exe])
    return exe


def flow_test(tmp):
    rows = []
    for name, th, words, given, kind, nxt, aux, want in FLOW:
        regs = [0] * 15
        for k, v in given.items():
            if k != 'zf':
                regs[k] = v
        w = (words + [0])[:2]
        rows.append('{%d, %d, {%s}, {%s}}' % (th, given.get('zf', 0), ', '.join('0x%xu' % x for x in w),
                                           ', '.join('0x%xu' % x for x in regs)))
    src = '\n'.join(['#include "cpu.h"', '#include <stdio.h>', '#include <stdlib.h>', 'u8 *g_mem;',
                     'static const struct { int thumb, zf; u32 w[2], r[15]; } flow[] = {%s};' % ',\n'.join(rows), FLOW_MAIN])
    out = subprocess.check_output([build(tmp, 'flow', src)]).decode().split('\n')
    bad = 0
    for line, (name, th, words, given, kind, nxt, aux, want) in zip(out, FLOW):
        f = line.split()
        got_kind, got_next, got_aux = KINDS[int(f[1])], int(f[2], 16), int(f[3], 16)
        regs = [int(x, 16) for x in f[4:]]
        if nxt is None and kind == 'JUMP':  # a pop: the word the stack held (see FLOW_MAIN), from the last slot popped
            nxt = 0x00400000 + (want[13] - 4 - SCRATCH)
        errs = []
        if got_kind != kind:
            errs.append('kind %s, expected %s' % (got_kind, kind))
        if nxt is not None and got_next != nxt:
            errs.append('next %08x, expected %08x' % (got_next, nxt))
        if aux is not None and got_aux != aux:
            errs.append('aux %08x, expected %08x' % (got_aux, aux))
        for k, v in want.items():
            if regs[k] != v:
                errs.append('r%d %08x, expected %08x' % (k, regs[k], v))
        if errs:
            bad += 1
            print('FLOW %s: %s' % (name, '; '.join(errs)))
    print('flow: %d of %d wrong' % (bad, len(FLOW)))
    return bad


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    classes = sys.argv[3].split(',') if len(sys.argv) > 3 else list(T.GENS)
    r = random.Random(seed)
    ctx = arm.Ctx(None)
    cases = []
    while len(cases) < count:
        cls = r.choice(classes)
        n = r.randint(1, 4)
        words, insts = [], []
        while len(words) < n:
            w = T.GENS[cls](r)
            if cls == 'thumb':
                i = thumb.decode(CODE + 2 * len(words), w, 0, ctx)
            else:
                i = arm.decode(CODE + 4 * len(words), w, ctx)
            if not T.acceptable(w, i):
                continue
            words.append(w)
            insts.append(i)
        regs = [T.rnd_reg(r) for _ in range(15)]
        if cls in ('mem', 'vfp'):
            for k in range(4):
                regs[k] = r.randrange(0, 0x40) & ~7
            for k in range(8, 13):
                regs[k] = SCRATCH + 0x1000 * (k - 7) + (r.randrange(0, 0x100) & ~7)
        regs[13] = SCRATCH + 0x8000
        flags = r.getrandbits(5) | (r.getrandbits(4) << 5)
        vregs = [T.rnd_freg(r) for _ in range(32)]
        fpscr = r.choice([0, 0, 0x00400000, 0x00800000, 0x00C00000])  # (the rounding mode, for the conversions that use it)
        pat = bytes(r.getrandbits(8) for _ in range(256))
        cases.append((cls, words, insts, regs, flags, vregs, fpscr, pat))

    tmp = tempfile.mkdtemp()
    src = ['#include "cpu.h"', '#include <stdio.h>', '#include <stdlib.h>', '#include <sys/mman.h>', 'u8 *g_mem;',
           'void rt_dispatch(CPU *c, u32 u) {} void rt_svc(CPU *c, u32 i) {} void rt_undefined(CPU *c, u32 a, u32 w) {}']
    for k, case in enumerate(cases):
        src.append(T.c_function('t%d' % k, case[2]))
    src.append('typedef void (*TF)(CPU *); static TF tests[] = {%s};' % ','.join('t%d' % k for k in range(len(cases))))
    src.append('static const u32 codes[][6] = {%s};' % ','.join(
        '{%d,%d,%s}' % (1 if c[0] == 'thumb' else 0, len(c[1]), ','.join('0x%xu' % w for w in c[1])) for c in cases))
    src.append(MAIN)
    exe = build(tmp, 't', '\n'.join(src))
    inp = os.path.join(tmp, 'in.bin')
    with open(inp, 'wb') as f:
        for cls, words, insts, regs, flags, vregs, fpscr, pat in cases:
            f.write(struct.pack('<15I', *regs) + struct.pack('<I', flags) + struct.pack('<32I', *vregs) + struct.pack('<I', fpscr) + pat)
    out = subprocess.check_output([exe, inp]).decode().split('\n')
    from collections import Counter
    by_class, shown = Counter(), 0
    for line in out:
        f = line.split(' ', 1)
        if f[0].isdigit():
            k = int(f[0])
            by_class[cases[k][0]] += 1
            shown += 1
            if shown <= 25:
                print('FAIL %s (%s):' % (cases[k][0], f[1]))
                for w, i in zip(cases[k][1], cases[k][2]):
                    print('   %08x  %s    %s' % (w, i.note, ' '.join(i.code)[:150]))
        elif shown <= 25 and line.startswith('  '):
            print(' ' + line)
    total = sum(by_class.values())
    print('%d of %d blocks differ %s' % (total, len(cases), dict(by_class)))
    bad = flow_test(tmp)
    sys.exit(1 if total or bad else 0)


if __name__ == '__main__':
    main()
