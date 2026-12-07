"""Files put on the SD card (or on a folder laid out as one) only when what they hold changed.

A build wrote its NROs and the game's shader pack onto the card every time: 27 to 98 seconds a game (the largest one's two NROs are
200 MB each) for files that were, most builds, the ones already there. Reading the card back to compare would cost as much as
writing it, so this PC keeps a note of what it put where: the file's hash, and the size and date the card then showed for it. A
file is left alone when the card still shows that size and date (to within two seconds: cards round dates) and the hash is the
one to be written. Anything else (another card
in the drive, a file changed or deleted there by other means, the note lost with the temporary folder it is in) is written again.

    copy(src, dst)     as shutil.copy2; returns True if it wrote
    write(dst, data)   the same for bytes in memory
"""
import hashlib
import json
import os
import shutil
import tempfile

NOTES = os.path.join(os.environ.get('THREEDS_NX_TOOLS') or os.path.join(tempfile.gettempdir(), '3ds-nx-tools'), 'card_files.json')
_notes = None


def _load():
    global _notes
    if _notes is None:
        try:
            with open(NOTES, encoding='utf-8') as f:
                _notes = json.load(f)
        except (OSError, ValueError):
            _notes = {}
    return _notes


def _save():
    os.makedirs(os.path.dirname(NOTES), exist_ok=True)
    tmp = NOTES + '.new'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(_notes, f)
    os.replace(tmp, NOTES)


def _key(dst):
    """the place, and which volume it is on (a drive letter is whatever card is in it)"""
    dst = os.path.abspath(dst)
    try:
        volume = os.stat(os.path.dirname(dst)).st_dev
    except OSError:
        volume = 0
    return '%s|%d' % (dst.replace('\\', '/').lower(), volume)


def _there(dst, digest):
    """whether dst is known to hold the bytes with this hash"""
    try:
        st = os.stat(dst)
    except OSError:
        return False
    was = _load().get(_key(dst))
    # (the date to within a card's own rounding: FAT keeps even seconds, and Windows may show the exact one until the card is taken out)
    return bool(was) and was[0] == st.st_size and abs(was[1] - st.st_mtime_ns) <= 2_000_000_000 and was[2] == digest


def _note(dst, digest):
    """dst's date becomes an even second, which every file system keeps as it is, and the note is of what the card then shows"""
    t = os.stat(dst).st_mtime_ns // 2_000_000_000 * 2_000_000_000
    os.utime(dst, ns=(t, t))
    st = os.stat(dst)
    _load()[_key(dst)] = [st.st_size, st.st_mtime_ns, digest]
    _save()


def copy(src, dst):
    h = hashlib.sha1()
    with open(src, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    digest = h.hexdigest()
    if _there(dst, digest):
        return False
    shutil.copy2(src, dst)
    _note(dst, digest)
    return True


def write(dst, data):
    """Written beside and renamed over the old one: a card pulled out halfway keeps the file it had."""
    digest = hashlib.sha1(data).hexdigest()
    if _there(dst, digest):
        return False
    with open(dst + '.new', 'wb') as f:
        f.write(data)
    os.replace(dst + '.new', dst)
    _note(dst, digest)
    return True
