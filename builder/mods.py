"""Mods in Luma3DS's layout, applied to a game's unpacked folder before it's recompiled, so a mod's code is recompiled with the game's.

A mod is a folder, a .zip, a .7z or a .rar holding luma/titles/<title id>/ (or just that folder's contents) with any of:
  romfs/        files that replace or add to the game's RomFS, as Luma's LayeredFS does (names match without regard to case, as on the SD card)
  code.bin      the whole code, decompressed; or code.ips / code.bps, a patch to it
  exheader.bin  the extended header, for a mod that changes the code's layout
Luma's plugins (luma/plugins/<id>/*.3gx, how CTGP-7 runs) patch the game in memory while it plays, which recompiled code never reads: refused.
Several mods go on in the order given, each over the last."""
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile
import zlib

import dumps

CODE = ('code.bin', 'code.ips', 'code.bps')
TID = re.compile(r'^[0-9a-f]{16}$')
ARCHIVES = ('.7z', '.rar')  # read with libarchive's tar (Windows 10's own tar.exe, or bsdtar)
TEXTURE = re.compile(r'^(tex1_.*\.png|pack\.json)$')  # a Citra/Azahar texture pack's files


class ModError(Exception):
    pass


def archive_tool():
    """a tar that reads .7z and .rar (libarchive's): Windows' own, else bsdtar"""
    if os.name == 'nt':
        t = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'tar.exe')
        if os.path.isfile(t):
            return t
    t = shutil.which('bsdtar')
    if t:
        return t
    raise ModError('Reading a .7z or .rar needs tar.exe (Windows 10 and later have it) or bsdtar: extract it to a folder and choose that.')


def names_in(path):
    """(the files in a mod: names with '/', an open ZipFile or None, the tar that reads it or None) for a folder, .zip, .7z or .rar"""
    if os.path.isdir(path):
        return [os.path.relpath(os.path.join(d, f), path).replace('\\', '/') for d, _, fs in os.walk(path) for f in fs], None, None
    if zipfile.is_zipfile(path):
        z = zipfile.ZipFile(path)
        return [n for n in z.namelist() if not n.endswith('/')], z, None
    if path.lower().endswith(ARCHIVES):
        arc = archive_tool()
        r = subprocess.run([arc, '-tf', path], capture_output=True, text=True, encoding='utf-8', errors='replace')
        if r.returncode:
            raise ModError(f'{os.path.basename(path)} could not be read: {(r.stderr or "").strip()[:200]}')
        return [n.strip().replace('\\', '/') for n in r.stdout.splitlines() if n.strip() and not n.strip().endswith('/')], None, arc
    raise ModError(f'{os.path.basename(path)} isn\'t a mod: choose its folder, or its .zip, .7z or .rar.')


def probe(path):
    """what a mod is before its game is known: {'tids': title ids (16 hex, lower) its folders name, 'textures': its texture pack's
    file count, 'built': whether it has parts that are built in (code, exheader, romfs)}"""
    names, z, _arc = names_in(path)
    if z:
        z.close()
    tids, tex, built = set(), 0, False
    for n in names:
        parts = n.split('/')
        low = [x.lower() for x in parts]
        tids.update(x for x in low[:-1] if TID.match(x))
        if TEXTURE.match(low[-1]):
            tex += 1
        elif low[-1] in CODE + ('exheader.bin',) or 'romfs' in low[:-1]:
            built = True
    return {'tids': sorted(tids), 'textures': tex, 'built': built}


