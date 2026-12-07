"""The console's SD card, reached three ways with the same calls: the card itself in this PC (a drive or folder), FTP (ftpd, or the
Homebrew Menu's own FTP), or Toronja Transfer (TCP 28302: the Toronja Transfer app on the console, or a game built here with
"transfer = 1" in switch.txt; port/switch/transfer_switch.cpp has the protocol). The fastest is the card in the PC, then Toronja
Transfer (one TCP stream, CRC-checked), then FTP.

    link = open_link('I:')                     a card or a folder laid out as one
    link = open_link('ftp://192.168.1.20:5000')
    link = open_link('ttx://192.168.1.20')
    link.put(local_file, '/3ds-nx/cache/x/shaders.bin', progress)   link.get(remote, local_file)   link.exists(remote)
    link.copy_tree(local_folder, '/')         every file under a folder, to the same places on the card
Paths on the card start with '/' (its root)."""
import ftplib
import os
import shutil
import socket
import struct
import zlib

TTX_PORT = 28302


class CardLink:
    """the card in this PC, or any folder laid out as one"""

    def __init__(self, root):
        self.root = os.path.abspath(root + os.sep if len(root) == 2 and root[1] == ':' else root)
        self.name = self.root

    def _p(self, remote):
        return os.path.join(self.root, remote.lstrip('/').replace('/', os.sep))

    def exists(self, remote):
        return os.path.exists(self._p(remote))

    def put(self, local, remote, progress=None):
        dst = self._p(remote)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + '.part'
        size, done = os.path.getsize(local), 0
        with open(local, 'rb') as i, open(tmp, 'wb') as o:
            while True:
                b = i.read(4 << 20)
                if not b:
                    break
                o.write(b)
                done += len(b)
                if progress:
                    progress(done, size)
        os.replace(tmp, dst)  # (a card pulled out halfway keeps the file it had)

    def get(self, remote, local):
        shutil.copy2(self._p(remote), local)

    def close(self):
        pass


class FtpLink:
    def __init__(self, host):
        h, _, port = host.partition(':')
        self.ftp = ftplib.FTP()
        self.ftp.connect(h, int(port or 5000), timeout=30)
        self.ftp.login()
        self.name = f'ftp://{host}'

    def exists(self, remote):
        d, n = os.path.split(remote)
        try:
            return n in [os.path.basename(x) for x in self.ftp.nlst(d or '/')]
        except ftplib.all_errors:
            return False

    def _mkdirs(self, d):
        path = ''
        for part in [p for p in d.split('/') if p]:
            path += '/' + part
            try:
                self.ftp.mkd(path)
            except ftplib.all_errors:
                pass

    def put(self, local, remote, progress=None):
        self._mkdirs(os.path.dirname(remote))
        size, done = os.path.getsize(local), [0]

        def cb(b):
            done[0] += len(b)
            if progress:
                progress(done[0], size)
        with open(local, 'rb') as f:
            self.ftp.storbinary('STOR ' + remote, f, 1 << 16, cb)

    def get(self, remote, local):
        with open(local, 'wb') as f:
            self.ftp.retrbinary('RETR ' + remote, f.write)

    def close(self):
        try:
            self.ftp.quit()
        except ftplib.all_errors:
            pass


