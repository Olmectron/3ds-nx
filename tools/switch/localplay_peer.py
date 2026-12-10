"""A stand-in console for testing local play (runtime/services/uds.cpp) with one real console, in its "Same network" mode.

  python localplay_peer.py listen                 print the rooms hosted on this network (and save each advert to room_<game>.bin)
  python localplay_peer.py join                   join the first room found as a second player, and print what the game sends
  python localplay_peer.py host room_<game>.bin [next.bin]   host a copy of a saved room under another name, and print who joins and what they send

It speaks uds.cpp's datagrams and nothing of any game's own: it can show that a room is found, joined and talked to, not play in it.
It also plays uds.cpp's Download Play part (a game that gathers its players that way): joining, it answers the host's states and goes
on to the room the game makes next; hosting a saved Download Play room, it takes the console through accepted, distributed and done,
then closes that room and (with a second saved room) hosts the next.
"""
import socket
import struct
import sys
import time

PORT = 28310
MAGIC = b'UDS\x01'
JOIN, NODES, REJECT, DATA, LEAVE, CLOSE, PING, DLPSTATE, DLPHAVE = range(1, 10)
NAMES = {JOIN: 'JOIN', NODES: 'NODES', REJECT: 'REJECT', DATA: 'DATA', LEAVE: 'LEAVE', CLOSE: 'CLOSE', PING: 'PING', DLPSTATE: 'DLPSTATE', DLPHAVE: 'DLPHAVE'}


def sock():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.bind(('0.0.0.0', PORT))
    s.settimeout(0.05)
    return s


def node_info(seed, name, node=0):
    return struct.pack('<Q', seed) + name.encode('utf-16-le')[:20].ljust(20, b'\0') + bytes(4) + struct.pack('<H', node) + bytes(6)


def describe(advert):
    net = advert[4:4 + 0x40]
    app = net[0x3F]
    players = []
    at = 4 + 0x40 + app
    for _ in range(advert[1]):
        players.append((advert[at] + 1, advert[at + 9:at + 29].decode('utf-16-le', 'replace').rstrip('\0')))
        at += 29
    return ('host %s, game %08x id %u, attributes %04x, network %08x, %u of %u, %u bytes of its own; players %s'
            % (net[0:6].hex(':'), struct.unpack('>I', net[0x10:0x14])[0], net[0x14], struct.unpack('>H', net[0x16:0x18])[0],
               struct.unpack('>I', net[0x18:0x1C])[0], net[0x1C], net[0x1D], app, players))


def show(kind, addr, body):
    if kind == DATA and len(body) >= 6:
        src, dst, channel, flags = struct.unpack('<HHBB', body[:6])
        print('  DATA %s: node %u -> %04x, channel %u, flags %u, %u bytes: %s' % (addr[0], src, dst, channel, flags, len(body) - 6, body[6:38].hex()))
    elif kind != PING:
        print('  %s from %s, %u bytes' % (NAMES.get(kind, kind), addr[0], len(body)))


def listen(s, want_join):
    seen = {}
    host = None
    me = node_info(0x1122334455667789, 'Peer')
    last = 0
    joined = False
    dlp = None
    while True:
        try:
            data, addr = s.recvfrom(2048)
        except socket.timeout:
            data = None
        now = time.time()
        if host and now - last > 0.25:
            last = now
            if joined:
                s.sendto(MAGIC + bytes([PING]), host)
            else:
                net = seen[host[0]][4:4 + 0x40]
                s.sendto(MAGIC + bytes([JOIN, 1]) + net[0x10:0x15] + me, host)
        if not data:
            continue
        if data[:4] == b'UDSB':
            advert = data[8:]
            if seen.get(addr[0]) != advert:
                seen[addr[0]] = advert
                key = struct.unpack('<I', data[4:8])[0]
                print('room at %s (key %08x): %s' % (addr[0], key, describe(advert)))
                open('room_%08x.bin' % key, 'wb').write(advert)
            if want_join and not host:
                host = addr
                print('joining %s' % addr[0])
        elif data[:4] == MAGIC:
            kind, body = data[4], data[5:]
            if kind == NODES and not joined:
                joined = True
                mine, mx, total, count = struct.unpack('<HBBB', body[:5])
                print('in: node %u, %u of %u' % (mine, total, mx))
            elif kind == NODES:
                continue
            elif kind == DLPSTATE and len(body) >= 11:
                if dlp != body[:11]:
                    dlp = body[:11]
                    print('  Download Play: the host has this peer at state %u%s' % (body[0], ', passphrase %s' % body[2:11].hex() if body[1] else ''))
                s.sendto(MAGIC + bytes([DLPHAVE, body[0]]), addr)
                continue
            elif kind in (CLOSE, REJECT):
                if not host:
                    continue
                print('the host said %s' % NAMES[kind])
                if kind == REJECT or not dlp:
                    return
                print('waiting for the room the game makes next')
                host, joined, dlp = None, False, None
                seen.clear()
                continue
            show(kind, addr, body)


