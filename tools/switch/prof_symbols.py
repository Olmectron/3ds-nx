"""The console's profile (port/switch/prof_switch.cpp, switch.txt: profile = 1) by function: the [prof] lines of a log, the places in
them named from the build's .elf (its symbols, demangled), summed by function.

    python tools/switch/prof_symbols.py <log.txt> <build.elf> [--last N] [--top N]

--last N: the last N reports of each thread only (default 3: where the game was at the end); --top N: functions shown (30).
"""
import argparse
import bisect
import collections
import os
import re
import subprocess

DKP = os.environ.get('DEVKITPRO', 'C:/devkitPro').replace('\\', '/')
if not os.path.isdir(DKP + '/devkitA64'):
    DKP = 'C:/devkitPro'


def symbols(elf):
    nm = DKP + '/devkitA64/bin/aarch64-none-elf-nm' + ('.exe' if os.name == 'nt' else '')
    out = subprocess.run([nm, '-C', '-n', '--defined-only', elf], capture_output=True, text=True, errors='replace').stdout
    addrs, names = [], []
    anchor = None
    for line in out.split('\n'):
        parts = line.split(' ', 2)
        if len(parts) < 3 or parts[1] not in 'tTwW':
            continue
        a = int(parts[0], 16)
        if parts[2] == 'prof_anchor':
            anchor = a
        addrs.append(a)
        names.append(parts[2])
    return addrs, names, anchor


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('log')
    ap.add_argument('elf')
    ap.add_argument('--last', type=int, default=3)
    ap.add_argument('--top', type=int, default=30)
    args = ap.parse_args()
    addrs, names, anchor = symbols(args.elf)
    if anchor is None:
        raise SystemExit('no prof_anchor in the .elf: a build without prof_switch.cpp?')
    reports = collections.defaultdict(list)
    for line in open(args.log, encoding='utf-8', errors='replace'):
        m = re.search(r'\[prof\] (\S+) (places|callers), (\d+) samples \((\d+) missed\), anchor [0-9a-f]+:(.*)', line)
        if m:
            reports[(m.group(1), m.group(2))].append((int(m.group(3)), m.group(5)))
    for (thread, kind), reps in sorted(reports.items()):
        reps = reps[-args.last:]
        total = sum(r[0] for r in reps)
        by_fn = collections.Counter()
        for _, body in reps:
            for item in body.split():
                off, n = item.split(':')
                d = int(off, 16)
                a = anchor + (d - (1 << 64) if d >= 1 << 63 else d)  # (before the anchor: a u64 that went round)
                i = bisect.bisect_right(addrs, a) - 1
                by_fn[names[i] if i >= 0 else '?'] += int(n)
        print(f'== {thread} {kind}: {total} samples in the last {len(reps)} reports (the top 40 places of each)')
        for fn, n in by_fn.most_common(args.top):
            print(f'  {100.0 * n / max(1, total):5.1f}%  {fn[:150]}')


main()
