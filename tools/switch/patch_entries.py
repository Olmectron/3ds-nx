#!/usr/bin/env python3
"""A few new entries added to a game's recompiled C without recompiling the whole game to C again: patch_entries.py <game dir>.

A run on the console that met an address with no code used to cost the game's whole regeneration (over an hour for the largest one,
for one function) and then every file through gcc. This writes only the new functions, into <gen dir>/code_patch_NNN.c, and adds
their entries to table.c: two files to compile, then the link.

How the new functions are made: the safe way (every register through memory at calls, a resume point at each return site), with the
glue the mixed build already has where safe code hands over to fast code. The whole-program facts the fast code needs (which callees
take or hand back registers outside the calling convention, which return flags) aren't known for a function met this late, and safe
code doesn't need them. They are a handful of functions, so what that costs in speed isn't seen; the next full regeneration (when the
recompiler changes, or with build_switch.py --full-gen) makes them the fast way with everything else.

What it leaves alone: every code_NNN.c and guest.h (so nothing else recompiles: the build goes by dates, and each code file has its
own prototypes), and functions.txt.
What it writes: code_patch_NNN.c (the full regeneration removes them: it deletes code_*.c), table.c, and funcs.txt (the new keys).

As a module: patch(game_dir) returns how many functions it added, or None when only a full regeneration will do."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
LIMIT = 3000  # more new entries than this is no patch: the full regeneration, which makes them the fast way


def read_keys(path):
    out = set()
    if os.path.isfile(path):
        for line in open(path):
            line = line.split('#')[0].strip()
            if line:
                out.add(int(line, 16))
    return out


def new_keys(g, functions_list):
    """the entries the game's list has that its generated C doesn't, or None when that can't be told (no C yet)"""
    funcs = f'{g.gen_dir}/funcs.txt'
    if not os.path.isfile(funcs) or not os.path.isfile(f'{g.gen_dir}/table.c'):
        return None
    known = read_keys(funcs) | read_keys(f'{g.gen_dir}/patch_rejected.txt')
    # and what the table already enters some other way: the resume points of safe code (a return site there needs nothing new)
    known |= {int(m.group(1), 16) for m in ENTRY.finditer(open(f'{g.gen_dir}/table.c').read())}
    return read_keys(functions_list) - known