class Mod:
    """The files of one mod for one game: name -> how to open it, names relative to its title folder.

    Built in (recompiled with the game): romfs, code, exheader. A mod with several versions of its code patch side by side (one folder
    for each version of the game, as some ship) is narrowed to the one made for the game's code by pick(), which apply() calls.
    Put on the card instead (they work there without a rebuild): a texture pack in Citra's layout (load/textures/<title id>/, tex1_*.png
    and pack.json), in `textures` (path in the pack -> member) for card_files() to place under 3ds-nx/textures/<title id>/."""
    def __init__(self, path, title_id):
        self.path, self.tmp = path, None
        names, self.zip, self.arc = names_in(path)
        self.title_id = title_id
        tid = '%016x' % title_id
        # a texture pack: the files under this game's <title id> folder, or under pack.json's folder
        self.textures = {}
        tex = [n for n in names if TEXTURE.match(n.rsplit('/', 1)[-1].lower())]
        other_tex = set()
        for n in tex:
            parts = n.split('/')
            low = [x.lower() for x in parts]
            ids = [i for i, x in enumerate(low[:-1]) if TID.match(x)]
            if ids:
                if low[ids[-1]] != tid:
                    other_tex.add(low[ids[-1]].upper())
                    continue
                root = '/'.join(parts[:ids[-1] + 1])
            else:
                packs = [m.rsplit('/', 1)[0] if '/' in m else '' for m in tex if m.lower().endswith('pack.json')]
                root = min((r for r in packs if n.startswith(r + '/' if r else '')), key=len, default='/'.join(parts[:-1]))
            self.textures[n[len(root) + 1:] if root else n] = n
        rest = [n for n in names if not TEXTURE.match(n.rsplit('/', 1)[-1].lower())]
        # what is built in: luma/titles/<title id>/, or a folder holding its contents (code.*, exheader.bin, romfs/)
        roots = {p.lower(): p for n in rest for p in self._prefixes(n) if TID.match(p.lower().rsplit('/', 1)[-1])}
        if roots:
            mine = [v for k, v in roots.items() if k.rsplit('/', 1)[-1] == tid]
            if not mine and not self.textures:
                others = sorted({r.rsplit('/', 1)[-1].upper() for r in roots} | other_tex)
                raise ModError(f'This mod is for {", ".join(others)}, not this game ({tid.upper()}): it may be for another region or edition.')
            rest = [n for n in rest if any(n.startswith(m + '/') for m in mine)]
        found = set()
        for n in rest:
            parts = n.split('/')
            low = [x.lower() for x in parts]
            if low[-1] in CODE + ('exheader.bin',):
                found.add('/'.join(parts[:-1]))
            if 'romfs' in low[:-1]:
                found.add('/'.join(parts[:low.index('romfs')]))
        # several roots, none inside another: versions of the same mod (v100/, v110/...); else the shallowest is the mod
        tops = sorted(found, key=len)
        if tops and not any(b.startswith(a + '/') or not a for i, a in enumerate(tops) for b in tops[i + 1:]) and len(tops) > 1:
            self.variants = tops
        else:
            self.variants = tops[:1]
        if not self.variants and not self.textures:
            if any(n.lower().endswith('.3gx') for n in names):
                raise ModError('This mod is a Luma plugin (.3gx). Plugins change the game in memory while it runs, which a recompiled game '
                               'never reads, so it can\'t be built in.')
            if other_tex:
                raise ModError(f'This texture pack is for {", ".join(sorted(other_tex))}, not this game ({tid.upper()}).')
            raise ModError('No mod files in there: a mod has a romfs folder, code.bin, code.ips or code.bps (luma/titles/<title id>/), '
                           'or a texture pack\'s tex1_*.png files.')
        self.names = rest
        self.use(self.variants[0] if self.variants else None)

    def use(self, root):
        """the built-in part from one of the mod's versions (root: its folder in the mod; None: none)"""
        self.root = root
        if root is None:
            self.files, self.romfs, self.code, self.exheader = {}, {}, None, None
            return
        prefix = (root + '/') if root else ''
        self.files = {n[len(prefix):]: n for n in self.names if n.startswith(prefix)}
        self.romfs = {k[len('romfs/'):]: v for k, v in self.files.items() if k.lower().startswith('romfs/')}
        self.code = next((v for k, v in self.files.items() if k.lower() in CODE), None)  # member names, as open() takes them
        self.exheader = next((v for k, v in self.files.items() if k.lower() == 'exheader.bin'), None)

    def pick(self, code):
        """of several versions, the one made for this code (a code.bps says which code it patches; a folder named for Citra is
        the emulator's copy). Returns its folder."""
        if len(self.variants) < 2:
            return self.root
        fits = []
        for v in self.variants:
            self.use(v)
            if self.code and self.code.lower().endswith('.bps'):
                if struct.unpack('<I', self.read(self.code)[-12:-8])[0] == zlib.crc32(code):
                    fits.append(v)
        if not fits:
            self.use(self.variants[0])
            raise ModError(f'{os.path.basename(self.path)} has {len(self.variants)} versions ({", ".join(self.variants[:6])}) and none is '
                           'a code.bps made for this game\'s code: choose the folder of the one for your version of the game.')
        best = min(fits, key=lambda v: ('citra' in v.lower(), len(v)))
        self.use(best)
        return best

    def card_files(self):
        """[(member, path on the card)]: what goes to the card, not into the build"""
        return [(m, f'3ds-nx/textures/{self.title_id:016X}/{rel}') for rel, m in sorted(self.textures.items())]

    def kinds(self):
        """what the mod holds, in words: ([built in], [to the card])"""
        built = ([f'RomFS: {len(self.romfs)} files'] if self.romfs else []) + ([self.code.rsplit('/', 1)[-1]] if self.code else []) + \
                (['exheader'] if self.exheader else [])
        if len(self.variants) > 1:
            built.append(f'{len(self.variants)} versions, the one for the game\'s code is chosen')
        card = [f'texture pack: {len(self.textures)} files -> 3ds-nx/textures/{self.title_id:016X}'] if self.textures else []
        return built, card

    @staticmethod
    def _prefixes(name):
        parts = name.split('/')[:-1]
        return ['/'.join(parts[:i + 1]) for i in range(len(parts))]

    def close(self):
        if self.zip:
            self.zip.close()
        if self.tmp:
            shutil.rmtree(self.tmp, ignore_errors=True)
            self.tmp = None

    def _local(self, name):
        if self.arc and not self.tmp:  # a .7z or .rar: unpacked once, the first time a file is read
            self.tmp = tempfile.mkdtemp(prefix='3ds-nx-mod-')
            r = subprocess.run([self.arc, '-xf', self.path, '-C', self.tmp], capture_output=True, text=True, errors='replace')
            if r.returncode:
                raise ModError(f'{os.path.basename(self.path)} could not be unpacked: {(r.stderr or "").strip()[:200]}')
        return os.path.join(self.tmp if self.arc else self.path, name)

    def open(self, name):
        return self.zip.open(name) if self.zip else open(self._local(name), 'rb')

    def size(self, name):
        return self.zip.getinfo(name).file_size if self.zip else os.path.getsize(self._local(name))

    def read(self, name):
        with self.open(name) as f:
            return f.read()

    def changes_code(self):
        """code, or CRO modules (the code most of some games is in): either way the code finders must look again"""
        return bool(self.code or self.exheader or any(n.lower().endswith(('.cro', '.crs')) for n in self.romfs))


