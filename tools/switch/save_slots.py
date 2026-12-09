"""The games' save slots on the console's card, over any of console_link's connections (the card in this PC, FTP, Toronja Transfer).

A game's saves are in /3ds-nx/saves/<title id>/ (runtime services/fs.cpp's save_root): slot 1 there itself (every save made before
slots), slots 2 to 9 in its slot<n>/ folders. A slot's save is its savedata/ (with savedata.format) and extdata/; the rest of the
folder (settings.ini, log.txt, backups/, the other slots) is never touched here. A slot has a save when its savedata/ has something
in it or it has an extdata/ (the same rule as the screen before the game: port/switch/frontend_switch.cpp's slots_used).

    python save_slots.py list I:
    python save_slots.py backup I: <tid> <slot> <folder>      the slot's save into <folder>/<game> - slot <n> - <date>/
    python save_slots.py restore I: <tid> <slot> <folder>     a backup's save into the slot (only an empty slot, unless --replace)
    python save_slots.py copy I: <tid> <from> <to>            (only into an empty slot, unless --replace)
    python save_slots.py delete I: <tid> <slot> --yes
Where it says I:, also ftp://host:port or ttx://host:port. --replace and delete first back the slot's save up into
<backups>/<game> - slot <n> - <date> (before replace)/ (default backups: %USERPROFILE%/3ds-nx saves)."""
import ftplib
import json
import os
import re
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import console_link  # noqa: E402

SAVES = '/3ds-nx/saves'
GAMES = '/3ds-nx/games'
PARTS = ('savedata', 'savedata.format', 'extdata')
SLOTS = range(1, 10)
INFO = 'save-slot.json'  # a backup folder's note: the game, its title id, the slot, when


def default_backups():
    return os.path.join(os.path.expanduser('~'), '3ds-nx saves')


def slot_dir(tid, n):
    return f'{SAVES}/{tid}' + ('' if n == 1 else f'/slot{n}')


def list_dir(link, path):
    import gui_core
    return gui_core.list_dir(link, path)


def files_under(link, path):
    """[remote file] under a folder on the card, every level"""
    out = []
    for name, is_dir in list_dir(link, path):
        p = f'{path}/{name}'
        if is_dir:
            out += files_under(link, p)
        else:
            out.append(p)
    return out


def remove(link, path):
    """a file, or a folder with everything in it, on the card"""
    if isinstance(link, console_link.CardLink):
        p = link._p(path)
        if os.path.isdir(p):
            shutil.rmtree(p)
        elif os.path.exists(p):
            os.remove(p)
        return
    if isinstance(link, console_link.TtxLink):
        if not link.has_ops():
            raise RuntimeError('Toronja Transfer 1.2.0 or later is needed to delete on the console (update it, or use the card or FTP)')
        link.rmtree(path)
        return
    # FTP: the files, then the folders, deepest first
    entries = list_dir(link, path)
    try:
        link.ftp.delete(path)  # (a file)
        return
    except ftplib.all_errors:
        pass
    for name, is_dir in entries:
        remove(link, f'{path}/{name}')
    link.ftp.rmd(path)


