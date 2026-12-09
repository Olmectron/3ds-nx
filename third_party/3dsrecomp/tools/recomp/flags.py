"""Flag liveness: removes NZCV computations whose result is never read.

Assumptions (AAPCS): flags are not live into a call, and a call defines them (the callee's flags are
reloaded after it), unless the callee reads them on entry (see liveness). They are live out of a function only for "flag-returning" helpers, i.e. functions
whose callers test flags right after the call (RVCT's __aeabi_cfcmple and friends).

A set of flags is a mask here (NF | ZF | CF | VF): this runs over every instruction of the program several times.
"""
import re

from .ins import B, CALL, ICALL, JMP, SVC, UDF

FLAGS = ('nf', 'zf', 'cf', 'vf')
NF, ZF, CF, VF = 1, 2, 4, 8
BIT = {'nf': NF, 'zf': ZF, 'cf': CF, 'vf': VF}
ALL = NF | ZF | CF | VF
COND_READS = [
    ZF, ZF, CF, CF, NF, NF, VF, VF,
    CF | ZF, CF | ZF, NF | VF, NF | VF,
    ZF | NF | VF, ZF | NF | VF, 0, 0,
    0, 0, ZF, ZF,  # 16-19: fused signed conditions (gen.py fuse_compares)
]
_TOK = re.compile(r'\b(nf|zf|cf|vf)\b')
_ASSIGN_STMT = {f: re.compile(r'\b%s = [^;]*; ?' % f) for f in FLAGS}


def rw(i):
    """(reads, writes) of an instruction. What its code reads and writes is kept on the instruction; what its condition reads is
    added each time, since gen.py's fuse_compares changes the condition while it emits a function."""
    m = i.flagrw
    if m is None:
        txt = ' '.join(i.code)
        reads = writes = 0
        # a token is a read unless it is the left side of an assignment
        for t in _TOK.finditer(txt):
            if txt[t.end():t.end() + 3] == ' = ':
                writes |= BIT[t.group(1)]
            else:
                reads |= BIT[t.group(1)]
        m = i.flagrw = (reads, writes)
    return m[0] | COND_READS[i.cond], m[1]


def reads_flags_first(insts_seq):
    """Does this straight sequence read a flag before writing it?"""
    written = 0
    for i in insts_seq:
        if i is None:
            return False
        r, w = rw(i)
        if r & ~written:
            return True
        if i.cond == 14:
            written |= w
        if written == ALL or i.kind != 'op':
            return False
    return False


def liveness(insts, th, start, funcs, live_at_exit, entry_reads=frozenset()):
    """Returns {addr: live-out flags} for every instruction of a function. entry_reads: functions that read
    flags before setting them (mid-function code taken for an entry, a hook the flags pass through): flags are
    live at a jump into one and at a call to one."""
    exit_live = ALL if live_at_exit else 0
    # for each instruction, highest address first: (address, live out of it whatever follows, the instructions that follow it,
    # live into it whatever is live out of it, the flags that pass through it)
    steps = []
    for a in sorted(insts, reverse=True):
        i = insts[a]
        kind = i.kind
        cond = i.cond
        s = []
        exit_ = False
        if kind == B:
            if (i.target | th) in funcs and i.target != start:
                exit_ = 'all' if (i.target | th) in entry_reads else True
            else:
                s.append(i.target)
        elif kind == JMP:
            if i.jt:
                s += [t & ~1 for t in i.jt if (t & 1) == th and (t & ~1) in insts]
            exit_ = True
        elif kind == UDF:
            exit_ = True
        if cond != 14 or kind == 'op' or kind == CALL or kind == ICALL or kind == SVC:  # (Ins.falls_through)
            n = a + i.size
            if n in insts:
                s.append(n)
            elif (n | th) in entry_reads:
                exit_ = 'all'
            elif not exit_:
                exit_ = True
        r, w = rw(i)
        if kind == CALL and i.target in entry_reads:
            # a callee that reads the flags it is given gets them all. A mod's hook stands in for one instruction of the game with a
            # call, and the flags the game set before it pass through the hook to the branch after it: a mod's quad builder for its
            # texts, cmp r2, #4; ...; bl hook; ...; blt loop, ran its loop once and every text came out as one point (2026-12-08)
            gen, keep = ALL, 0
        elif kind == CALL or kind == ICALL:
            # the call defines all flags; nothing is live into it except what the condition reads
            gen, keep = (COND_READS[cond], ALL) if cond != 14 else (0, 0)
        else:
            gen, keep = r, (ALL & ~w if cond == 14 else ALL)
        steps.append((a, ALL if exit_ == 'all' else exit_live if exit_ else 0, s, gen, keep))
    live_in = dict.fromkeys(insts, 0)
    live_out = dict.fromkeys(insts, 0)
    changed = True
    while changed:
        changed = False
        for a, out, s, gen, keep in steps:
            for b in s:
                out |= live_in[b]
            inn = gen | (out & keep)
            if out != live_out[a] or inn != live_in[a]:
                live_out[a] = out
                live_in[a] = inn
                changed = True
    return live_out


def strip_dead(i, live_out):
    """The instruction's code with dead flag assignments removed (or None if unchanged)."""
    dead = rw(i)[1] & ~live_out
    if not dead or i.kind in (CALL, ICALL):
        return None
    code = []
    for line in i.code:
        for f in FLAGS:
            if dead & BIT[f]:
                line = _ASSIGN_STMT[f].sub('', line)
        code.append(line)
    return code