def code_ranges(code, base, lo, hi):
    """ARM code a patch added in [lo, hi) (where the data code set grew): [(addr, size)]. A 256-byte piece is code when at least 40%
    of its non-zero words are unconditional ARM instructions (data - pointers, small numbers, text, tables - almost never starts with
    0xE); pieces up to 1 KB apart are one run (literal pools and branch tables sit among the code); a run ends at its last return or
    unconditional branch. Thumb code isn't found this way."""
    def ends(w):  # bx lr; pop {..., pc}; ldr pc, [sp], #4; b
        return w == 0xE12FFF1E or w & 0xFFFF8000 == 0xE8BD8000 or w == 0xE49DF004 or w & 0xFF000000 == 0xEA000000
    word = lambda x: struct.unpack_from('<I', code, x - base)[0] if x - base + 4 <= len(code) else 0
    pieces = []
    for a in range(lo & ~0xFF, hi, 0x100):
        nz = [w for w in (word(x) for x in range(max(a, lo), min(a + 0x100, hi), 4)) if w]
        if len(nz) >= 8 and sum(1 for w in nz if w >> 28 == 0xE) >= 0.4 * len(nz):
            pieces.append(max(a, lo))
    runs = []
    for a in pieces:
        if runs and a - runs[-1][1] <= 0x400:
            runs[-1][1] = min(a + 0x100, hi)
        else:
            runs.append([a, min(a + 0x100, hi)])
    out = []
    for s, e in runs:
        xs = range(s, min(e + 0x100, hi), 4)
        first = next((x for x in xs if word(x)), None)
        last = max((x for x in xs if ends(word(x))), default=None)
        if first is not None and last is not None and last >= first:
            out.append((first, last + 4 - first))
    return out


