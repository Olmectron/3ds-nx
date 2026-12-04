"""Shaders for the deko3d build (build_switch.py --backend deko3d), compiled on the PC: deko3d compiles nothing on the console.

The console looks a shader up by the hash of its text in sdmc:/3ds-nx/dksh (<v|f>_<hash>.dksh). One it doesn't find it writes there as
<v|f>_<hash>.glsl, and draws meanwhile with the uber shader (a fragment state) or shades on the CPU (a vertex program): slower, but
nothing stops. This tool compiles those texts with uam (devkitPro's switch-tools) so the next start has them.

    python tools/switch/dk_shaders.py fixed                      the shaders every game needs, into port/switch/dksh (the build ships
                                                                 them; again whenever shadergen.cpp or shader_text.h changes)
    python tools/switch/dk_shaders.py compile <folder>           every .glsl in a folder that has no .dksh yet
    python tools/switch/dk_shaders.py sync --sd I:               the card's own folder (I:/3ds-nx/dksh)
    python tools/switch/dk_shaders.py sync --ftp 192.168.1.2:5000    the same over FTP (ftpd on the console)
    python tools/switch/dk_shaders.py pack --sd I:               the card's compiled shaders into pack.bin, which the console reads
                                                                 whole at start (sync and pregen with --sd do it too)
    python tools/switch/dk_shaders.py pregen games/<game> --sd I:    shaders the game hasn't asked for yet: the states its files
                                                                 say it draws (tools/tev_to_log.py, tools/fs_variants.py), set
                                                                 in what its runs on the console have met (the card's fs_keys.bin).
                                                                 --ftp host:port instead of --sd; --max N variants (2000)
    python tools/switch/dk_shaders.py prepare games/<game> [--sd I:]   every shader the game's files show, compiled here into the
                                                                 game's own pack, 3ds-nx/cache/<title id>/shaders.bin (build_switch.py
                                                                 --backend deko3d does it): with --sd onto the card, else into a
                                                                 folder laid out as the card is, to paste onto its root
    python tools/switch/dk_shaders.py install games/<game> --sd I:     what prepare compiled, onto a card, compiling nothing

Don't hand a folder of .dksh files (or a card's pack) to others: the vertex shaders are translations of the game's own shader
programs. Each person runs prepare on their own copy of the game; what can be shared is a list of keys, which holds no game code.
"""
import argparse
import concurrent.futures
import ftplib
import glob
import io
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
DKP = (os.environ.get('DEVKITPRO') or ('C:/devkitPro' if os.name == 'nt' else '/opt/devkitpro')).replace('\\', '/')
if os.name == 'nt' and not os.path.isdir(DKP + '/tools') and os.path.isdir('C:/devkitPro'):  # (MSYS2's /opt/devkitpro, as Windows sees it)
    DKP = 'C:/devkitPro'
EXE = '.exe' if os.name == 'nt' else ''
UAM = f'{DKP}/tools/bin/uam{EXE}'
FIXED = f'{ROOT}/port/switch/dksh'
CARD = '3ds-nx/dksh'


