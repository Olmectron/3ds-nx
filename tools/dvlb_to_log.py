#!/usr/bin/env python3
"""Every vertex program in a game's data, so no scene needs a test run to have reached it first.

Walks code.bin and the whole romfs (and the update's, when there is one), inside LZ10, LZ11, Yaz0, LzS and zlib streams and whatever they hold, for shader binaries (DVLB), and writes them as shader log records, which the shader
generator reads like any other log: one for each vertex program and each one that can draw an outline. Which output each register feeds comes from the program's own table, as a game
sets it up. With --lists and the shader generator's path, the programs a game loads with GPU command lists kept in its files go in too (Game Freak's model files: the generator
finds them, tools/shadergen_lists.cpp). dvlb_to_log.py <game dir> [--check] [--lists <shadergen>]. Output: <game dir>/shader_logs/dvlb.bin. --check only compares with what runs
have logged, and writes nothing.
"""
import bisect
import glob
import mmap
import os
import re
import struct
import subprocess
import sys
import tempfile
import zlib

OUTLINE_SLOT = 0x80
SEMANTICS = {0: (0, 1, 2, 3), 1: (4, 5, 6, 7), 2: (8, 9, 10, 11), 3: (12, 13), 4: (16,), 5: (14, 15), 6: (22, 23), 8: (18, 19, 20)}
MAX_UNPACKED = 64 << 20
MAX_BINARY = 1 << 18
MAGIC = re.compile(rb'D.?V.?L.?B', re.DOTALL)


def lz(data, at):
    """An LZ10 or LZ11 stream at this place, under Nintendo's header or Level-5's (size << 3 | 1), or None if it isn't one."""
    if at < 0 or at + 8 > len(data):
        return None
    head = int.from_bytes(data[at:at + 4], 'little')
    if head & 7 == 1 and (head >> 3) >= 4:  # Level-5's first: 0x11 fits both, and a real LZ11 header that gets read this way fails on its size or its first copy
        out = unlz(data, at + 4, head >> 3, 0x10)
        if out is not None:
            return out
    kind = head & 255
    if kind not in (0x10, 0x11):
        return None
    size, p = head >> 8, at + 4
    if size == 0:
        size, p = int.from_bytes(data[p:p + 4], 'little'), p + 4
    return unlz(data, p, size, kind)


def unlz(data, p, size, kind):
    if not 4 <= size <= MAX_UNPACKED:
        return None
    out = bytearray()
    try:
        while len(out) < size:
            flags = data[p]
            p += 1
            for bit in range(8):
                if len(out) >= size:
                    break
                if flags & (0x80 >> bit):
                    b0 = data[p]
                    top = b0 >> 4
                    if kind == 0x10:
                        length, disp = top + 3, ((b0 & 15) << 8 | data[p + 1]) + 1
                        p += 2
                    elif top == 0:
                        length, disp = ((b0 & 15) << 4 | data[p + 1] >> 4) + 0x11, ((data[p + 1] & 15) << 8 | data[p + 2]) + 1
                        p += 3
                    elif top == 1:
                        length, disp = ((b0 & 15) << 12 | data[p + 1] << 4 | data[p + 2] >> 4) + 0x111, ((data[p + 2] & 15) << 8 | data[p + 3]) + 1
                        p += 4
                    else:
                        length, disp = top + 1, ((b0 & 15) << 8 | data[p + 1]) + 1
                        p += 2
                    if disp > len(out):
                        return None
                    for _ in range(length):
                        out.append(out[-disp])
                else:
                    out.append(data[p])
                    p += 1
    except IndexError:
        return None
    return bytes(out)


def yaz0(data):
    size = int.from_bytes(data[4:8], 'big')
    if not 4 <= size <= MAX_UNPACKED:
        return None
    out = bytearray()
    p = 16
    try:
        while len(out) < size:
            flags = data[p]
            p += 1
            for bit in range(8):
                if len(out) >= size:
                    break
                if flags & (0x80 >> bit):
                    out.append(data[p])
                    p += 1
                else:
                    b0, b1 = data[p], data[p + 1]
                    p += 2
                    disp = ((b0 & 15) << 8 | b1) + 1
                    length = b0 >> 4
                    if length == 0:
                        length = data[p] + 0x12
                        p += 1
                    else:
                        length += 2
                    if disp > len(out):
                        return None
                    for _ in range(length):
                        out.append(out[-disp])
    except IndexError:
        return None
    return bytes(out)