# ---------------------------------------------------------------- code patches
def apply_ips(data, patch):
    """IPS, and IPS32 (4-byte offsets)"""
    wide = patch[:5] == b'IPS32'
    if not (wide or patch[:5] == b'PATCH'):
        raise ModError('code.ips isn\'t an IPS patch.')
    out, at, w = bytearray(data), 5, 4 if wide else 3
    end = b'EEOF' if wide else b'EOF'
    while patch[at:at + len(end)] != end:
        if at + w + 2 > len(patch):
            raise ModError('code.ips ends early.')
        off = int.from_bytes(patch[at:at + w], 'big')
        size = int.from_bytes(patch[at + w:at + w + 2], 'big')
        at += w + 2
        if size:
            chunk = patch[at:at + size]
            at += size
        else:  # a run of one byte
            n = int.from_bytes(patch[at:at + 2], 'big')
            chunk = patch[at + 2:at + 3] * n
            at += 3
        if off + len(chunk) > len(out):
            out.extend(bytes(off + len(chunk) - len(out)))
        out[off:off + len(chunk)] = chunk
    return bytes(out)


def apply_bps(data, patch):
    """BPS (beat), checked against its source's CRC so a patch for another version of the game says so"""
    if patch[:4] != b'BPS1':
        raise ModError('code.bps isn\'t a BPS patch.')
    src_crc, dst_crc, own_crc = struct.unpack('<III', patch[-12:])
    if zlib.crc32(patch[:-4]) != own_crc:
        raise ModError('code.bps is damaged (its checksum is wrong).')
    if zlib.crc32(data) != src_crc:
        raise ModError('code.bps was made for a different version of this game\'s code (an update, or another region).')
    at = 4

    def num():
        nonlocal at
        v, shift = 0, 1
        while True:
            b = patch[at]
            at += 1
            v += (b & 0x7F) * shift
            if b & 0x80:
                return v
            shift <<= 7
            v += shift

    num()
    out = bytearray(num())
    meta = num()  # (not at += num(): that reads at before num() moves it)
    at += meta
    o = src_rel = dst_rel = 0
    while at < len(patch) - 12:
        d = num()
        kind, n = d & 3, (d >> 2) + 1
        if kind == 0:  # source read
            out[o:o + n] = data[o:o + n]
        elif kind == 1:  # target read
            out[o:o + n] = patch[at:at + n]
            at += n
        else:
            r = num()
            delta = (-1 if r & 1 else 1) * (r >> 1)
            if kind == 2:  # source copy
                src_rel += delta
                out[o:o + n] = data[src_rel:src_rel + n]
                src_rel += n
            else:  # target copy, which can overlap what it writes
                dst_rel += delta
                for i in range(n):
                    out[o + i] = out[dst_rel + i]
                dst_rel += n
        o += n
    if zlib.crc32(out) != dst_crc:
        raise ModError('code.bps didn\'t produce the code it should have.')
    return bytes(out)


# ---------------------------------------------------------------- RomFS (level 3: header, hash tables, directory and file entries, data)
class Dir:
    def __init__(self, name):
        self.name, self.dirs, self.files = name, [], []  # files: [name, (romfs offset, size) or a Mod file to read]

    def child(self, name, create=False):
        for d in self.dirs:
            if d.name.lower() == name.lower():
                return d
        if create:
            self.dirs.append(Dir(name))
            return self.dirs[-1]
        return None


