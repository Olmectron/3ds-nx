"""Texture packs on the console's card, for the window's «Texturas» section.

The packs sent from the PC wait in /3ds-nx-mods/<TITLE ID>/<pack name>/; the one turned on for a game is /3ds-nx/textures/<TITLE ID>/,
the folder the games read (Citra's layout, with pack.json at its top: one pack per game, as in Citra). Turning a pack on moves its folder
there with a .3dsnx-pack file naming it, so turning it off moves it back under its name (a pack put there by hand comes back as
"pack-anterior"). Every link of console_link works: the card in this PC or a folder laid out as one (renames), FTP (RNFR/RNTO), and
Toronja Transfer, whose protocol has no rename: there a move is a copy through this PC, file by file, and a delete.

Texture packs need no rebuild. A mod that changes the game's code (code.bin/ips/bps, exheader) is built in when the port is made
(builder/mods.py): probe() tells the window which kind a mod is."""
import ftplib
import os
import re
import shutil
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), 'builder'))
import console_link  # noqa: E402
import mods  # noqa: E402

MODS = '/3ds-nx-mods'
TEX = '/3ds-nx/textures'
MARK = '.3dsnx-pack'
TID = re.compile(r'^[0-9a-fA-F]{16}$')
BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def pack_name(text):
    """a pack's name as a folder name on a FAT card"""
    n = BAD.sub('-', text).strip(' .')
    return n[:64] or 'pack'


def default_name(path):
    base = os.path.basename(os.path.normpath(path))
    for ext in ('.zip', '.7z', '.rar'):
        if base.lower().endswith(ext):
            base = base[:-len(ext)]
    return pack_name(base)


def probe(path):
    """{'tids', 'textures', 'built'} (builder/mods.py probe), or raises mods.ModError"""
    return mods.probe(path)


# ---------------------------------------------------------------- what every link can do
def listing(link, path):
    import gui_core
    return gui_core.list_dir(link, path)


def tr(en, es):
    """a message in the window's language (gui_core.LANG)"""
    import gui_core
    return gui_core.tr(en, es)


def files_under(link, path):
    """every file under a folder on the card, as paths relative to it"""
    out = []
    for name, is_dir in listing(link, path):
        if is_dir:
            out += [name + '/' + r for r in files_under(link, path + '/' + name)]
        else:
            out.append(name)
    return out


def is_dir(link, path):
    parent, name = path.rsplit('/', 1)
    return any(n.lower() == name.lower() and d for n, d in listing(link, parent or '/'))


def mkdirs(link, path):
    if isinstance(link, console_link.CardLink):
        os.makedirs(link._p(path), exist_ok=True)
    elif isinstance(link, console_link.FtpLink):
        link._mkdirs(path)
    else:
        link._ask(6, path)
        try:
            link._status()
        except OSError:
            pass


def delete(link, path, folder=False):
    """a file, or an empty folder"""
    if isinstance(link, console_link.CardLink):
        (os.rmdir if folder else os.remove)(link._p(path))
    elif isinstance(link, console_link.FtpLink):
        (link.ftp.rmd if folder else link.ftp.delete)(path)
    else:
        link._ask(4, path)
        link._status()


def delete_tree(link, path):
    if isinstance(link, console_link.CardLink):
        shutil.rmtree(link._p(path), ignore_errors=True)
        return
    if isinstance(link, console_link.TtxLink) and link.has_ops():
        try:
            link.rmtree(path)
        except OSError:
            pass
        return
    for name, d in listing(link, path):
        if d:
            delete_tree(link, path + '/' + name)
        else:
            delete(link, path + '/' + name)
    try:
        delete(link, path, folder=True)
    except ftplib.all_errors:
        pass


def read_text(link, path):
    fd, tmp = tempfile.mkstemp(prefix='3ds-nx-')
    os.close(fd)
    try:
        link.get(path, tmp)
        with open(tmp, encoding='utf-8', errors='replace') as f:
            return f.read().strip()
    except ftplib.all_errors:
        return None
    finally:
        os.remove(tmp)


def write_text(link, path, text):
    fd, tmp = tempfile.mkstemp(prefix='3ds-nx-')
    with os.fdopen(fd, 'w', encoding='utf-8', newline='') as f:
        f.write(text + '\n')
    try:
        link.put(tmp, path)
    finally:
        os.remove(tmp)


def move(link, src, dst, log=print, progress=None):
    """a folder to a new place on the same card (dst must not exist yet)"""
    mkdirs(link, dst.rsplit('/', 1)[0] or '/')
    if isinstance(link, console_link.CardLink):
        os.rename(link._p(src), link._p(dst))
        return
    if isinstance(link, console_link.FtpLink):
        link.ftp.rename(src, dst)
        return
    if link.has_ops():  # Toronja Transfer 1.2.0 and later
        link.rename(src, dst)
        return
    files = files_under(link, src)  # an older Toronja Transfer: no rename, so a copy through this PC
    log(tr(f'This Toronja Transfer can not move folders (1.2.0 can): copying {len(files)} files through this PC.',
           f'Este Toronja Transfer no puede mover carpetas (1.2.0 sí): se copian {len(files)} archivos a través de esta PC.'))
    tmp_dir = tempfile.mkdtemp(prefix='3ds-nx-move-')
    try:
        for k, rel in enumerate(files):
            local = os.path.join(tmp_dir, 'f')
            link.get(src + '/' + rel, local)
            link.put(local, dst + '/' + rel)
            if progress:
                progress(k + 1, len(files))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    delete_tree(link, src)