def host(s, path, then=None):
    advert = bytearray(open(path, 'rb').read())
    is_dlp = advert[4 + 0x40:4 + 0x44] == b'DLP1'
    steps = {}  # (Download Play) per console's address: when it joined, and the state it last said it has
    advert[4 + 3:4 + 6] = b'\xAA\xBB\xCC'  # another host than the one it was saved from
    advert[4 + 0x1C] = 1
    app = advert[4 + 0x3F]
    players = 4 + 0x40 + app
    advert = advert[:players] + bytes([0]) + node_info(0x1122334455667789, 'Peer')[:28]
    advert[1] = 1
    key = struct.unpack('>I', advert[4 + 0x10:4 + 0x14])[0]
    nodes = {0: (node_info(0x1122334455667789, 'Peer', 1), 0)}
    print('hosting: ' + describe(advert))
    last = 0
    while True:
        now = time.time()
        if now - last > 0.25:
            last = now
            for dest in ('255.255.255.255',) + tuple(a for a in sys.argv[3:] if not a.endswith('.bin')):
                try:
                    s.sendto(b'UDSB' + struct.pack('<I', key) + bytes(advert), (dest, PORT))
                except OSError:
                    pass
            for slot, (info, addr) in list(nodes.items()):
                if not addr:
                    continue
                if is_dlp:
                    # in for 6 s, "downloading" until it says so, done with a passphrase; closed once it says it has that
                    t, has = steps[addr]
                    state = 5 if now - t < 6 else 6 if has < 6 else 9
                    to = (socket.inet_ntoa(struct.pack('>I', addr)), PORT)
                    s.sendto(MAGIC + bytes([DLPSTATE, state, state == 9]) + b'PEERPASS1', to)
                    if has == 9:
                        print('the console has the passphrase: closing the Download Play room')
                        for _ in range(2):
                            s.sendto(MAGIC + bytes([CLOSE]), to)
                        if not then:
                            return
                        return host(s, then)
                body = struct.pack('<HBBB', slot + 1, advert[4 + 0x1D], len(nodes), len(nodes))
                for sl, (inf, ad) in sorted(nodes.items()):
                    body += bytes([sl]) + inf + struct.pack('<I', ad)
                s.sendto(MAGIC + bytes([NODES]) + body, (socket.inet_ntoa(struct.pack('>I', addr)), PORT))
        try:
            data, addr = s.recvfrom(2048)
        except socket.timeout:
            continue
        if data[:4] != MAGIC:
            continue
        kind, body = data[4], data[5:]
        ip = struct.unpack('>I', socket.inet_aton(addr[0]))[0]
        if kind == JOIN and not any(a == ip for _, a in nodes.values()):
            slot = len(nodes)
            info = bytearray(body[6:46])
            info[0x20:0x22] = struct.pack('<H', slot + 1)
            nodes[slot] = (bytes(info), ip)
            steps[ip] = (time.time(), 0)
            print('node %u joined from %s: %s' % (slot + 1, addr[0], info[8:28].decode('utf-16-le', 'replace').rstrip('\0')))
        elif kind == LEAVE:
            for slot, (_, a) in list(nodes.items()):
                if a == ip:
                    del nodes[slot]
                    print('node %u left' % (slot + 1))
        elif kind == DLPHAVE and ip in steps and body:
            if steps[ip][1] != body[0]:
                print('  Download Play: the console says it is at state %u' % body[0])
            steps[ip] = (steps[ip][0], body[0])
        elif kind != JOIN:
            show(kind, addr, body)


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ('listen', 'join', 'host') or (sys.argv[1] == 'host' and len(sys.argv) < 3):
        sys.exit(__doc__)
    s = sock()
    try:
        if sys.argv[1] == 'host':
            host(s, sys.argv[2], next((a for a in sys.argv[3:] if a.endswith('.bin')), None))
        else:
            listen(s, sys.argv[1] == 'join')
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