def read_romfs(f):
    """the tree of a level 3 image, file data left where it is"""
    f.seek(0)
    h = struct.unpack('<10I', f.read(0x28))
    f.seek(h[3])
    dm = f.read(h[4])
    f.seek(h[7])
    fm = f.read(h[8])
    u = lambda b, o: struct.unpack_from('<I', b, o)[0]
    name = lambda b, o, n: b[o:o + n].decode('utf-16-le')

    def walk(off, node):
        c = u(dm, off + 12)
        while c != 0xFFFFFFFF:
            fo, fs = struct.unpack_from('<QQ', fm, c + 8)
            node.files.append([name(fm, c + 32, u(fm, c + 28)), (h[9] + fo, fs)])
            c = u(fm, c + 4)
        c = u(dm, off + 8)
        while c != 0xFFFFFFFF:
            node.dirs.append(walk(c, Dir(name(dm, c + 24, u(dm, c + 20)))))
            c = u(dm, c + 4)
        return node
    return walk(0, Dir(''))


def find_file(root, path):
    """[name, source] for a path, matched without regard to case, or None"""
    *dirs, leaf = path.split('/')
    node = root
    for d in dirs:
        node = node.child(d)
        if node is None:
            return None
    return next((e for e in node.files if e[0].lower() == leaf.lower()), None)


def add_file(root, path, source):
    *dirs, leaf = path.split('/')
    node = root
    for d in dirs:
        node = node.child(d, create=True)
    node.files.append([leaf, source])


def buckets(n):
    if n < 3:
        return 3
    if n < 19:
        return n | 1
    while any(n % p == 0 for p in (2, 3, 5, 7, 11, 13, 17)):
        n += 1
    return n


def name_hash(parent, name):
    h = parent ^ 123456789
    for c in struct.unpack(f'<{len(name)}H', name.encode('utf-16-le')):
        h = ((h >> 5) | (h << 27)) & 0xFFFFFFFF
        h ^= c
    return h


def write_romfs(root, src, out, mod_files=None):
    """root's tree as a level 3 image in out (a path); a source is (offset, size) in src, or ('mod', mod, name)"""
    # Nintendo's order, so an image with nothing changed comes out byte for byte the same: a directory's children together, then each child's
    # in turn; files depth first, each directory's together
    dirs, files, kids = [(root, 0)], [], [[]]  # (node, parent index); (entry, parent dir index); each directory's child directories

    def place_children(i):
        for d in dirs[i][0].dirs:
            dirs.append((d, i))
            kids.append([])
            kids[i].append(len(dirs) - 1)
        for k in kids[i]:
            place_children(k)

    def place_files(i):
        files.extend((e, i) for e in dirs[i][0].files)
        for k in kids[i]:
            place_files(k)
    place_children(0)
    place_files(0)
    al4 = lambda n: (n + 3) & ~3
    doff, at = [], 0
    for node, _ in dirs:
        doff.append(at)
        at += 0x18 + al4(len(node.name) * 2)
    dmeta_len = at
    foff, at = [], 0
    for e, _ in files:
        foff.append(at)
        at += 0x20 + al4(len(e[0]) * 2)
    fmeta_len = at
    sizes = []
    for e, _ in files:
        s = e[1]
        sizes.append(s[1] if s[0] != 'mod' else s[1].size(s[2]))
    data_rel, at = [], 0
    for n in sizes:
        at = (at + 15) & ~15
        data_rel.append(at)
        at += n
    nd, nf = buckets(len(dirs)), buckets(len(files))
    dh, fh = [0xFFFFFFFF] * nd, [0xFFFFFFFF] * nf
    dmeta, fmeta = bytearray(dmeta_len), bytearray(fmeta_len)
    first_dir = {i: k[0] for i, k in enumerate(kids) if k}
    nxt_dir = {a: b for k in kids for a, b in zip(k, k[1:])}
    first_file = {}
    for j, (_, p) in enumerate(files):
        first_file.setdefault(p, j)
    for j, (node, p) in enumerate(dirs):
        b = name_hash(doff[p], node.name) % nd
        sib = nxt_dir.get(j)
        fd, ff = first_dir.get(j), first_file.get(j)
        nm = node.name.encode('utf-16-le')
        struct.pack_into('<6I', dmeta, doff[j], doff[p], doff[sib] if sib is not None else 0xFFFFFFFF, doff[fd] if fd is not None else 0xFFFFFFFF,
                         foff[ff] if ff is not None else 0xFFFFFFFF, dh[b], len(nm))
        dmeta[doff[j] + 0x18:doff[j] + 0x18 + len(nm)] = nm
        dh[b] = doff[j]
    for j, (e, p) in enumerate(files):
        b = name_hash(doff[p], e[0]) % nf
        sib = j + 1 if j + 1 < len(files) and files[j + 1][1] == p else None
        nm = e[0].encode('utf-16-le')
        struct.pack_into('<IIQQII', fmeta, foff[j], doff[p], foff[sib] if sib is not None else 0xFFFFFFFF, data_rel[j], sizes[j], fh[b], len(nm))
        fmeta[foff[j] + 0x20:foff[j] + 0x20 + len(nm)] = nm
        fh[b] = foff[j]
    dh_off = 0x28
    dm_off = dh_off + nd * 4
    fh_off = dm_off + dmeta_len
    fm_off = fh_off + nf * 4
    data_off = (fm_off + fmeta_len + 15) & ~15
    tmp = out + '.part'
    with open(tmp, 'wb') as o:
        o.write(struct.pack('<10I', 0x28, dh_off, nd * 4, dm_off, dmeta_len, fh_off, nf * 4, fm_off, fmeta_len, data_off))
        o.write(struct.pack(f'<{nd}I', *dh) + dmeta + struct.pack(f'<{nf}I', *fh) + fmeta)
        for j, (e, _) in enumerate(files):
            o.write(bytes(data_off + data_rel[j] - o.tell()))
            s = e[1]
            if s[0] == 'mod':
                with s[1].open(s[2]) as i:
                    shutil.copyfileobj(i, o, 8 << 20)
            else:
                src.seek(s[0])
                left = s[1]
                while left:
                    chunk = src.read(min(8 << 20, left))
                    if not chunk:
                        raise ModError('The game\'s RomFS ended early.')
                    o.write(chunk)
                    left -= len(chunk)
    os.replace(tmp, out)



