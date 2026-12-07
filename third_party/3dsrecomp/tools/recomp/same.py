"""Checks that the recompiler still writes the same C: the test for any change to it that isn't meant to change the output.

    python -m tools.recomp.same <generated folder> <gamedir> [gen.py's other arguments]

Runs gen.py with those arguments but writes nothing: each file it would write is hashed as it goes, and the hashes are compared with
the files of <generated folder>, a folder an earlier full run made with the same arguments (--extra, --abi, --safe-range, and
RECOMP_CRO_BASE in the environment, as the build passes them). The folder is only read, so a game's C is never at risk, and nothing
is left on the disk. Prints the time taken and the files that differ; the exit code is 0 when there are none.

When the functions themselves differ, it says which, before anything else: then the folder was made from other entry lists or by
another recompiler, and the C files that differ follow from that (a function that is no longer an entry becomes the end of the one
before it, and every file after it starts somewhere else). Such a folder is no reference: make one with the recompiler as it was
before the change, from the same inputs, and compare with that.

A folder made when every code file began with #include "guest.h" (before each had its own prototypes: gen.py's code_head) counts
as the same when each file's functions are the same text, from its first function on; it says how many files that was.

The same C means every game behaves as before, whatever was changed. Run it with --jobs 1 and with the default, and with two values
of PYTHONHASHSEED: the output must not depend on the number of processes or on the order sets and dicts happen to iterate in.
"""
import builtins
import hashlib
import io
import locale
import os
import re
import sys
import time

FIRST = re.compile(r'^void [ft]_[0-9a-f]{8}\(CPU \*c, u32 entry\) \{', re.M)
OLD_HEAD = '#include "guest.h"\n'


def functions_of(text):
    """a code file's text from its first function on (what comes before is its include and prototypes)"""
    m = FIRST.search(text)
    return text[m.start():] if m else text


class Hashed(io.StringIO):
    """a text file opened for writing whose bytes go to a hash instead of the disk"""

    def __init__(self, name, book, texts):
        super().__init__(newline='')
        self.name, self.book, self.texts = name, book, texts
        # (the list of functions is kept: it explains a difference; a code file until it is closed, for its functions' own hash)
        self.kept = [] if name == 'funcs.txt' or name.startswith('code_') else None
        self.hash = hashlib.sha256()
        self.encoding_ = locale.getencoding() if hasattr(locale, 'getencoding') else locale.getpreferredencoding(False)

    def write(self, s):
        self.hash.update(s.encode(self.encoding_))
        if self.kept is not None:
            self.kept.append(s)
        return len(s)

    def close(self):
        self.book[self.name] = self.hash.hexdigest()
        if self.name == 'funcs.txt':
            self.texts[self.name] = ''.join(self.kept)
        elif self.kept is not None:
            self.texts[self.name] = hashlib.sha256(functions_of(''.join(self.kept)).encode(self.encoding_)).hexdigest()
        super().close()


def addresses(text):
    """the addresses of a list of functions (funcs.txt, pointed.txt, an entry list: one a line, hexadecimal, # starts a comment)"""
    found = set()
    for line in text.splitlines():
        line = line.split('#')[0].strip()
        if line:
            found.add(int(line, 16))
    return found


def some(found):
    return ' '.join('%x' % a for a in sorted(found)[:8]) + (' ...' if len(found) > 8 else '')


def functions_differ(made, now, entry_lists):
    """lines saying how the functions made now differ from the folder's, and what that points to"""
    def read(name):
        path = os.path.join(made, name)
        if not os.path.isfile(path):
            return set()
        with open(path) as f:
            return addresses(f.read())
    then = read('funcs.txt')
    gone, new = then - now, now - then
    if not (gone or new):
        return []
    lines = ['  the functions are not the same: %d in the folder, %d now' % (len(then), len(now))]
    if gone:
        lines.append('    %d of the folder are not made now: %s' % (len(gone), some(gone)))
    if new:
        lines.append('    %d made now are not in the folder: %s' % (len(new), some(new)))
    listed = set()
    for path in entry_lists:
        if os.path.isfile(path):
            with open(path) as f:
                listed |= addresses(f.read())
    asked = gone & read('pointed.txt') - listed
    if asked:
        lines.append('    %d of those not made now were reached by address when the folder was made (they are in its pointed.txt) and no'
                     ' entry list given now has them%s' % (len(asked), ': most likely the entry lists have changed since' if asked == gone else ''))
    lines.append('    so the folder was made from other inputs or by another recompiler, and the files below differ for that reason')
    return lines


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    made = os.path.abspath(sys.argv[1])
    out = os.path.join(made, '.same')  # where gen.py is told to write: never created
    book, texts = {}, {}
    entry_lists = [b for a, b in zip(sys.argv[3:], sys.argv[4:]) if a == '--extra'] + [a[8:] for a in sys.argv[3:] if a.startswith('--extra=')]
    plain = builtins.open, os.makedirs, os.listdir

    def inside(path):
        return os.path.dirname(os.path.abspath(path)) == out

    def open_(file, mode='r', *a, **k):
        if isinstance(file, str) and 'w' in mode and inside(file):
            return Hashed(os.path.basename(file), book, texts)
        return plain[0](file, mode, *a, **k)

    builtins.open = open_
    os.makedirs = lambda path, *a, **k: None if os.path.abspath(path) == out else plain[1](path, *a, **k)
    os.listdir = lambda path='.': [] if os.path.abspath(path) == out else plain[2](path)
    from . import gen
    sys.argv = ['tools.recomp.gen', sys.argv[2], out] + sys.argv[3:]
    t = time.perf_counter()
    try:
        gen.main()
    finally:
        builtins.open, os.makedirs, os.listdir = plain
    took = time.perf_counter() - t
    have = {}
    older = []  # files of the folder that begin with guest.h and hold the same functions as now
    encoding = locale.getencoding() if hasattr(locale, 'getencoding') else locale.getpreferredencoding(False)
    for name in sorted(os.listdir(made)):
        with open(os.path.join(made, name), 'rb') as f:
            data = f.read().replace(b'\r\n', b'\n')  # (a run without tools/win/gen_lf.py wrote CRLF)
        have[name] = hashlib.sha256(data).hexdigest()
        if name.startswith('code_') and book.get(name, have[name]) != have[name] and data.startswith(OLD_HEAD.encode()):
            if hashlib.sha256(functions_of(data.decode(encoding)).encode(encoding)).hexdigest() == texts.get(name):
                older.append(name)
                have[name] = book[name]
    differ = sorted(n for n in book if n in have and book[n] != have[n])
    missing = sorted(n for n in book if n not in have)
    extra = sorted(n for n in have if n not in book)
    print('%d files in %.1f s: %s' % (len(book), took, 'the same as in ' + made if not (differ or missing or extra) else 'NOT the same'))
    if older:
        print('  (%d code files of the folder begin with guest.h, as they did before each had its own prototypes: their functions are '
              'the same text)' % len(older))
    if 'funcs.txt' in differ:
        print('\n'.join(functions_differ(made, addresses(texts['funcs.txt']), entry_lists)))
    for what, names in (('differ', differ), ('are not in the folder', missing), ('are only in the folder', extra)):
        if names:
            print('  %d %s: %s%s' % (len(names), what, ' '.join(names[:10]), ' ...' if len(names) > 10 else ''))
    sys.exit(1 if differ or missing or extra else 0)


if __name__ == '__main__':
    main()