def lzs(data, at):
    """Grezzo's LzS: a 16-byte header (magic, a word, unpacked and packed size), then LZSS with a 4 KB window that starts zeroed, writing from 0xFEE: flag bits from
    the lowest, set for a literal; a copy is 12 bits of window position and 4 of length - 3."""
    size, packed = struct.unpack_from('<II', data, at + 8)
    if not 4 <= size <= MAX_UNPACKED:
        return None
    src = bytes(data[at + 16:at + 16 + packed])
    out = bytearray()
    p = 0
    try:
        while len(out) < size:
            flags = src[p]
            p += 1
            if flags == 0xFF and len(out) + 8 <= size:  # eight literals
                if p + 8 > len(src):
                    return None
                out += src[p:p + 8]
                p += 8
                continue
            for bit in range(8):
                if len(out) >= size:
                    break
                if flags >> bit & 1:
                    out.append(src[p])
                    p += 1
                    continue
                b0, b1 = src[p], src[p + 1]
                p += 2
                length = (b1 & 15) + 3
                s = len(out) - (((0xFEE + len(out)) - (b0 | (b1 & 0xF0) << 4)) & 0xFFF or 0x1000)
                if s >= 0 and len(out) - s >= length:
                    out += out[s:s + length]
                    continue
                for _ in range(length):  # overlapping, or reaching back into the zeroed window
                    out.append(out[s] if s >= 0 else 0)
                    s += 1
    except IndexError:
        return None
    return bytes(out)


ZLIB = re.compile(rb'\x78[\x01\x5e\x9c\xda]')  # the zlib header's first byte for a 32 KB window, and the four second bytes the levels give


def inflate(data, at, end=None):
    """(what a zlib stream here inflates to, where the stream ends), or None if it isn't one that ends cleanly, Adler-32 and all, within MAX_UNPACKED"""
    end = len(data) if end is None else min(end, len(data))
    z, out, q, step = zlib.decompressobj(), [], at, 1 << 12  # a small first bite: most places that only look like a header fail within a few bytes
    total = 0
    try:
        while not z.eof and q < end:
            n = min(end - q, step)
            part = z.decompress(data[q:q + n], MAX_UNPACKED + 1 - total)
            if z.unconsumed_tail:
                return None
            out.append(part)
            total += len(part)
            q += n
            step = 1 << 20
    except zlib.error:
        return None
    if not z.eof or total < 16:
        return None
    return b''.join(out), q - len(z.unused_data)


def zlib_streams(data, lo=0, hi=None):
    """what each zlib stream between these places inflates to, one at a time (an archive of zlib-compressed resources: its index need not be read).
    A stream's own bytes are skipped once it inflates, so only gaps between streams are searched for headers."""
    hi = len(data) if hi is None else hi
    p = lo
    while (m := ZLIB.search(data, p, hi)) is not None:
        got = inflate(data, m.start(), hi)
        if got is None:
            p = m.start() + 1
            continue
        yield got[0]
        p = got[1]


def unpacked(data, at):
    head = data[at:at + 4]
    if head == b'Yaz0':
        return yaz0(data[at:])
    if head == b'LzS\x01':
        return lzs(data, at)
    return lz(data, at)


def images(game):
    """the romfs and, when there is one, the update's romfs the game lays over it"""
    return [p for p in (f'{game}/romfs.bin', f'{game}/update_romfs.bin') if os.path.exists(p)]


def romfs_files(data):
    """Where each file is, sorted, in a romfs with no hash layers."""
    head = struct.unpack_from('<10I', data, 0)
    if head[0] != 0x28:
        return []
    fmeta, flen, base = head[7], head[8], head[9]
    files = []
    p = 0
    while p + 32 <= flen:
        off, size = struct.unpack_from('<QQ', data, fmeta + p + 8)
        nlen = struct.unpack_from('<I', data, fmeta + p + 28)[0]
        files.append((base + off, size))
        p += 32 + ((nlen + 3) & ~3)
    return sorted(files)