class TtxLink:
    """Toronja Transfer: "TTX1", u8 op, u16 path length, path; a reply's first byte 0 for success (else u16 length and a message)"""

    def __init__(self, host):
        h, _, port = host.partition(':')
        self.addr = (h, int(port or TTX_PORT))
        self.s = socket.create_connection(self.addr, timeout=30)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.name = f'ttx://{host}'

    def _take(self, n):
        b = bytearray()
        while len(b) < n:
            c = self.s.recv(min(n - len(b), 1 << 20))
            if not c:
                raise ConnectionError('Toronja Transfer: the console closed the connection')
            b += c
        return bytes(b)

    def _status(self):
        if self._take(1)[0]:
            n = struct.unpack('<H', self._take(2))[0]
            raise OSError('Toronja Transfer: ' + self._take(n).decode(errors='replace'))

    def _ask(self, op, path, extra=b''):
        p = path.encode()
        self.s.sendall(b'TTX1' + struct.pack('<BH', op, len(p)) + p + extra)

    def exists(self, remote):
        try:
            self._ask(5, remote)  # HASH: an error when there's no such file
            self._status()
            self._take(12)
            return True
        except OSError:
            return False

    def put(self, local, remote, progress=None):
        d = os.path.dirname(remote)
        if d and d != '/':
            self._ask(6, d)
            try:
                self._status()
            except OSError:
                pass
        size, crc, done = os.path.getsize(local), 0, 0
        self._ask(2, remote, struct.pack('<Q', size))
        self._status()
        with open(local, 'rb') as f:
            while True:
                b = f.read(1 << 20)
                if not b:
                    break
                self.s.sendall(b)
                crc = zlib.crc32(b, crc)
                done += len(b)
                if progress:
                    progress(done, size)
        self._status()
        if struct.unpack('<I', self._take(4))[0] != crc:
            raise OSError(f'Toronja Transfer: {remote} arrived damaged (CRC differs)')

    def get(self, remote, local):
        self._ask(3, remote)
        self._status()
        size = struct.unpack('<Q', self._take(8))[0]
        crc = 0
        with open(local, 'wb') as f:
            left = size
            while left:
                b = self._take(min(left, 1 << 20))
                f.write(b)
                crc = zlib.crc32(b, crc)
                left -= len(b)
        if struct.unpack('<I', self._take(4))[0] != crc:
            raise OSError(f'Toronja Transfer: {remote} came back damaged (CRC differs)')

    def version(self):
        """the app's version from PING, as a tuple ((1, 2, 0)); (0,) if it doesn't say"""
        if not hasattr(self, '_version'):
            self._ask(0, '')
            self._status()
            self._take(16)
            n = struct.unpack('<H', self._take(2))[0]
            words = self._take(n).decode(errors='replace').split()
            nums = next((w for w in words if w[:1].isdigit()), '0')
            self._version = tuple(int(x) for x in nums.split('.') if x.isdigit()) or (0,)
        return self._version

    def has_ops(self):
        """RENAME, RMTREE, STAT, COPY, GETAT: Toronja Transfer 1.2.0 and later (an older one hangs up on them)"""
        return self.version() >= (1, 2)

    def _with_path(self, op, path, other):
        o = other.encode()
        self._ask(op, path, struct.pack('<H', len(o)) + o)
        self._status()

    def rename(self, src, dst):
        self._with_path(7, src, dst)

    def rmtree(self, path):
        self._ask(8, path)
        self._status()
        return struct.unpack('<I', self._take(4))[0]

    def stat(self, path):
        """(kind: 0 none, 1 file, 2 folder; size; mtime)"""
        self._ask(9, path)
        self._status()
        return struct.unpack('<BQQ', self._take(17))

    def copy(self, src, dst):
        self._with_path(10, src, dst)
        return struct.unpack('<Q', self._take(8))[0]

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


def open_link(where):
    """'ftp://host[:port]', 'ttx://host[:port]', or a drive/folder"""
    if where.startswith('ftp://'):
        return FtpLink(where[6:].rstrip('/'))
    if where.startswith('ttx://'):
        return TtxLink(where[6:].rstrip('/'))
    return CardLink(where)


def copy_tree(link, folder, remote_root='/', progress=None, skip_same=True):
    """every file under `folder` to the same place under remote_root. skip_same: on a card, a file of the same size and no older
    stays (the game's romfs is gigabytes). progress(file, done, size)"""
    for base, _dirs, files in os.walk(folder):
        for f in sorted(files):
            local = os.path.join(base, f)
            rel = os.path.relpath(local, folder).replace(os.sep, '/')
            remote = remote_root.rstrip('/') + '/' + rel
            if skip_same and isinstance(link, CardLink):
                dst = link._p(remote)
                if os.path.exists(dst) and os.path.getsize(dst) == os.path.getsize(local) and os.path.getmtime(dst) >= os.path.getmtime(local):
                    continue
            link.put(local, remote, (lambda d, s, rel=rel: progress(rel, d, s)) if progress else None)