# ---------------------------------------------------------------- packs
def state(link):
    """{TITLE ID (16 hex, upper): {'stored': [pack names waiting in /3ds-nx-mods], 'active': the name of the one turned on, '' for one
    put there by hand, None for none}}"""
    out = {}
    for tid, d in listing(link, MODS):
        if d and TID.match(tid):
            packs = [n for n, dd in listing(link, f'{MODS}/{tid}') if dd]
            if packs:
                out.setdefault(tid.upper(), {'stored': [], 'active': None})['stored'] = sorted(packs, key=str.lower)
    for tid, d in listing(link, TEX):
        if d and TID.match(tid):
            names = [n for n, _ in listing(link, f'{TEX}/{tid}')]
            if not names:
                continue
            active = read_text(link, f'{TEX}/{tid}/{MARK}') if MARK in names else ''
            out.setdefault(tid.upper(), {'stored': [], 'active': None})['active'] = active or ''
    return out


def card_tid(link, root, tid):
    """the folder's own spelling of a title id under root, or the upper-case one"""
    for n, d in listing(link, root):
        if d and n.upper() == tid:
            return f'{root}/{n}'
    return f'{root}/{tid}'


def send(link, mod_path, tid, name, log=print, progress=None):
    """a texture pack from this PC to /3ds-nx-mods/<TITLE ID>/<name>/ (a pack of that name there is replaced)"""
    tid = tid.upper()
    m = mods.Mod(mod_path, int(tid, 16))
    try:
        if not m.textures:
            raise mods.ModError(tr('That mod has no textures for this game.', 'No hay texturas para este juego en ese mod.'))
        dst = f'{MODS}/{tid}/{name}'
        if is_dir(link, dst):
            log(tr(f'A pack "{name}" was there already: replacing it.', f'Ya había un pack «{name}»: se reemplaza.'))
            delete_tree(link, dst)
        files = sorted(m.textures.items())
        total = sum(m.size(member) for _, member in files) or 1
        done = 0
        tmp_dir = tempfile.mkdtemp(prefix='3ds-nx-pack-')
        try:
            for rel, member in files:
                if os.path.isdir(mod_path) and not m.arc:
                    local = os.path.join(mod_path, member)
                else:
                    local = os.path.join(tmp_dir, 'f')
                    with m.open(member) as i, open(local, 'wb') as o:
                        shutil.copyfileobj(i, o, 4 << 20)
                size = os.path.getsize(local)
                link.put(local, f'{dst}/{rel}', (lambda d, _t, base=done: progress(base + d, total)) if progress else None)
                done += size
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        log(tr(f'{len(files)} files in {dst}', f'{len(files)} archivos en {dst}'))
        return len(files)
    finally:
        m.close()


def deactivate(link, tid, log=print, progress=None):
    """the game's pack back to /3ds-nx-mods under its name; nothing if it has none"""
    tid = tid.upper()
    src = card_tid(link, TEX, tid)
    names = [n for n, _ in listing(link, src)]
    if not names:
        return None
    name = (read_text(link, f'{src}/{MARK}') if MARK in names else '') or 'pack-anterior'
    name = pack_name(name)
    taken = {n.lower() for n, d in listing(link, f'{MODS}/{tid}') if d}
    base, k = name, 2
    while name.lower() in taken:
        name, k = f'{base}-{k}', k + 1
    if MARK in names:
        delete(link, f'{src}/{MARK}')
    move(link, src, f'{MODS}/{tid}/{name}', log, progress)
    log(tr(f'Turned off: "{name}" is now in {MODS}/{tid}', f'Desactivado: «{name}» quedó en {MODS}/{tid}'))
    return name


def activate(link, tid, name, log=print, progress=None):
    """a waiting pack on for its game (the one it had goes back to /3ds-nx-mods)"""
    tid = tid.upper()
    deactivate(link, tid, log, progress)
    src = f'{MODS}/{tid}/{name}'
    dst = card_tid(link, TEX, tid)
    if is_dir(link, dst):  # an empty folder left there
        try:
            delete(link, dst, folder=True)
        except ftplib.all_errors:
            pass
    move(link, src, dst, log, progress)
    write_text(link, f'{dst}/{MARK}', name)
    log(tr(f'Turned on: "{name}" in {dst}', f'Activado: «{name}» en {dst}'))


def remove(link, tid, name):
    delete_tree(link, f'{MODS}/{tid.upper()}/{name}')