def plain(data):
    """Shader binaries lying as they are in this memory."""
    p = 0
    while True:
        p = data.find(b'DVLB', p)
        if p < 0:
            return
        yield data[p:p + MAX_BINARY]
        p += 4


def readable(blob):
    try:
        parse(blob)
    except (ValueError, struct.error, IndexError):
        return False
    return True


def programs(game):
    """Each shader binary in the game. The first time a compressed stream holds the magic it can't be a copy of anything, so it's there as literals, with at most one flag byte
    among them: shortcut: a stream that already had 3 of those letters in a row wouldn't show, which would need the whole romfs unpacked to rule out."""
    code = f'{game}/code.bin'
    if os.path.exists(code):
        yield from plain(open(code, 'rb').read())
    for image in images(game):
        with open(image, 'rb') as f:
            data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        yield from in_image(data)


def in_image(data):
    files = romfs_files(data)
    starts = [f[0] for f in files]
    tried = set()
    for m in MAGIC.finditer(data):
        at = m.start()
        if m.group() == b'DVLB':
            blob = data[at:at + MAX_BINARY]
            if not readable(blob):  # the start of a stream, then: its header and one flag byte come just before
                blob = lz(data, at - 5)
            if blob and readable(blob):
                yield blob
                continue
        i = bisect.bisect_right(starts, at) - 1
        if i < 0 or i in tried or at >= files[i][0] + files[i][1]:
            continue
        tried.add(i)
        inner = unpacked(data, files[i][0])
        if inner:
            yield from plain(inner)
    for off, size in files:  # and whatever zlib streams hold, unpacked again when that holds a stream the magic shows in
        for inner in zlib_streams(data, off, off + size):
            if inner.find(b'DVLB') >= 0:
                yield from plain(inner)
            elif MAGIC.search(inner):
                u = unpacked(inner, 0)
                if u:
                    yield from plain(u)


def parse(blob):
    n = struct.unpack_from('<I', blob, 4)[0]
    if not 1 <= n <= 256:
        raise ValueError('no program count')
    dvle = struct.unpack_from(f'<{n}I', blob, 8)
    dvlp = 8 + 4 * n
    if blob[dvlp:dvlp + 4] != b'DVLP':
        raise ValueError('no DVLP')
    code_at, nc, swz_at, ns = struct.unpack_from('<4I', blob, dvlp + 8)
    code = struct.unpack_from(f'<{nc}I', blob, dvlp + code_at)
    swz = [struct.unpack_from('<I', blob, dvlp + swz_at + 8 * i)[0] for i in range(ns)]
    entries = []
    for at in dvle:
        if blob[at:at + 4] != b'DVLE':
            raise ValueError('no DVLE')
        kind = blob[at + 6]
        entry = struct.unpack_from('<I', blob, at + 8)[0]
        out_at, out_n = struct.unpack_from('<II', blob, at + 40)
        outs = []
        for i in range(out_n):
            sem, reg, mask = struct.unpack_from('<HHB', blob, at + out_at + 8 * i)
            outs.append((sem, reg, mask))
        entries.append((kind, entry, outs))
    return code, swz, entries


def slots_for(outs):
    # as the game's output registers would be set from this table: each semantic's parts, from the components that register writes
    s = [-1] * 24
    for sem, reg, mask in outs:
        comps = [c for c in range(4) if mask & (1 << c)]
        for slot, c in zip(SEMANTICS.get(sem, ()), comps):
            s[slot] = reg * 4 + c
    return s


def record(entry, code, swz, b, slots):
    out = b'VS  ' + struct.pack('<III', entry, len(code), len(swz))
    out += struct.pack(f'<{len(code)}I', *code) + struct.pack(f'<{len(swz)}I', *swz)
    out += bytes(b) + bytes(16) + bytes(x & 255 for x in slots)
    return out