def game_names(link):
    """{title id: the game's name}, from the games on the card (/3ds-nx/games/<name>/: exheader.bin's program id, exefs/icon.bin's
    title); a folder that can't be read gives its own name"""
    import gui_core
    out = {}
    tmp = tempfile.mkdtemp(prefix='3ds-nx-saves-')
    try:
        for folder, is_dir in list_dir(link, GAMES):
            if not is_dir:
                continue
            try:
                ex = os.path.join(tmp, 'exheader.bin')
                link.get(f'{GAMES}/{folder}/exheader.bin', ex)
                with open(ex, 'rb') as f:
                    f.seek(0x200)
                    tid = f'{int.from_bytes(f.read(8), "little"):016x}'
            except Exception:
                continue
            name = folder
            try:
                icon = os.path.join(tmp, 'icon.bin')
                link.get(f'{GAMES}/{folder}/exefs/icon.bin', icon)
                with open(icon, 'rb') as f:
                    name = gui_core.smdh_names(f.read())[0] or folder
            except Exception:
                pass
            out[tid] = name
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def slots_of(link, tid):
    """{slot: True when it has a save} for slots 1 to 9"""
    root = f'{SAVES}/{tid}'
    top = dict(list_dir(link, root))
    out = {}
    for n in SLOTS:
        if n == 1:
            names = top
        elif top.get(f'slot{n}'):
            names = dict(list_dir(link, f'{root}/slot{n}'))
        else:
            out[n] = False
            continue
        d = slot_dir(tid, n)
        out[n] = bool(names.get('extdata')) or (bool(names.get('savedata')) and bool(list_dir(link, f'{d}/savedata')))
    return out


def games(link):
    """[{tid, name, slots: {n: bool}}] for every game with a saves folder on the card, by name"""
    names = game_names(link)
    out = []
    for tid, is_dir in list_dir(link, SAVES):
        if is_dir and re.fullmatch(r'[0-9a-f]{16}', tid.lower()):
            tid = tid.lower()
            out.append({'tid': tid, 'name': names.get(tid, tid), 'slots': slots_of(link, tid)})
    return sorted(out, key=lambda g: g['name'].lower())


def safe_name(text):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', text).strip(' .') or 'save'


def backup(link, tid, n, dest_root, name=None, note='', progress=None):
    """the slot's save into a new folder under dest_root: '<name> - slot <n> - <date>[ (<note>)]'. Its path; None if the slot has none"""
    d = slot_dir(tid, n)
    top = dict(list_dir(link, d))
    parts = [p for p in PARTS if p in top]
    if not parts:
        return None
    stamp = time.strftime('%Y-%m-%d %H.%M.%S')
    folder = os.path.join(dest_root, safe_name(f'{name or tid} - slot {n} - {stamp}' + (f' ({note})' if note else '')))
    os.makedirs(folder, exist_ok=True)
    files = []
    for p in parts:
        files += files_under(link, f'{d}/{p}') if top[p] else [f'{d}/{p}']
    for i, remote in enumerate(files):
        local = os.path.join(folder, *remote[len(d) + 1:].split('/'))
        os.makedirs(os.path.dirname(local), exist_ok=True)
        if progress:
            progress(remote[len(d) + 1:], i, len(files))
        link.get(remote, local)
    for p in parts:  # (an empty savedata/ or extdata/ is part of the save too)
        if top[p]:
            os.makedirs(os.path.join(folder, p), exist_ok=True)
    with open(os.path.join(folder, INFO), 'w', encoding='utf-8', newline='') as f:
        json.dump({'game': name or tid, 'title_id': tid, 'slot': n, 'date': stamp, 'files': len(files)}, f, indent=1)
    return folder


def backup_info(folder):
    """a backup folder's note ({} if it has none), and whether it holds a save at all"""
    info = {}
    try:
        with open(os.path.join(folder, INFO), encoding='utf-8') as f:
            info = json.load(f)
    except (OSError, ValueError):
        pass
    return info, any(os.path.exists(os.path.join(folder, p)) for p in PARTS)


def clear(link, tid, n):
    """the slot's save gone (savedata/, savedata.format, extdata/); the rest of its folder stays"""
    d = slot_dir(tid, n)
    top = dict(list_dir(link, d))
    for p in PARTS:
        if p in top:
            remove(link, f'{d}/{p}')