def patch(game_dir, log=print):
    game_dir = os.path.abspath(game_dir).replace('\\', '/')
    sys.path.insert(0, ROOT + '/tools/win')
    saved = dict(os.environ)
    import build3ds
    os.environ.clear()  # (build3ds.py sets DEVKITPRO to the Wii U toolchain's copy when it's imported)
    os.environ.update(saved)
    g = build3ds.Game(os.path.basename(game_dir), game_dir)
    g.mixed()
    wanted = new_keys(g, build3ds.functions_list(g))
    if wanted is None or len(wanted) > LIMIT:
        return None
    table = f'{g.gen_dir}/table.c'
    if not wanted:
        os.utime(table)  # the list's date changed, what it holds didn't: nothing to make again
        return 0

    os.environ.setdefault('RECOMP_CRO_BASE', build3ds.CRO_BASE)
    sys.path.insert(0, ROOT + '/third_party/3dsrecomp')
    from tools.recomp import gen
    from tools.recomp.image import Image
    from tools.recomp.ins import CALL
    an = gen.Analyzer(Image(game_dir), log=lambda *a: None)
    for k in read_keys(f'{g.gen_dir}/funcs.txt'):
        an.funcs[k] = True
    # the new entries and whatever they call that the game's C doesn't have either; all known before any is explored, so each stops
    # where another starts, as in a full regeneration
    new, rejected, queue = [], [], sorted(wanted)
    for k in queue:
        an.funcs[k] = True
    while queue:
        k = queue.pop()
        insts, ok = an.explore(k)
        if not insts or not an.decode(k & ~1, k & 1):
            rejected.append(k)  # not code (a data address the console jumped to is a crash of its own, not a missing function)
            del an.funcs[k]
            continue
        new.append(k)
        for i in insts.values():
            if i.kind == CALL and i.target not in an.funcs and an.decode(i.target & ~1, i.target & 1):
                an.funcs[i.target] = True
                queue.append(i.target)
    new.sort()
    em = gen.Emitter(an, g.gen_dir)
    em.flag_opt = False  # (the flag analysis is whole-program too)
    if g.mode == 'abi':
        em.abi = True
        em.safe_ranges = list(g.safe_ranges) + [(k & ~1, (k & ~1) + 2) for k in new]
    srcs = [em.emit_function(k) for k in new] if new else []
    if em.undefined:
        log(f'  ({len(em.undefined)} undefined instructions in the new code: it stops there if it runs them)')

    if new:
        n = len([f for f in os.listdir(g.gen_dir) if re.fullmatch(r'code_patch_\d+\.c', f)])
        with open(f'{g.gen_dir}/code_patch_{n:03d}.c', 'w', newline='\n') as f:
            # as every code file starts: a prototype for each function it names, the new ones among them (guest.h stays as it is)
            f.write(gen.code_head({name for s in srcs for name in em.named(s)}))
            f.write('\n\n'.join(srcs) + '\n')
        add_to_table(table, sorted(set(em.entries)), [gen.fname(k) for k in new])
        with open(f'{g.gen_dir}/funcs.txt', 'a', newline='\n') as f:
            f.writelines('%x\n' % k for k in new)
    else:
        os.utime(table)
    if rejected:
        with open(f'{g.gen_dir}/patch_rejected.txt', 'a', newline='\n') as f:
            f.writelines('%x\n' % k for k in rejected)
    log(f'{len(new)} new functions added to the game\'s C without recompiling the rest: ' +
        ' '.join('%08x' % k for k in new[:10]) + (' ...' if len(new) > 10 else '') +
        (f'; {len(rejected)} addresses were not code: ' + ' '.join('%08x' % k for k in rejected[:6]) if rejected else ''))
    return len(new)


ENTRY = re.compile(r'\s*\{0x([0-9a-f]+)u, (\w+), (\d+)\},\n')


def add_to_table(path, entries, names):
    """table.c with these (address, function, entry index) added in address order (the runtime searches it by halves); an address the
    table already has keeps its first owner, as in a full regeneration"""
    lines = open(path).read().split('\n')
    lines = [l + '\n' for l in lines[:-1]] + ([lines[-1]] if lines[-1] else [])
    first = next(i for i, l in enumerate(lines) if l.startswith('const GuestEntry guest_entries[]'))
    last = next(i for i in range(first + 1, len(lines)) if lines[i].startswith('};'))
    count_at = next(i for i in range(last, len(lines)) if lines[i].startswith('const u32 guest_entry_count'))
    rows = []
    for l in lines[first + 1:last]:
        m = ENTRY.fullmatch(l)
        if not m:
            raise ValueError(f'{path}: a line in the table that is not an entry: {l[:60]!r}')
        rows.append((int(m.group(1), 16), m.group(2), int(m.group(3))))
    have = {a for a, _, _ in rows}
    for a, fn, k in entries:
        if a not in have:
            have.add(a)
            rows.append((a, fn, k))
    rows.sort(key=lambda r: r[0])
    head = lines[:first]
    protos = ['void %s(CPU *c, u32 entry);\n' % n for n in names if not any(l.startswith('void %s(' % n) for l in head)]
    out = head + protos + [lines[first]] + ['  {0x%xu, %s, %d},\n' % r for r in rows] + lines[last:count_at]
    out.append('const u32 guest_entry_count = %d;\n' % len(rows))
    out += lines[count_at + 1:]
    tmp = path + '.new'
    with open(tmp, 'w', newline='\n') as f:
        f.writelines(out)
    os.replace(tmp, path)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    r = patch(sys.argv[1])
    if r is None:
        sys.exit('no patch possible here (no generated C yet, or too many new entries): build_switch.py makes the game\'s C again')