def vertex_records(d):
    """(entry, code, swizzles, output map) of each vertex record among a log's records"""
    p = 0
    while p + 8 <= len(d):
        if d[p:p + 4] == b'VS  ':
            entry, nc, ns = struct.unpack_from('<III', d, p + 4)
            p += 16
            code = struct.unpack_from(f'<{nc}I', d, p)
            swz = struct.unpack_from(f'<{ns}I', d, p + nc * 4)
            p += (nc + ns) * 4
            yield entry, code, swz, [x - 256 if x >= 128 else x for x in d[p + 32:p + 56]]
            p += 56
        elif d[p:p + 4] == b'GSX ':  # a vertex shader and a geometry shader (shadergen_main.cpp): its size after the tag
            p += 8 + struct.unpack_from('<I', d, p + 4)[0]
        else:
            q = p + 4 if d[p:p + 4] == b'FS  ' else p
            if q + 4 > len(d):
                break
            p = q + 4 + struct.unpack_from('<I', d, q)[0]


def logged(game):
    for path in glob.glob(f'{game}/shader_logs/*.bin'):
        name = os.path.basename(path)
        if name == 'dvlb.bin' or name.startswith('other_') or name.endswith('_fs.bin'):
            continue
        yield from vertex_records(open(path, 'rb').read())


def listed(game, shadergen):
    """The records of the vertex programs the game's files, and its update's, load with GPU command lists, as the shader generator finds them: b'' if it can't.
    (A file the update replaces is looked through all the same: a program no draw uses costs a build a little time.)"""
    images = [p for p in (f'{game}/romfs.bin', f'{game}/update_romfs.bin') if os.path.exists(p)]
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run([os.path.abspath(shadergen), '--lists', tmp + '/lists.bin', *images], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
        if r.returncode:
            print(f'command lists not looked through: {r.stdout[-200:].strip()}')
            return b''
        with open(tmp + '/lists.bin', 'rb') as f:
            return f.read()


def start_of(entry, code):
    # up to its first END: a shorter program leaves the end of the one before it in the log's copy of the shader memory
    words = code[entry:entry + 8]
    for i, w in enumerate(words):
        if w >> 26 == 0x22:
            words = words[:i + 1]
            break
    return entry, tuple(words)


def main():
    game = sys.argv[1]
    check = '--check' in sys.argv
    lists = listed(game, sys.argv[sys.argv.index('--lists') + 1]) if '--lists' in sys.argv[:-1] else b''
    out = b''
    table = {}
    done = set()
    binaries = kept = 0
    for blob in programs(game):
        try:
            code, swz, entries = parse(blob)
        except (ValueError, struct.error, IndexError):
            continue
        binaries += 1
        vs = code[:512]
        for kind, entry, outs in entries:
            if kind != 0 or entry >= len(vs):
                continue
            slots = slots_for(outs)
            key = (entry, tuple(vs), tuple(swz), tuple(slots))
            if key in done:
                continue
            done.add(key)
            kept += 1
            table.setdefault(start_of(entry, vs), slots)
            out += record(entry, vs, swz, bytes(16), slots)
            if any(sem == 9 for sem, _, _ in outs):  # an output for the geometry shader alone: this one can draw an outline
                out += record(entry, vs, swz, bytes(16), [OUTLINE_SLOT] * 24)
    loaded = 0
    for entry, code, _swz, slots in vertex_records(lists):
        loaded += 1
        table.setdefault(start_of(entry, code), slots)
    out += lists
    agree = differ = unknown = 0
    missing = set()
    for entry, code, _swz, got in logged(game):
        if got[0] == -128:
            continue
        want = table.get(start_of(entry, code))
        if want is None:
            unknown += 1
            missing.add((entry, code[entry]))
        elif want == got:
            agree += 1
        else:
            differ += 1
    print(f'{os.path.basename(game.rstrip("/"))}: {binaries} shader binaries, {kept} vertex programs, {loaded} from command lists; logged records: {agree} agree, {differ} other output map, {unknown} not found ({len(missing)} programs)')
    if not check:
        with open(f'{game}/shader_logs/dvlb.bin', 'wb') as f:
            f.write(out)
        print(f'{len(out) >> 10} KB written')


if __name__ == '__main__':
    main()