def compile_one(glsl, dksh):
    """a .glsl to a .dksh; the stage is the name's first letter. Returns an error text, or None"""
    stage = {'v': 'vert', 'f': 'frag'}.get(os.path.basename(glsl)[0])
    if not stage:
        return f'{glsl}: the name says neither v_ (vertex) nor f_ (fragment)'
    r = subprocess.run([UAM, '-s', stage, '-o', dksh, glsl], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    if r.returncode or not os.path.exists(dksh) or os.path.getsize(dksh) < 0x30:
        if os.path.exists(dksh):
            os.remove(dksh)
        return f'{os.path.basename(glsl)}:\n{r.stdout[-1500:]}'
    return None


def compile_folder(folder, jobs=4, shared=None):
    """every <v|f>_*.glsl without a .dksh beside it. Returns (compiled, failed). `shared`: a folder of .dksh kept for every game (a name
    is its text's hash, so one there is this text's): taken from there instead of compiled, and what's compiled here goes there too.
    Games share most fragment shaders (the same generator, the same few combiner setups)."""
    if not os.path.exists(UAM):
        sys.exit(f'no uam at {UAM}: it comes with devkitPro (pacman -S switch-tools)')
    todo = [g for g in sorted(glob.glob(f'{folder}/[vf]_*.glsl')) if not os.path.exists(g[:-5] + '.dksh')]
    if shared:
        os.makedirs(shared, exist_ok=True)
        left = []
        for g in todo:
            have = os.path.join(shared, os.path.basename(g)[:-5] + '.dksh')
            if os.path.exists(have) and os.path.getsize(have) >= 0x30:
                shutil.copy2(have, g[:-5] + '.dksh')
            else:
                left.append(g)
        if len(left) < len(todo):
            print(f'  {len(todo) - len(left)} already compiled for another game', flush=True)
        todo = left
    done = failed = 0

    def one(g):
        err = compile_one(g, g[:-5] + '.dksh')
        if not err and shared:
            try:
                shutil.copy2(g[:-5] + '.dksh', os.path.join(shared, os.path.basename(g)[:-5] + '.dksh'))
            except OSError:
                pass
        return err
    with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
        for err in ex.map(one, todo):
            if err:
                failed += 1
                print(err, flush=True)
            else:
                done += 1
    return done, failed


def host_compiler():
    """a C++ compiler for this PC: one on the path, or devkitPro's MSYS2 one. Returns a function (args, cwd) -> CompletedProcess"""
    for cc in ('g++', 'clang++', 'c++'):
        p = shutil.which(cc)
        if p and 'devkit' not in p.replace('\\', '/').lower():
            return lambda args, cwd: subprocess.run([p] + args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    bash = f'{DKP}/msys2/usr/bin/bash{EXE}'
    if os.path.exists(bash):
        def run(args, cwd):
            line = 'g++ ' + ' '.join("'" + a.replace("'", "'\\''") + "'" for a in args)
            return subprocess.run([bash, '-lc', f"cd '{cwd}' && {line}"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
        return run
    sys.exit('no C++ compiler for this PC (g++ or clang++ on the path, or devkitPro\'s MSYS2): the fixed shaders are made by a small program '
             'that runs here')


def cmd_fixed(_args):
    """port/switch/dksh: the shaders every game needs, their texts from tools/switch/fixed_shaders.cpp"""
    work = tempfile.mkdtemp(prefix='dksh_').replace('\\', '/')
    try:
        exe = f'{work}/fixed_shaders{EXE}'
        rt = f'{ROOT}/third_party/3dsrecomp/runtime'
        r = host_compiler()(['-std=gnu++20', '-O1', '-w', f'-I{ROOT}/port/wiiu', f'-I{ROOT}/port/switch', f'-I{rt}', f'-I{rt}/gpu', f'-I{ROOT}/port',
                             f'{ROOT}/tools/switch/fixed_shaders.cpp', f'{ROOT}/port/wiiu/shadergen.cpp', f'{ROOT}/port/wiiu/shaderkeys.cpp', '-o', exe], work)
        if r.returncode or not os.path.exists(exe):
            sys.exit('fixed_shaders.cpp did not build:\n' + r.stdout[-3000:])
        r = subprocess.run([exe, work], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
        print(r.stdout, end='')
        if r.returncode:
            sys.exit('fixed_shaders failed')
        done, failed = compile_folder(work)
        if failed:
            sys.exit(f'{failed} of the fixed shaders did not compile')
        os.makedirs(FIXED, exist_ok=True)
        for old in glob.glob(f'{FIXED}/*.dksh') + glob.glob(f'{FIXED}/*.glsl'):
            os.remove(old)
        for f in glob.glob(f'{work}/*.dksh') + glob.glob(f'{work}/*.glsl'):  # (the texts too: what each .dksh is, readable)
            shutil.copy2(f, FIXED)
        print(f'{done} shaders compiled into {FIXED}')
    finally:
        shutil.rmtree(work, ignore_errors=True)


TOOLS_CACHE = os.environ.get('THREEDS_NX_TOOLS') or os.path.join(tempfile.gettempdir(), '3ds-nx-tools')


def cached_tool(name, args, work):
    """a helper program for this PC, built once and kept (TOOLS_CACHE) until its sources, any header they can read or the compile line
    change: each prepare built both again, about a minute a game. Returns its path"""
    import hashlib
    h = hashlib.sha1('\0'.join(args).encode())
    rt = f'{ROOT}/third_party/3dsrecomp/runtime'
    for d in (f'{ROOT}/port/wiiu', f'{ROOT}/port/switch', f'{ROOT}/port', rt, f'{rt}/gpu', f'{ROOT}/tools/switch', f'{ROOT}/tools/win'):
        for f in sorted(glob.glob(f'{d}/*.h') + glob.glob(f'{d}/*.cpp')):
            if 'shader' in f or 'pica' in f or f.endswith('.h'):
                h.update(f.encode())
                h.update(open(f, 'rb').read())
    os.makedirs(TOOLS_CACHE, exist_ok=True)
    exe = os.path.join(TOOLS_CACHE, f'{name}_{h.hexdigest()[:16]}{EXE}').replace('\\', '/')
    if os.path.exists(exe):
        return exe
    for old in glob.glob(os.path.join(TOOLS_CACHE, f'{name}_*')):  # (an older build's)
        try:
            os.remove(old)
        except OSError:
            pass
    tmp = f'{work}/{name}{EXE}'
    r = host_compiler()(args + ['-o', tmp], work)
    if r.returncode or not os.path.exists(tmp):
        sys.exit(f'{name}.cpp did not build:\n' + r.stdout[-3000:])
    shutil.copy2(tmp, exe)
    return exe


def build_fixed_tool(work):
    """tools/switch/fixed_shaders.cpp, built for this PC. Returns its path"""
    rt = f'{ROOT}/third_party/3dsrecomp/runtime'
    return cached_tool('fixed_shaders', ['-std=gnu++20', '-O1', '-w', f'-I{ROOT}/port/wiiu', f'-I{ROOT}/port/switch', f'-I{rt}', f'-I{rt}/gpu',
                                         f'-I{ROOT}/port', f'{ROOT}/tools/switch/fixed_shaders.cpp', f'{ROOT}/port/wiiu/shadergen.cpp',
                                         f'{ROOT}/port/wiiu/shaderkeys.cpp'], work)


def cmd_pregen(args):
    """the fragment shaders of states no run has reached: made from the game's files and from what its runs did reach"""
    import json
    game = args.game.rstrip('/\\').replace('\\', '/')
    tid = json.load(open(f'{game}/info.json'))['program_id'].lower()
    logs = f'{game}/shader_logs'
    os.makedirs(logs, exist_ok=True)
    keys_card = f'3ds-nx/cache/{tid}/fs_keys.bin'
    ftp = card = None
    if args.sd:
        card = args.sd.rstrip('/\\') + os.sep
        src = os.path.join(card, keys_card.replace('/', os.sep))
        if not os.path.exists(src):
            sys.exit(f'no {src}: play the game with this build first (it lists there the states it meets)')
        shutil.copy2(src, f'{logs}/switch_fs.bin')
    elif args.ftp:
        host, _, port = args.ftp.partition(':')
        ftp = ftplib.FTP()
        ftp.connect(host, int(port or 5000), timeout=30)
        ftp.login()
        with open(f'{logs}/switch_fs.bin', 'wb') as f:
            ftp.retrbinary('RETR /' + keys_card, f.write)
        ftp.close()  # (the console's server drops a connection left idle: one for each step)
    else:
        sys.exit('pregen: --sd <drive> or --ftp <host[:port]>')
    tools = f'{ROOT}/tools'
    for cmd in ([sys.executable, f'{tools}/tev_to_log.py', game],
                [sys.executable, f'{tools}/fs_variants.py', f'{logs}/variants.bin', '--max', str(args.max), f'{logs}/switch_fs.bin']):
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
        print(os.path.basename(cmd[1]) + ': ' + r.stdout.strip()[-600:], flush=True)
    work = tempfile.mkdtemp(prefix='dksh_').replace('\\', '/')
    try:
        exe = build_fixed_tool(work)
        out = f'{work}/out'
        os.makedirs(out)
        lists = [x for x in (f'{logs}/switch_fs.bin', f'{logs}/models_fs.bin', f'{logs}/variants.bin') if os.path.exists(x) and os.path.getsize(x)]
        r = subprocess.run([exe, 'keys', out] + lists, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
        print(r.stdout.strip(), flush=True)
        if r.returncode:
            sys.exit('fixed_shaders keys failed')
        # only the ones the card doesn't have yet
        if ftp:
            ftp = ftplib.FTP()
            ftp.connect(host, int(port or 5000), timeout=30)
            ftp.login()
            ftp.cwd('/' + CARD)
            have = {os.path.basename(n) for n in ftp.nlst()}
            ftp.close()  # (the console's server drops a connection left idle while the shaders compile)
        else:
            have = set(os.listdir(os.path.join(card, CARD.replace('/', os.sep))))
        for g in glob.glob(f'{out}/f_*.glsl'):
            if os.path.basename(g)[:-5] + '.dksh' in have:
                os.remove(g)
        done, failed = compile_folder(out, jobs=8)
        sent = 0
        if args.no_send:
            size = sum(os.path.getsize(d) for d in glob.glob(f'{out}/*.dksh'))
            print(f'{done} compiled ({size >> 20} MB), {failed} failed; none sent (--no-send)')
            return 0
        if ftp:
            ftp = ftplib.FTP()
            ftp.connect(host, int(port or 5000), timeout=30)
            ftp.login()
            ftp.cwd('/' + CARD)
        for d in sorted(glob.glob(f'{out}/*.dksh')):
            if ftp:
                with open(d, 'rb') as f:
                    ftp.storbinary('STOR ' + os.path.basename(d), io.BytesIO(f.read()))
            else:
                shutil.copy2(d, os.path.join(card, CARD.replace('/', os.sep)))
            sent += 1
        if not ftp:
            write_pack(os.path.join(card, CARD.replace('/', os.sep)))
        print(f'{done} shaders the game had not asked for compiled, {sent} put on the card, {failed} failed')
    finally:
        shutil.rmtree(work, ignore_errors=True)
        if ftp:
            try:
                ftp.quit()
            except Exception:
                pass
    return 0


def write_pack(folder, more=None):
    """the card's pack.bin and pack.idx, as dkgl.cpp's pack_add writes them (a record of 24 bytes: the hash, 1 for a vertex shader, the
    size, the place): what the pack holds already, the console's own compiles among it (they have no file of their own), and every
    <v|f>_<hash>.dksh in the card's folder and in `more`, a folder of the PC's. The console reads the pack whole at start and makes every
    shader in it then, where a shader in a file of its own is an open of the card (10 to 30 ms) the first time the game asks for it.
    Written beside and then renamed over the old one: a card pulled out halfway keeps the pack it had."""
    import struct
    entries = {}  # (hash, vertex) -> bytes
    old_bin, old_idx = os.path.join(folder, 'pack.bin'), os.path.join(folder, 'pack.idx')
    kept = 0
    if os.path.exists(old_bin) and os.path.exists(old_idx):
        data, idx = open(old_bin, 'rb').read(), open(old_idx, 'rb').read()
        for o in range(0, len(idx) - 23, 24):
            h, v, size, at = struct.unpack_from('<QIIQ', idx, o)
            blob = data[at:at + size]
            if len(blob) == size and size >= 0x30 and blob[:4] == b'DKSH':
                entries[(h, v)] = blob
                kept += 1
    added = 0
    for d in [folder] + ([more] if more else []):
        for f in sorted(glob.glob(os.path.join(d, '[vf]_*.dksh'))):
            name = os.path.basename(f)
            try:
                h = int(name[2:18], 16)
            except ValueError:
                continue
            blob = open(f, 'rb').read()
            if len(blob) < 0x30 or blob[:4] != b'DKSH':
                continue
            key = (h, 1 if name[0] == 'v' else 0)
            if key not in entries:
                added += 1
            entries[key] = blob
    tmp_bin, tmp_idx = old_bin + '.new', old_idx + '.new'
    at = 0
    with open(tmp_bin, 'wb') as b, open(tmp_idx, 'wb') as x:
        for (h, v), blob in sorted(entries.items()):
            b.write(blob)
            x.write(struct.pack('<QIIQ', h, v, len(blob), at))
            at += len(blob)
    os.replace(tmp_bin, old_bin)
    os.replace(tmp_idx, old_idx)
    print(f'pack: {len(entries)} shaders ({kept} it had, {added} new), {at >> 10} KB, in {folder}')


def build_vertex_tool(work):
    """tools/switch/vertex_shaders.cpp, built for this PC with the console's own shader code. Returns its path"""
    rt = f'{ROOT}/third_party/3dsrecomp/runtime'
    return cached_tool('vertex_shaders', ['-std=gnu++20', '-O1', '-w', '-include', 'algorithm', f'-I{ROOT}/port/wiiu', f'-I{ROOT}/port/switch',
                                          f'-I{ROOT}/port', f'-I{rt}', f'-I{rt}/gpu', f'{ROOT}/tools/switch/vertex_shaders.cpp',
                                          f'{ROOT}/port/wiiu/shadergen.cpp', f'{ROOT}/port/wiiu/shaderkeys.cpp', f'{rt}/gpu/shader.cpp',
                                          f'{ROOT}/tools/win/shadergen_stubs.cpp', '-static', '-lpthread'], work)


def prepare(game, out, jobs=8, max_variants=2000, card=None):
    """every shader a game's files say it can draw with, compiled on this PC into `out` (kept between builds: only new texts compile):
    its vertex programs (tools/dvlb_to_log.py, then vertex_shaders.cpp for each set of their bools) and its fragment states (its
    models' materials, tools/tev_to_log.py, and lit variants of them, tools/fs_variants.py), as the console names them. With `card`
    (the SD's root), what that card's runs have met goes in too. Returns (shaders in out, compiled now, failed)"""
    import json
    game = game.rstrip('/\\').replace('\\', '/')
    tid = json.load(open(f'{game}/info.json'))['program_id'].lower()
    logs = f'{game}/shader_logs'
    os.makedirs(logs, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    if card:
        met = os.path.join(card, '3ds-nx', 'cache', tid, 'fs_keys.bin')
        if os.path.exists(met):
            shutil.copy2(met, f'{logs}/switch_fs.bin')
    tools = f'{ROOT}/tools'
    steps = [[sys.executable, f'{tools}/dvlb_to_log.py', game], [sys.executable, f'{tools}/tev_to_log.py', game]]
    for cmd in steps:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
        print('  ' + os.path.basename(cmd[1]) + ': ' + r.stdout.strip().splitlines()[-1][-300:] if r.stdout.strip() else '', flush=True)
    seen = [x for x in (f'{logs}/switch_fs.bin', f'{logs}/models_fs.bin') if os.path.exists(x) and os.path.getsize(x)]
    if seen:
        r = subprocess.run([sys.executable, f'{tools}/fs_variants.py', f'{logs}/variants.bin', '--max', str(max_variants)] + seen,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
        print('  fs_variants.py: ' + (r.stdout.strip().splitlines() or [''])[-1][-300:], flush=True)
    for old in glob.glob(f'{out}/*.glsl'):  # (this build's texts only: a shader of an older generator leaves with its text)
        os.remove(old)
    work = tempfile.mkdtemp(prefix='dksh_').replace('\\', '/')
    try:
        vexe = build_vertex_tool(work)
        dvlb = f'{logs}/dvlb.bin'
        if os.path.exists(dvlb):
            r = subprocess.run([vexe, out, dvlb], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
            print('  vertex: ' + r.stdout.strip()[-400:], flush=True)
        fexe = build_fixed_tool(work)
        lists = [x for x in (f'{logs}/switch_fs.bin', f'{logs}/models_fs.bin', f'{logs}/variants.bin') if os.path.exists(x) and os.path.getsize(x)]
        if lists:
            r = subprocess.run([fexe, 'keys', out] + lists, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
            print('  fragment: ' + r.stdout.strip()[-400:], flush=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    texts = {os.path.basename(g)[:-5] for g in glob.glob(f'{out}/[vf]_*.glsl')}
    for d in glob.glob(f'{out}/[vf]_*.dksh'):
        if os.path.basename(d)[:-5] not in texts:
            os.remove(d)
    t0 = time.time()
    done, failed = compile_folder(out, jobs=jobs, shared=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(out))), 'dksh_shared'))
    print(f'  {len(texts)} shaders for the game, {done} compiled now in {time.time() - t0:.0f} s, {failed} failed', flush=True)
    return len(texts), done, failed


def write_game_pack(out, folder):
    """the game's own pack, <folder>/shaders.bin and shaders.idx (pack.bin's records): every .dksh in `out`. dkgl.cpp reads it at start
    beside pack.bin and never writes it, so pasting it onto a card replaces only this game's: pack.bin keeps what the console compiled
    and every other game's. Written beside and renamed over the old one."""
    import struct
    os.makedirs(folder, exist_ok=True)
    entries = []
    for f in sorted(glob.glob(os.path.join(out, '[vf]_*.dksh'))):
        name = os.path.basename(f)
        try:
            h = int(name[2:18], 16)
        except ValueError:
            continue
        blob = open(f, 'rb').read()
        if len(blob) >= 0x30 and blob[:4] == b'DKSH':
            entries.append((h, 1 if name[0] == 'v' else 0, blob))
    b_path, x_path = os.path.join(folder, 'shaders.bin'), os.path.join(folder, 'shaders.idx')
    at = 0
    with open(b_path + '.new', 'wb') as b, open(x_path + '.new', 'wb') as x:
        for h, v, blob in entries:
            b.write(blob)
            x.write(struct.pack('<QIIQ', h, v, len(blob), at))
            at += len(blob)
    os.replace(b_path + '.new', b_path)
    os.replace(x_path + '.new', x_path)
    print(f'game shader pack: {len(entries)} shaders, {at >> 10} KB, in {folder}')


def game_tid(game):
    import json
    return json.load(open(f'{game.rstrip("/").rstrip(chr(92))}/info.json'))['program_id'].lower()


def install(out, root, game):
    """what prepare compiled into `out`, as the game's own pack under `root` (a card, or a folder laid out as one):
    root/3ds-nx/cache/<title id>/shaders.bin"""
    write_game_pack(out, os.path.join(root, '3ds-nx', 'cache', game_tid(game)))


STUTTER_NOTE = ("Shaders: what the game's files show is compiled into the game's own pack. A draw set up in a way the files don't show (another "
                "output map, other uniform values) still has its shader compiled on the console the first time it appears: a short "
                "stutter that one time, then it is kept on the card for every start after.")


def default_out(game):
    return f'{ROOT}/build_switch/dksh_{os.path.basename(game.rstrip("/").rstrip(chr(92)))}'


def cmd_prepare(args):
    card = args.sd.rstrip('/\\') + os.sep if args.sd else None
    out = args.out or default_out(args.game)
    n, done, failed = prepare(args.game, out, args.jobs, args.max, card)
    root = card or out + '/sd'
    install(out, root, args.game)
    if not card:
        print(f'laid out as the card is in {root}: paste its 3ds-nx folder onto the card\'s root')
    print(STUTTER_NOTE)
    return 1 if failed else 0


def cmd_install(args):
    out = args.out or default_out(args.game)
    if not glob.glob(f'{out}/[vf]_*.dksh'):
        sys.exit(f'nothing compiled in {out}: run prepare first')
    install(out, args.sd.rstrip('/\\') + os.sep, args.game)
    return 0


def cmd_pack(args):
    folder = os.path.join(args.sd.rstrip('/\\') + os.sep, CARD.replace('/', os.sep))
    if not os.path.isdir(folder):
        sys.exit(f'no {folder}')
    write_pack(folder)
    return 0


def cmd_compile(args):
    done, failed = compile_folder(args.folder)
    print(f'{done} compiled, {failed} failed, in {args.folder}')
    return 1 if failed else 0


def cmd_sync(args):
    if args.sd:
        folder = os.path.join(args.sd.rstrip('/\\') + os.sep, CARD.replace('/', os.sep))
        if not os.path.isdir(folder):
            sys.exit(f'no {folder}: start a game built with --backend deko3d on that card first')
        done, failed = compile_folder(folder)
        print(f'{done} compiled, {failed} failed, in {folder}')
        write_pack(folder)
        return 1 if failed else 0
    if not args.ftp:
        sys.exit('sync: --sd <drive> or --ftp <host[:port]>')
    host, _, port = args.ftp.partition(':')
    ftp = ftplib.FTP()
    ftp.connect(host, int(port or 5000), timeout=30)
    ftp.login()
    ftp.cwd('/' + CARD)
    names = set(ftp.nlst())
    names = {os.path.basename(n) for n in names}
    todo = sorted(n for n in names if n[:2] in ('v_', 'f_') and n.endswith('.glsl') and n[:-5] + '.dksh' not in names)
    work = tempfile.mkdtemp(prefix='dksh_')
    try:
        for n in todo:
            with open(os.path.join(work, n), 'wb') as f:
                ftp.retrbinary('RETR ' + n, f.write)
        done, failed = compile_folder(work)
        sent = 0
        for d in sorted(glob.glob(os.path.join(work, '*.dksh'))):
            with open(d, 'rb') as f:
                ftp.storbinary('STOR ' + os.path.basename(d), io.BytesIO(f.read()))
            sent += 1
        print(f'{len(todo)} new shader texts on the console; {done} compiled and {sent} sent back, {failed} failed')
    finally:
        shutil.rmtree(work, ignore_errors=True)
        ftp.quit()
    return 1 if failed else 0


# ---------------------------------------------------------------- one file of a game's shaders, to carry to another console of yours
# A game's shaders on a console are its own pack (cache/<title id>/shaders.bin, from the PC) and what the console compiled itself as it
# played (dksh/pack.bin, every game's together: the game's dkmap.txt names which are its). export gathers both into one file,
# <game>.3dsnx-shaders (a zip: shaders.bin, shaders.idx, and the game's fs_keys.bin, the states it met, for a PC's prepare); import
# adds one into another console's pack for the game, keeping what it had. Only for your own consoles: the vertex shaders are
# translations of the game's own programs.
SHARE_EXT = '.3dsnx-shaders'


def read_pack(bin_path, idx_path):
    """{(hash, vertex): bytes} of a pack (pack.bin's or a game's)"""
    import struct
    entries = {}
    if not (os.path.exists(bin_path) and os.path.exists(idx_path)):
        return entries
    data, idx = open(bin_path, 'rb').read(), open(idx_path, 'rb').read()
    for o in range(0, len(idx) - 23, 24):
        h, v, size, at = struct.unpack_from('<QIIQ', idx, o)
        blob = data[at:at + size]
        if len(blob) == size and size >= 0x30 and blob[:4] == b'DKSH':
            entries[(h, v)] = blob
    return entries


def write_pack_files(entries, bin_path, idx_path):
    import struct
    at = 0
    with open(bin_path, 'wb') as b, open(idx_path, 'wb') as x:
        for (h, v), blob in sorted(entries.items()):
            b.write(blob)
            x.write(struct.pack('<QIIQ', h, v, len(blob), at))
            at += len(blob)
    return at


def export_shaders(link, tid, out_file, log=print):
    """a console's shaders for one game (its title id) into out_file. Returns how many"""
    import zipfile
    tid = tid.lower()
    work = tempfile.mkdtemp(prefix='dksh_export_')
    try:
        def fetch(remote, local):
            try:
                link.get(remote, local)
                return True
            except Exception:  # (not on this card: a game never played there, or played only with OpenGL)
                return False
        game = f'/3ds-nx/cache/{tid}'
        have = {}
        if fetch(f'{game}/shaders.bin', f'{work}/g.bin') and fetch(f'{game}/shaders.idx', f'{work}/g.idx'):
            have.update(read_pack(f'{work}/g.bin', f'{work}/g.idx'))
        from_pack = 0
        if fetch(f'{game}/dkmap.txt', f'{work}/dkmap.txt') and fetch('/3ds-nx/dksh/pack.bin', f'{work}/p.bin') and \
                fetch('/3ds-nx/dksh/pack.idx', f'{work}/p.idx'):
            names = set()
            for line in open(f'{work}/dkmap.txt', errors='replace'):
                parts = line.split()
                if len(parts) == 3:
                    try:
                        names.add((int(parts[2], 16), 0 if parts[0] == 'f' else 1))
                    except ValueError:
                        pass
            for key, blob in read_pack(f'{work}/p.bin', f'{work}/p.idx').items():
                if key in names and key not in have:
                    have[key] = blob
                    from_pack += 1
        if not have:
            raise RuntimeError(f'no shaders of {tid} on {link.name}: the game has to be prepared or played there with deko3d first')
        write_pack_files(have, f'{work}/shaders.bin', f'{work}/shaders.idx')
        with zipfile.ZipFile(out_file, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('info.txt', f'title_id = {tid}\nshaders = {len(have)}\n')
            z.write(f'{work}/shaders.bin', 'shaders.bin')
            z.write(f'{work}/shaders.idx', 'shaders.idx')
            if fetch(f'{game}/fs_keys.bin', f'{work}/fs_keys.bin'):
                z.write(f'{work}/fs_keys.bin', 'fs_keys.bin')
        log(f'{len(have)} shaders of {tid} ({from_pack} compiled by the console itself) into {out_file}')
        return len(have)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def import_shaders(link, in_file, log=print):
    """a file export_shaders wrote, added to the game's own pack on a console (what that pack had stays). Returns how many it has now"""
    import zipfile
    work = tempfile.mkdtemp(prefix='dksh_import_')
    try:
        with zipfile.ZipFile(in_file) as z:
            info = dict(l.split(' = ', 1) for l in z.read('info.txt').decode().splitlines() if ' = ' in l)
            tid = info['title_id'].strip().lower()
            z.extract('shaders.bin', work)
            z.extract('shaders.idx', work)
        entries = read_pack(f'{work}/shaders.bin', f'{work}/shaders.idx')
        game = f'/3ds-nx/cache/{tid}'
        try:
            link.get(f'{game}/shaders.bin', f'{work}/old.bin')
            link.get(f'{game}/shaders.idx', f'{work}/old.idx')
            old = read_pack(f'{work}/old.bin', f'{work}/old.idx')
        except Exception:
            old = {}
        added = len(set(entries) - set(old))
        old.update(entries)
        write_pack_files(old, f'{work}/new.bin', f'{work}/new.idx')
        # (the game reads its pack only at its start: import while it isn't running)
        link.put(f'{work}/new.bin', f'{game}/shaders.bin')
        link.put(f'{work}/new.idx', f'{game}/shaders.idx')
        log(f'{added} new shaders for {tid} on {link.name}: {len(old)} in its pack now')
        return len(old)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_export(args):
    import console_link
    link = console_link.open_link(args.source)
    try:
        export_shaders(link, args.tid, args.out or f'{args.tid}{SHARE_EXT}')
    finally:
        link.close()
    return 0


def cmd_import(args):
    import console_link
    link = console_link.open_link(args.dest)
    try:
        import_shaders(link, args.file)
    finally:
        link.close()
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('fixed', help='the shaders every game needs, into port/switch/dksh')
    c = sub.add_parser('compile', help='every .glsl in a folder without a .dksh')
    c.add_argument('folder')
    s = sub.add_parser('sync', help="the console's own folder: compile what it wrote, put the results back")
    s.add_argument('--sd', help='the card as a drive or folder (its 3ds-nx/dksh)')
    s.add_argument('--ftp', help='host[:port] of ftpd on the console (port 5000 by default)')
    k = sub.add_parser('pack', help="the card's compiled shaders into one file the console reads whole at start")
    k.add_argument('--sd', required=True)
    g = sub.add_parser('pregen', help="shaders for the states a game's files say it draws, before the console asks")
    g.add_argument('game', help='games/<game>')
    g.add_argument('--sd')
    g.add_argument('--ftp')
    g.add_argument('--max', type=int, default=2000, help='lit variants to make at most')
    g.add_argument('--no-send', action='store_true', help='compile and count only')
    q = sub.add_parser('prepare', help="every shader the game's files show, compiled here and put in the card's pack (build_switch.py does it)")
    q.add_argument('game', help='games/<game>')
    q.add_argument('--sd', help='the card as a drive or folder')
    q.add_argument('--out', help='where the compiled shaders are kept between builds')
    q.add_argument('--jobs', type=int, default=8)
    q.add_argument('--max', type=int, default=2000, help='lit fragment variants to make at most')
    i = sub.add_parser('install', help='what prepare compiled, onto a card as the game\'s own pack, compiling nothing')
    i.add_argument('game', help='games/<game>')
    i.add_argument('--sd', required=True, help='the card as a drive or folder')
    i.add_argument('--out', help='where prepare kept the compiled shaders')
    e = sub.add_parser('export', help="one game's shaders from a console (card, ftp://host, ttx://host) into one file, for your other consoles")
    e.add_argument('source', help='I: (the card), ftp://host[:port] or ttx://host[:port]')
    e.add_argument('tid', help="the game's title id (16 hex digits)")
    e.add_argument('--out', help=f'the file (default <title id>{SHARE_EXT})')
    m = sub.add_parser('import', help="a file export wrote, added to the game's pack on a console")
    m.add_argument('file')
    m.add_argument('dest', help='I: (the card), ftp://host[:port] or ttx://host[:port]')
    args = ap.parse_args()
    sys.exit({'export': cmd_export, 'import': cmd_import, 'prepare': cmd_prepare, 'fixed': cmd_fixed, 'compile': cmd_compile, 'sync': cmd_sync, 'pregen': cmd_pregen, 'pack': cmd_pack, 'install': cmd_install}[args.cmd](args) or 0)


if __name__ == '__main__':
    main()