# ---------------------------------------------------------------- putting mods into a game's folder
def apply(mods, game_dir, log=print):
    """Every mod over the game's unpacked files, in order. A file an update has goes into the update's RomFS, which the game reads first."""
    code_path = os.path.join(game_dir, 'code.bin')
    ex_path = os.path.join(game_dir, 'exheader.bin')
    replaced = {}
    # what goes to the card rather than into the build (texture packs): <game>/card/, laid out on the card by build_switch.py
    card = os.path.join(game_dir, 'card')
    shutil.rmtree(card, ignore_errors=True)
    for mod in mods:
        for member, dest in mod.card_files():
            out = os.path.join(card, *dest.split('/'))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with mod.open(member) as src, open(out, 'wb') as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
        if mod.textures:
            log(f'mod {os.path.basename(mod.path)}: texture pack, {len(mod.textures)} files for the card (3ds-nx/textures/{mod.title_id:016X})')
    old_data = None
    if os.path.exists(os.path.join(game_dir, 'info.json')):
        old_data = json.load(open(os.path.join(game_dir, 'info.json')))['data']
    for mod in mods:
        if len(mod.variants) > 1:
            v = mod.pick(open(code_path, 'rb').read())
            log(f'mod {os.path.basename(mod.path)}: its version in {v} is the one for this code')
        if mod.exheader:
            ex = bytearray(open(ex_path, 'rb').read())
            new = mod.read(mod.exheader)
            if len(new) not in (0x400, 0x800):
                raise ModError(f'{os.path.basename(mod.path)}: exheader.bin should be 1 or 2 KB, not {len(new)} bytes.')
            # only its code set info (the layout of text, rodata and data): the rest - program id, save data id, the kernel's
            # rights - stays the game's, as a mod made from another region's copy would otherwise make this one another title
            ex[0x10:0x40] = new[0x10:0x40]
            open(ex_path, 'wb').write(ex)
        if mod.code:
            code = open(code_path, 'rb').read()
            patch = mod.read(mod.code)
            kind = mod.code.rsplit('/', 1)[-1].lower()
            code = patch if kind == 'code.bin' else apply_ips(code, patch) if kind == 'code.ips' else apply_bps(code, patch)
            open(code_path, 'wb').write(code)
            log(f'mod {os.path.basename(mod.path)}: {kind} applied')
        for name, member in mod.romfs.items():
            replaced[name.lower()] = (name, mod, member)
    if mods and any(m.code for m in mods):
        # a mod made for emulators (load/mods/<title id>/exefs/code.ips) may write its own code past the data, into the bss, which
        # an emulator loads the patched code over; the console's version of such a mod has an exheader whose data takes in that bss
        # instead. The same done here: the bss the code reaches becomes data, so the code is loaded and recompiled (the code
        # mod's later versions for game Z1, 2026-12-08)
        ex = bytearray(open(ex_path, 'rb').read())
        text_pages, ro_pages = struct.unpack_from('<I', ex, 0x14)[0], struct.unpack_from('<I', ex, 0x24)[0]
        data_size, bss = struct.unpack_from('<I', ex, 0x38)[0], struct.unpack_from('<I', ex, 0x3C)[0]
        code_len = os.path.getsize(code_path)
        start = (text_pages + ro_pages) * 0x1000
        if bss and code_len > start + data_size:
            whole = data_size + bss
            if code_len > start + whole:
                raise ModError('The modded code is longer than its data and bss: the mod may need its own exheader.bin, or it\'s for '
                               'another version.')
            struct.pack_into('<III', ex, 0x34, (whole + 0xFFF) // 0x1000, whole, 0)
            open(ex_path, 'wb').write(ex)
            log(f'mods: the code reaches into the bss ({code_len - start - data_size} bytes past the data): the bss loaded as data')
    if mods and (any(m.code or m.exheader for m in mods)):
        ex = open(ex_path, 'rb').read()
        info = dumps.program_info(ex)
        code = open(code_path, 'rb').read()
        need = (info['text']['pages'] + info['rodata']['pages']) * 0x1000 + info['data']['size']
        # a mod whose exheader turns the bss into data (its own code goes there) patches only what it writes: the rest of the data
        # segment was the bss, zeros, as the console's loader leaves it past the end of the patched code
        if (info['text']['pages'] + info['rodata']['pages']) * 0x1000 <= len(code) < need and any(m.exheader for m in mods):
            log(f'mods: the data segment past the patched code is zeros ({need - len(code)} bytes, what was the bss)')
            code += bytes(need - len(code))
            open(code_path, 'wb').write(code)
        if len(code) < need:
            raise ModError('The modded code is shorter than its header says: the mod may need its own exheader.bin, or it\'s for another version.')
        # code a patch put where the data grew (it runs from there): recompiled too (3dsrecomp's image.py, "extra_texts")
        if old_data and info['data']['size'] > old_data['size']:
            d0 = info['data']['addr']
            found = code_ranges(code, info['text']['addr'], d0 + old_data['size'], d0 + info['data']['size'])
            if found:
                info['extra_texts'] = [{'addr': a, 'size': n} for a, n in found]
                log('mods: code added in the data segment, recompiled with the game: ' +
                    ', '.join(f'{a:08x}..{a + n:08x}' for a, n in found))
        json.dump(info, open(os.path.join(game_dir, 'info.json'), 'w'), indent=1)
    if not replaced:
        return 0
    images = [p for p in (os.path.join(game_dir, 'update_romfs.bin'), os.path.join(game_dir, 'romfs.bin')) if os.path.exists(p)]
    if not images:
        raise ModError('This game has no RomFS for the mod\'s files to go in.')
    trees = []
    for p in images:
        with open(p, 'rb') as f:
            trees.append(read_romfs(f))
    touched = set()
    for key, (name, mod, member) in replaced.items():
        for i, tree in enumerate(trees):
            e = find_file(tree, name)
            if e:
                e[1] = ('mod', mod, member)
                touched.add(i)
                break
        else:  # a new file: the base RomFS gets it
            add_file(trees[-1], name, ('mod', mod, member))
            touched.add(len(trees) - 1)
    for i in touched:
        with open(images[i], 'rb') as src:
            write_romfs(trees[i], src, images[i] + '.new')
        os.replace(images[i] + '.new', images[i])
    log(f'mods: {len(replaced)} RomFS files')
    return len(replaced)