def put_folder(link, folder, tid, n, progress=None):
    """a backup folder's save onto the slot (its savedata/, savedata.format, extdata/ only)"""
    d = slot_dir(tid, n)
    files = []
    for p in PARTS:
        lp = os.path.join(folder, p)
        if os.path.isfile(lp):
            files.append((lp, f'{d}/{p}'))
        elif os.path.isdir(lp):
            for base, _dirs, names in os.walk(lp):
                for f in sorted(names):
                    local = os.path.join(base, f)
                    files.append((local, f'{d}/' + os.path.relpath(local, folder).replace(os.sep, '/')))
    for i, (local, remote) in enumerate(files):
        if progress:
            progress(remote[len(d) + 1:], i, len(files))
        link.put(local, remote)
    # empty folders: a card or FTP makes them by a file's path only; the game makes its savedata/ again if it needs it
    if isinstance(link, console_link.CardLink):
        for p in ('savedata', 'extdata'):
            if os.path.isdir(os.path.join(folder, p)):
                os.makedirs(link._p(f'{d}/{p}'), exist_ok=True)
    return len(files)


def restore(link, tid, n, folder, replace=False, backups=None, name=None, progress=None):
    """a backup folder's save into the slot. A slot that has one is replaced only with replace=True, and is backed up first (the
    path of that backup is returned, else None)"""
    info, ok = backup_info(folder)
    if not ok:
        raise RuntimeError(f'{folder} holds no save (savedata/ or extdata/)')
    had = slots_of(link, tid).get(n)
    kept = None
    if had:
        if not replace:
            raise RuntimeError(f'slot {n} has a save: replace it on purpose (it is backed up first)')
        kept = backup(link, tid, n, backups or default_backups(), name, 'before replace', progress)
    clear(link, tid, n)
    put_folder(link, folder, tid, n, progress)
    return kept


def copy(link, tid, a, b, replace=False, backups=None, name=None, progress=None):
    """slot a's save into slot b (through a folder on this PC); b's own, if any, backed up first. That backup's path, else None"""
    tmp = tempfile.mkdtemp(prefix='3ds-nx-slot-')
    try:
        src = backup(link, tid, a, tmp, name, progress=progress)
        if not src:
            raise RuntimeError(f'slot {a} has no save')
        return restore(link, tid, b, src, replace, backups, name, progress)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def delete(link, tid, n, backups=None, name=None, progress=None):
    """the slot's save deleted, after a backup on this PC (its path)"""
    kept = backup(link, tid, n, backups or default_backups(), name, 'before delete', progress)
    clear(link, tid, n)
    return kept


def main(argv):
    if len(argv) < 2 or argv[0] not in ('list', 'backup', 'restore', 'copy', 'delete'):
        print(__doc__)
        return 2
    replace = '--replace' in argv
    yes = '--yes' in argv
    argv = [a for a in argv if not a.startswith('--')]
    cmd, link = argv[0], console_link.open_link(argv[1])
    say = lambda f, i, n: print(f'  {i + 1}/{n} {f}')  # noqa: E731
    try:
        if cmd == 'list':
            for g in games(link):
                marks = ' '.join(str(n) if has else '.' for n, has in sorted(g['slots'].items()))
                print(f'{g["tid"]}  {marks}  {g["name"]}')
            return 0
        tid = argv[2].lower()
        names = game_names(link)
        name = names.get(tid, tid)
        if cmd == 'backup':
            print(backup(link, tid, int(argv[3]), argv[4], name, progress=say) or 'that slot has no save')
        elif cmd == 'restore':
            kept = restore(link, tid, int(argv[3]), argv[4], replace, name=name, progress=say)
            print('restored' + (f'; the slot\'s old save is in {kept}' if kept else ''))
        elif cmd == 'copy':
            kept = copy(link, tid, int(argv[3]), int(argv[4]), replace, name=name, progress=say)
            print('copied' + (f'; the slot\'s old save is in {kept}' if kept else ''))
        elif cmd == 'delete':
            if not yes:
                print('add --yes to delete (the save is backed up on this PC first)')
                return 2
            print(f'deleted; backed up in {delete(link, tid, int(argv[3]), name=name, progress=say)}')
        return 0
    finally:
        link.close()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
