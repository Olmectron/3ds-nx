"""The Switch build: a game's recompiled C, the runtime and port/switch, compiled with devkitA64 and libnx into an NRO for the
Homebrew Menu, plus the SD card's folders for the game's files.

The steps before it are the Wii U build's (tools/win/build3ds.py): extract the game, `gen` it to C, and preferably a PC `trial`, so
code the static analysis missed is in functions.txt (there's no compiling on the spot on a console).

    python tools/switch/build_switch.py <game folder> [--gen gen_abi|gen_safe] [--jobs N] [--sd <folder>] [--title "Name"] [--icon a.jpg]
                                        [--target switch|switch2] [--backend gl|deko3d|both|zink]

--target switch2 builds the same sources for the Switch 2 with ounce-devkit (https://github.com/ouncebrew/ounce-devkit: libounce in
libnx's place, OunceVK's OpenGL in switch-mesa's): <work>/switch2/<name>/<name>.nro, and on the card switch/3ds-nx/<name>-switch2.nro.
The Switch 2 has one OpenGL, Mesa's Zink over OunceVK's Vulkan (portlibs/switch2's libEGL.a is INPUT(-louncevk-gl): no nouveau driver,
and switch-mesa's goes through nvdrv, which a homebrew is refused there), and no deko3d (another GPU). So its one NRO holds both of its
renderers, the GPU through Zink and the runtime's software rasterizer, and the screen before the game chooses between them: --backend
gl, zink and both all build that NRO.

<game folder> is games/<name> (exheader.bin, code.bin, romfs.bin, exefs/, and the gen_* folder). Out: build_switch/<name>/<name>.nro,
and with --sd the card's layout: switch/3ds-nx/<name>.nro and 3ds-nx/games/<name>/ with the game's files (hard links where it can).

Needs devkitPro with devkitA64 and libnx (pacman: switch-dev). DEVKITPRO says where; C:/devkitPro is the default on Windows.
"""
import argparse
import concurrent.futures
import contextlib
import glob
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time

if os.name == 'nt':
    import msvcrt
else:
    import fcntl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import card_copy  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
RT = ROOT + '/third_party/3dsrecomp/runtime'
PORT = ROOT + '/port'
WORK = (os.environ.get('THREEDS_NX_WORK') or ROOT + '/build_switch').replace('\\', '/')  # a short path keeps Windows under 260 characters


def devkitpro():
    d = os.environ.get('DEVKITPRO') or ('C:/devkitPro' if os.name == 'nt' else '/opt/devkitpro')
    if os.name == 'nt' and not os.path.isdir(d + '/devkitA64') and os.path.isdir('C:/devkitPro'):  # msys2's /opt/devkitpro from a Windows Python
        d = 'C:/devkitPro'
    return d.replace('\\', '/')


DKP = devkitpro()
EXE = '.exe' if os.name == 'nt' else ''
A64 = f'{DKP}/devkitA64/bin/aarch64-none-elf-'
LIBNX = f'{DKP}/libnx'
TOOLS = f'{DKP}/tools/bin/'
PORTLIBS = f'{DKP}/portlibs/switch'  # switch-mesa, switch-libdrm_nouveau, switch-glad: OpenGL for gl_backend.cpp

ARCH = ['-march=armv8-a+crc+crypto', '-mtune=cortex-a57', '-mtp=soft', '-fPIE']
DEFS = ['-D__SWITCH__']
LIBDIRS = [f'-L{PORTLIBS}/lib', f'-L{LIBNX}/lib']
TARGET = 'switch'
BACKEND = 'gl'
GL_LIBS = ['-lglad', '-lEGL', '-lglapi', '-ldrm_nouveau']  # Mesa (switch-mesa or OunceVK); with deko3d, none of them: port/switch/dkgl.cpp
# port/wiiu last, for shadergen.h alone: the fragment shaders' GLSL is the Wii U build's
INC = [f'-I{PORT}/switch', f'-I{PORT}', f'-I{RT}', f'-I{RT}/audio', f'-I{RT}/gpu', f'-I{RT}/services', '-isystem', f'{LIBNX}/include', '-isystem',
       f'{PORTLIBS}/include', f'-I{PORT}/wiiu']
# what the runtime leaves for upstream's macOS frontend, the Wii U's GX2 side, or measuring


def set_target(target):
    """switch: devkitPro's libnx and switch-mesa. switch2: ounce-devkit (github.com/ouncebrew/ounce-devkit), its libounce in libnx's place
    and OunceVK's OpenGL before switch-mesa's, as its switch2_rules has a Makefile do; the objects in a folder of their own."""
    global LIBNX, ARCH, DEFS, INC, LIBDIRS, TARGET, WORK
    if target == TARGET:
        return
    if target != 'switch2' or TARGET != 'switch':
        sys.exit('set_target: one target a run, switch (the default) or switch2')
    TARGET = target
    LIBNX = f'{DKP}/libounce'
    s2 = f'{DKP}/portlibs/switch2'
    if not os.path.exists(f'{LIBNX}/switch2_rules') or not os.path.isdir(s2):
        sys.exit(f'no Switch 2 devkit in {DKP} (libounce, portlibs/switch2): install ounce-devkit, https://github.com/ouncebrew/ounce-devkit '
                 "(sh install.sh in devkitPro's MSYS2 shell)")
    cpu = '-mcpu=cortex-a78c+crypto'
    for line in open(f'{LIBNX}/switch2_cpu.mk', errors='replace'):
        if line.startswith('SWITCH2_CPU') and ':=' in line:
            cpu = line.split(':=', 1)[1].strip()
    ARCH = cpu.split() + ['-mtp=soft', '-fPIE']
    DEFS = ['-D__SWITCH__', '-D__SWITCH2__']
    INC = [f'-I{PORT}/switch', f'-I{PORT}', f'-I{RT}', f'-I{RT}/audio', f'-I{RT}/gpu', f'-I{RT}/services', '-isystem', f'{s2}/include', '-isystem',
           f'{LIBNX}/include', '-isystem', f'{PORTLIBS}/include', f'-I{PORT}/wiiu']
    LIBDIRS = [f'-L{s2}/lib', f'-L{PORTLIBS}/lib', f'-L{LIBNX}/lib']
    WORK = WORK + '/switch2'


def set_backend(backend):
    """gl: OpenGL through Mesa. deko3d: the same gl_backend.cpp over port/switch/dkgl.cpp, which is its OpenGL on deko3d (-DDKGL), with
    the shaders compiled on the PC (tools/switch/dk_shaders.py); objects in a folder of their own, the NRO <name>-dk.nro on the card.
    Switch 2: gl only (zink is its other name there: OunceVK's OpenGL is Zink)."""
    global DEFS, GL_LIBS, BACKEND, WORK
    if TARGET == 'switch2' and backend in ('zink', 'both'):
        backend = 'gl'
    if backend == BACKEND:
        return
    if backend == 'zink' and BACKEND == 'gl' and TARGET == 'switch':
        # OpenGL 4.5 by Mesa's Zink over NXVK, the Vulkan driver Toronja uses (github.com/PalindromicBreadLoaf/nxvk, built with its own
        # "make gl" in a container: the archives in NXVK_LIB, with libexpat from that container). gl_backend.cpp as it is, so the objects are
        # the gl build's: only the link differs (and the NRO, <name>.nro over the gl one: copy it away first)
        lib = os.environ.get('NXVK_LIB', ROOT + '/../nxvk-pkg/lib').replace('\\', '/')
        for a in ('libnvk_gl.a', 'libnvk.a', 'libnvk_support.a', 'libexpat.a'):
            if not os.path.exists(f'{lib}/{a}'):
                sys.exit(f'--backend zink: no {a} in {lib} (set NXVK_LIB)')
        BACKEND = backend
        GL_LIBS = ['-lglad', f'-L{lib}', '-Wl,--whole-archive', '-lnvk_gl', '-lnvk', '-Wl,--no-whole-archive', '-Wl,--start-group', '-lnvk_support', '-lnvk_compat',
                   '-lz', '-lexpat', '-lstdc++', '-Wl,--end-group', '-Wl,-u,vk_icdGetInstanceProcAddr', '-pthread']
        return
    if backend != 'deko3d' or BACKEND != 'gl' or TARGET != 'switch':
        sys.exit('set_backend: gl (the default) or deko3d, and deko3d only for the Switch (the Switch 2 has no deko3d)')
    BACKEND = backend
    # deko3d built here from third_party/deko3d (0.5.0 with SwitchWaker's two fixes: the blend's alpha destination factor, and the
    # command buffers' control memory lost at each clear), not devkitPro's libdeko3d.a; its header first, before libnx's copy
    DEFS = DEFS + ['-DDKGL', f'-I{ROOT}/third_party/deko3d/include']
    GL_LIBS = []
    WORK = WORK + '/dk'


RUNTIME_SKIP = {'frontend.cpp', 'main.cpp', 'host_sdl.cpp', 'watch.cpp'}


ONE = False  # --backend both on the Switch: one NRO with both renderers (one_nro_objects)


def renderer_id():
    """which renderer this build is, for the screen before the game (port/switch/launch_switch.cpp's k_renderers): its file alone gets
    it. The NRO with both says deko3d's, the first chosen when the game has no choice saved"""
    return 'dk' if BACKEND == 'deko3d' or ONE else 'gl'


def runtime_flags(game_name=None):
    """the runtime's compile line. Only frontend_switch.cpp takes the game's name: with it on every file, each game compiled the whole
    runtime again (250 files) instead of sharing it"""
    return ([A64 + 'g++' + EXE] + ARCH + DEFS + INC + ['-std=gnu++20', '-O2', '-g0', '-w', '-ffunction-sections', '-fno-strict-aliasing',
                                                       '-include', f'{PORT}/switch/shim.h'] +
            ([f'-DRECOMP_GAME_NAME="{game_name}"', f'-DRECOMP_START_VIEW={1 if START_VIEW == "icon" else 0}'] if game_name else []))


# what the screen before the game shows until the player chooses (the in-game menu's Advanced): the game's 3D banner, or its icon
# (--start-view; port/switch/launch_switch.cpp). The card gets both either way.
START_VIEW = 'banner'


GAME_WORK = None  # where the game's code is compiled: the target's folder, the same for gl and deko3d (main sets it)
GAME_DEFS = None


def game_flags(gen_dir, opt):
    # as on the other hosts: floating point that matches a 3DS, and the lowering's casts
    return [A64 + 'gcc' + EXE] + ARCH + (GAME_DEFS or DEFS) + [opt, '-ffp-contract=off', '-fno-math-errno', '-fno-strict-aliasing', '-std=gnu11', '-w',
                                                f'-I{PORT}', f'-I{RT}', f'-I{gen_dir}']


def stamp(cmd):
    return hashlib.sha1('\0'.join(cmd).encode()).hexdigest()


_digests = {}


def digest(path):
    """a file's sha1, read once a run for each date it has"""
    st = os.stat(path)
    k = (path, st.st_mtime_ns, st.st_size)
    d = _digests.get(k)
    if d is None:
        with open(path, 'rb') as f:
            d = _digests[k] = hashlib.sha1(f.read()).hexdigest()
    return d


def read_deps(dep):
    text = open(dep, errors='replace').read().replace('\\\n', ' ')
    # (the target's own path has a colon on Windows, C:/...: what follows the first colon AND a space or a line's end are the files)
    return [d for d in re.split(r':(?=\s)', text, maxsplit=1)[-1].split() if d != '\\']


def note_sums(sums, deps, before):
    """obj.sums: the hash of each file the object was made from, for the ones not changed since `before` (a file saved during the
    compile is left out: its date alone then decides, and it is compiled again)"""
    out = {}
    for d in deps:
        try:
            if os.path.getmtime(d) <= before:
                out[d] = digest(d)
        except OSError:
            pass
    tmp = sums + '.new'
    with open(tmp, 'w') as f:
        f.write('\n'.join(f'{h} {d}' for d, h in out.items()))
    os.replace(tmp, sums)


JOBS = 0  # --jobs (main sets it)
_slots = threading.local()


@contextlib.contextmanager
def gcc_slot():
    """One of the PC's compile slots, shared by every build running at once (the window's queue, the Switch and Switch 2 queues side by
    side): as many gcc processes as the PC has threads (or --jobs, if more), not that many per build. Two builds of 8 jobs each ran 16
    gcc on 8 threads, each 360 to 700 MB (measured 2026-12-08: a 1.5 MB file of game code, cc1's peak working set) on a PC with 2 GB
    free, for no more throughput than 8. Slot i is a lock on file gcc-slot-<i>.lock, held through an open file each thread keeps
    (the system lets it go if the build dies)."""
    n = max(os.cpu_count() or 4, JOBS)
    files = getattr(_slots, 'files', None)
    if files is None:
        files = _slots.files = {}
    d = os.path.join(tempfile.gettempdir(), '3ds-nx-tools')
    while True:
        for i in range(n):
            f = files.get(i)
            if f is None:
                os.makedirs(d, exist_ok=True)
                f = files[i] = open(os.path.join(d, f'gcc-slot-{i}.lock'), 'a+b')
            try:
                if os.name == 'nt':
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                continue
            try:
                yield
            finally:
                try:
                    if os.name == 'nt':
                        f.seek(0)
                        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(f.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
            return
        time.sleep(0.2)


def compile_one(src, obj, cmd, not_deps=()):
    """recompiles when the source, a header it read (the .d file) or the command line changed. not_deps: headers whose date doesn't
    count (lower case, forward slashes).
    A file dated after the object counts as changed only when its text did (obj.sums, the hash of each one the object was made
    from): a header written again as it was (the runtime's cpu.h, 2026-12-06, an edit undone) had every game compiled again, the
    largest for 42 minutes, eight games for three hours."""
    dep, key, sums = obj[:-2] + '.d', obj + '.cmd', obj + '.sums'
    full = cmd + ['-MMD', '-MF', dep, '-c', src, '-o', obj]
    if os.path.exists(obj) and os.path.exists(key) and open(key).read() == stamp(full) and os.path.exists(dep):
        t = os.path.getmtime(obj)
        deps = read_deps(dep)
        newer = [d for d in deps if d.replace('\\', '/').lower() not in not_deps and not (os.path.exists(d) and os.path.getmtime(d) <= t)]
        if not newer:
            if not os.path.exists(sums):  # (an object made before obj.sums: everything it read is older than it, so as it read it)
                note_sums(sums, deps, t)
            return None
        try:
            noted = dict(line.split(' ', 1)[::-1] for line in open(sums).read().splitlines() if ' ' in line)
        except OSError:
            noted = {}
        if all(os.path.exists(d) and noted.get(d) == digest(d) for d in newer):
            return None
    began = time.time()
    if os.path.exists(sums):
        os.remove(sums)
    with gcc_slot():
        r = subprocess.run(full, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    if r.returncode:
        return f'{os.path.basename(src)}:\n{r.stdout[-3000:]}'
    # the object is as old as its compile's start: a source saved while it compiled is newer than it, and is compiled again by the
    # next build (dated at its end, an object made of the text before the edit passed for current: one renderer's builds of a day
    # went out without that edit, 2026-12-05)
    os.utime(obj, (began, began))
    open(key, 'w').write(stamp(full))
    note_sums(sums, read_deps(dep), began)
    return None


def compile_all(items, jobs, what):
    print(f'{what}: {len(items)} files', flush=True)
    failed = []
    # (about a hundred progress lines a step, whatever its size: every 200 files, as before, was never for a game of 50 to 170 large
    # files, the longest step, and the window's bar sat at 0% through it)
    every = max(1, len(items) // 100)
    with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
        futs = {ex.submit(compile_one, *it): it for it in items}
        for i, f in enumerate(concurrent.futures.as_completed(futs), 1):
            err = f.result()
            if err:
                failed.append(err)
                print(err, flush=True)
            if i % every == 0 or i == len(items):
                print(f'  {i}/{len(items)}', flush=True)
    if failed:
        sys.exit(f'{what}: {len(failed)} files did not compile')


def obj_for(obj_dir, src, root):
    rel = os.path.relpath(src, root).replace('\\', '/')
    for prefix in ('third_party/3dsrecomp/runtime/', 'port/'):
        rel = rel[len(prefix):] if rel.startswith(prefix) else rel
    return f'{obj_dir}/' + rel.replace('/', '_') + '.o'


def write_fixed_shaders(out):
    """deko3d: the shaders every game needs (port/switch/dksh, tools/switch/dk_shaders.py fixed) as arrays in the NRO, where dkgl.cpp
    looks first: a card without them, or with another build's, still shows the screens. Rewritten only when they change."""
    files = sorted(glob.glob(f'{PORT}/switch/dksh/*.dksh'))
    if not files:
        sys.exit(f'no compiled shaders in {PORT}/switch/dksh: run  python tools/switch/dk_shaders.py fixed  first')
    lines = ['// made by tools/switch/build_switch.py from port/switch/dksh: the build\'s own shaders, compiled', '#include <cstddef>',
             'extern "C" {', 'struct DkglFixedShader { unsigned long long hash; int vertex; const unsigned char *data; unsigned size; };']
    table = []
    for i, f in enumerate(files):
        b = os.path.basename(f)
        data = open(f, 'rb').read()
        body = ','.join(str(x) for x in data)
        lines.append(f'alignas(256) static const unsigned char s{i}[] = {{{body}}};')
        table.append(f'    {{0x{b[2:18]}ull, {1 if b[0] == "v" else 0}, s{i}, {len(data)}u}},')
    lines += ['extern const DkglFixedShader dkgl_fixed_shaders[] = {'] + table + ['};',
              f'extern const unsigned dkgl_fixed_count = {len(files)};', '}', '']
    text = '\n'.join(lines)
    if not os.path.exists(out) or open(out, encoding='utf-8').read() != text:
        open(out, 'w', encoding='utf-8', newline='\n').write(text)
    return out


def build_kind(game_dir, name):
    """One line on what this build will do, before it starts (the window shows it, gui_core.BuildProgress): "build: first ..." for a game
    this work folder hasn't built yet (everything made, the longest), "build: again ..." for one it has (only what changed: shorter), with
    what made more of it go again: the game's code or the tool changed since that build."""
    # (by what is compiled, not the NRO: one deleted alone is made again in seconds from the objects still there)
    work = GAME_WORK or WORK
    objs = glob.glob(f'{work}/{name}/code/*.o')
    if not objs:
        print(f'build: first in {work}: the game is turned into C and compiled in full, with its shaders: the longest a build takes. '
              f'A later build of it in this folder only does what changed, and takes less.', flush=True)
        return
    nro = f'{work}/{name}/{name}.nro'
    when = os.path.getmtime(nro) if os.path.isfile(nro) else max(os.path.getmtime(o) for o in objs)
    import time as _time
    said = _time.strftime('%Y-%m-%d %H:%M', _time.localtime(when))
    why = []
    tool = [s for pat in (RT + '/*.cpp', RT + '/*.h', RT + '/*/*.cpp', RT + '/*/*.h', PORT + '/*.h', PORT + '/switch/*', PORT + '/wiiu/*')
            for s in glob.glob(pat)]
    if not glob.glob(f'{WORK}/rt/*.o'):
        why.append("the runtime's compiled files aren't in this folder: it is compiled in full")
    elif any(os.path.getmtime(s) > when for s in tool):
        why.append("the tool's runtime changed since then: its part is compiled again")
    if any(os.path.getmtime(s) > when for s in glob.glob(f'{ROOT}/third_party/3dsrecomp/tools/recomp/*.py')):
        why.append("the recompiler changed since then: the game is turned into C again, and only the files that came out different are "
                   "compiled again")
    elif any(os.path.isfile(f) and os.path.getmtime(f) > when for f in (f'{game_dir}/functions.txt', f'{game_dir}/code.bin')):
        why.append("the game's code or its list of functions changed since then: what that touches is made again")
    print(f'build: again (built in {work} on {said}): only what changed is compiled, so it takes less than the first time'
          + ('; ' + '; '.join(why) if why else ''), flush=True)


def build_runtime(name, jobs):
    obj_dir = f'{WORK}/rt'
    os.makedirs(obj_dir, exist_ok=True)
    flags = runtime_flags()
    sources = []
    for pat in (RT + '/*.cpp', RT + '/services/*.cpp', RT + '/gpu/*.cpp', RT + '/audio/*.cpp', PORT + '/switch/*.cpp'):
        sources += [s.replace('\\', '/') for s in sorted(glob.glob(pat)) if os.path.basename(s) not in RUNTIME_SKIP]
    sources += [PORT + '/wiiu/shadergen.cpp', PORT + '/wiiu/shaderkeys.cpp']  # the fragment shaders' GLSL (gl_backend.cpp)
    if BACKEND == 'deko3d':
        sources.append(write_fixed_shaders(f'{obj_dir}/dk_fixed_shaders.cpp'))
    # the frontend is the one file that knows the game's name; the rest is shared by every game
    items = []
    for s in sources:
        o = obj_for(obj_dir, s, ROOT)
        f = flags
        if os.path.basename(s) == 'frontend_switch.cpp':
            o = f'{WORK}/{name}/frontend_switch.o'
            os.makedirs(os.path.dirname(o), exist_ok=True)
            f = runtime_flags(name)
        elif os.path.basename(s) == 'launch_switch.cpp':  # (its objects are each backend's own already: WORK is)
            f = flags + [f'-DRENDERER_ID="{renderer_id()}"'] + (['-DRENDERER_BOTH'] if ONE else [])
        items.append((s, o, f))
    if BACKEND == 'deko3d':  # uam, the deko3d shader compiler, built in: dkgl.cpp compiles on the console what the card doesn't have
        items += uam_items(f'{WORK}/uam')
        items += deko3d_items(f'{WORK}/deko3d')
    compile_all(items, jobs, 'runtime')
    return [o for _, o, _ in items]


DK_OWN = ('nx_banner_dk_open', 'nx_banner_dk_model', 'nx_banner_dk_frame', 'nx_banner_dk_close')  # banner_dk.cpp's, called by launch_switch.cpp


def one_nro_objects(objs, jobs):
    """--backend both on the Switch: the deko3d renderer added to the OpenGL build's objects, so one NRO has both and the screen before
    the game chooses (launch_switch.cpp, RENDERER_BOTH). Only gl_backend.cpp and dkgl.cpp differ between the two builds (-DDKGL), so:
    - deko3d's gl_backend.cpp, dkgl.cpp, its fixed shaders, uam and deko3d (the deko3d build's own objects, <work>/dk) are linked into
      one object (ld -r) where everything but gl_backend.cpp's own functions and variables is made local: its glad pointers and EGL
      calls, uam's Mesa and the C++ templates stay its own, apart from Mesa's in the OpenGL half;
    - gl_backend.cpp's functions, in both builds, are renamed __gl_<name> and __dk_<name>, and <name> itself is a thunk
      (renderer_thunks.S) that jumps to one or the other by nx_renderer_dk; its variables are the OpenGL build's, shared by both (the
      deko3d build's are made weak). Nothing else in the runtime calls OpenGL or EGL (checked here: every other object's undefined
      symbols). Returns the objects to link, the OpenGL gl_backend.cpp's replaced."""
    global DEFS
    one = f'{WORK}/one'
    os.makedirs(one, exist_ok=True)
    dk_defs = DEFS + ['-DDKGL', f'-I{ROOT}/third_party/deko3d/include']
    saved = DEFS
    DEFS = dk_defs
    try:
        flags = runtime_flags()
    finally:
        DEFS = saved
    dk_rt = f'{WORK}/dk/rt'
    os.makedirs(dk_rt, exist_ok=True)
    # (banner_dk.cpp: the start screen drawn by the GPU, a part of the deko3d half with functions of its own, kept global below)
    items = [(f'{PORT}/switch/{f}', obj_for(dk_rt, f'{PORT}/switch/{f}', ROOT), flags) for f in ('gl_backend.cpp', 'dkgl.cpp', 'banner_dk.cpp')]
    items.append((write_fixed_shaders(f'{dk_rt}/dk_fixed_shaders.cpp'), f'{dk_rt}/dk_fixed_shaders.cpp.o', flags))
    items += uam_items(f'{WORK}/dk/uam') + deko3d_items(f'{WORK}/dk/deko3d')
    compile_all(items, jobs, 'deko3d renderer (for the NRO with both)')
    dk_objs = [o for _, o, _ in items]
    gl_obj = next(o for o in objs if o.endswith('/switch_gl_backend.cpp.o'))
    dk_gl = dk_objs[0]

    def run(cmd):
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
        if r.returncode:
            sys.exit(f'{os.path.basename(cmd[0])} failed:\n' + r.stdout[-3000:])
        return r.stdout

    def exported(obj):  # gl_backend.cpp's own: global, defined, not weak. {name: 'T'|'B'|'D'|...}
        out = {}
        for line in run([A64 + 'nm' + EXE, '-g', '--defined-only', obj]).splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[1] not in 'WVwvu':
                out[parts[2]] = parts[1]
        return out
    gl_syms, dk_syms = exported(gl_obj), exported(dk_gl)
    if set(gl_syms) != set(dk_syms):
        sys.exit('the two builds of gl_backend.cpp export different symbols: ' + ' '.join(sorted(set(gl_syms) ^ set(dk_syms))[:10]))
    funcs = sorted(n for n, t in gl_syms.items() if t in 'Tt')
    data = sorted(n for n, t in gl_syms.items() if t not in 'Tt')
    # nothing but gl_backend.cpp may call OpenGL or EGL itself: in the NRO with both, such a call would always reach Mesa's
    for o in objs:
        if o == gl_obj:
            continue
        for line in run([A64 + 'nm' + EXE, '-u', o]).splitlines():
            n = line.split()[-1] if line.split() else ''
            if n.startswith(('glad_', 'egl', 'gladLoad')):
                sys.exit(f'{os.path.basename(o)} calls {n} itself: the NRO with both renderers needs every OpenGL call in gl_backend.cpp')
    newest = max(os.path.getmtime(o) for o in dk_objs + [gl_obj])
    part, gl_new, thunks_s, thunks_o = f'{one}/dk_part.o', f'{one}/gl_backend_gl.o', f'{one}/renderer_thunks.S', f'{one}/renderer_thunks.o'
    key = stamp(dk_objs + [gl_obj] + funcs + data + list(DK_OWN))
    if not (os.path.exists(thunks_o) and os.path.exists(thunks_o + '.cmd') and open(thunks_o + '.cmd').read() == key
            and os.path.getmtime(thunks_o) >= newest):
        if os.path.exists(thunks_o + '.cmd'):
            os.remove(thunks_o + '.cmd')
        with open(f'{one}/dk_objs.rsp', 'w', newline='\n') as f:
            f.write('\n'.join('"' + o + '"' for o in dk_objs))
        # (--force-group-allocation: no COMDAT groups left in it. uam's Mesa and the C++ templates are in groups named as Mesa's own are
        # in the OpenGL half, and the final link kept only one of each name: Mesa's vtables went with the deko3d half's, made local)
        run([A64 + 'ld' + EXE, '-r', '--force-group-allocation', '-o', f'{one}/dk_whole.o', f'@{one}/dk_objs.rsp'])
        with open(f'{one}/dk_rename.txt', 'w', newline='\n') as f:
            f.write(''.join(f'{n} __dk_{n}\n' for n in funcs))
        with open(f'{one}/dk_keep.txt', 'w', newline='\n') as f:
            f.write(''.join(f'__dk_{n}\n' for n in funcs) + ''.join(f'{n}\n' for n in data) + ''.join(f'{n}\n' for n in DK_OWN))
        with open(f'{one}/gl_rename.txt', 'w', newline='\n') as f:
            f.write(''.join(f'{n} __gl_{n}\n' for n in funcs))
        oc = A64 + 'objcopy' + EXE
        run([oc, f'--redefine-syms={one}/dk_rename.txt', f'{one}/dk_whole.o', f'{one}/dk_renamed.o'])
        run([oc, f'--keep-global-symbols={one}/dk_keep.txt'] + [f'--weaken-symbol={n}' for n in data] + [f'{one}/dk_renamed.o', part])
        run([oc, f'--redefine-syms={one}/gl_rename.txt', gl_obj, gl_new])
        lines = ['// made by tools/switch/build_switch.py (one_nro_objects): gl_backend.cpp\'s functions, each to the renderer chosen',
                 '    .section .data.nx_renderer_dk, "aw", %progbits', '    .global nx_renderer_dk', '    .type nx_renderer_dk, %object',
                 'nx_renderer_dk:', '    .byte 1', '    .size nx_renderer_dk, 1']
        for i, n in enumerate(funcs):
            lines += [f'    .section .text.nx_thunk_{i}, "ax", %progbits', '    .balign 4', f'    .global "{n}"', f'    .type "{n}", %function',
                      f'"{n}":', '    adrp x16, nx_renderer_dk', '    ldrb w16, [x16, :lo12:nx_renderer_dk]', f'    cbz w16, 1f',
                      f'    b "__dk_{n}"', f'1:  b "__gl_{n}"', f'    .size "{n}", . - "{n}"']
        open(thunks_s, 'w', newline='\n').write('\n'.join(lines) + '\n')
        run([A64 + 'gcc' + EXE] + ARCH + ['-c', thunks_s, '-o', thunks_o])
        open(thunks_o + '.cmd', 'w').write(key)
    print(f'deko3d renderer added: {len(funcs)} functions through thunks, {len(data)} variables shared', flush=True)
    return [gl_new if o == gl_obj else o for o in objs] + [part, thunks_o]


def deko3d_items(obj_dir):
    """third_party/deko3d's sources with its CMakeLists.txt's flags. Its debug build (DEBUG: every call checked, what's wrong with one said
    through the debug callback, dkgl.cpp's dk_error) unless DK_RELEASE=1, as with devkitPro's libdeko3dd.a before"""
    base = f'{ROOT}/third_party/deko3d'
    os.makedirs(obj_dir, exist_ok=True)
    variant = ['-DNDEBUG=1'] if os.environ.get('DK_RELEASE') == '1' else ['-DDEBUG=1']
    cmd = [A64 + 'g++' + EXE] + ARCH + ['-O2', '-g0', '-w', '-ffunction-sections', '-fno-rtti', '-fno-exceptions', '-std=gnu++17', '-D__DK_INTERNAL__',
                                        '-D__SWITCH__', f'-I{base}/include', f'-I{base}/generated', f'-I{base}/source', f'-I{base}/source/maxwell',
                                        f'-I{LIBNX}/include'] + variant
    srcs = sorted(glob.glob(f'{base}/source/*.cpp') + glob.glob(f'{base}/source/maxwell/*.cpp'))
    return [(s.replace('\\', '/'), f'{obj_dir}/' + os.path.relpath(s, base).replace('\\', '_').replace('/', '_') + '.o', cmd) for s in srcs]


def uam_items(obj_dir):
    """third_party/uam's sources (its sources.txt), with the flags its own release build has: C99 and C++ with RTTI (nouveau's code
    generator uses typeid), NDEBUG (its debug printing needs files uam leaves out), signed char as on the PC (x86), where uam is made and checked"""
    base = f'{ROOT}/third_party/uam'
    os.makedirs(obj_dir, exist_ok=True)
    lines = [l.strip() for l in open(f'{base}/sources.txt') if l.strip() and not l.startswith('#')]
    incs = [f'-I{base}/{l[2:]}' for l in lines if l.startswith('-I')] + [f'-I{base}/source']
    common = ARCH + ['-O2', '-g0', '-w', '-ffunction-sections', '-fsigned-char', '-D__SWITCH__', '-DNDEBUG', '-DDESKTOP', '-D_USE_MATH_DEFINES',
                     '-D_GNU_SOURCE', '-DHAVE_POSIX_MEMALIGN', '-DPACKAGE_STRING="uam 1.1.0"', f'-I{LIBNX}/include'] + incs
    items = []
    for s in [l for l in lines if not l.startswith('-I')] + ['source/uam_lib.cpp']:
        cpp = s.endswith('.cpp')
        cmd = [A64 + ('g++' if cpp else 'gcc') + EXE, '-std=gnu++17' if cpp else '-std=gnu99'] + common
        items.append((f'{base}/{s}', f'{obj_dir}/' + s.replace('/', '_') + '.o', cmd))
    return items


def build_game(name, gen_dir, jobs, opt):
    obj_dir = f'{GAME_WORK or WORK}/{name}/code'
    os.makedirs(obj_dir, exist_ok=True)
    flags = game_flags(gen_dir, opt)
    # guest.h has a prototype for every function of the game and nothing else, so its date changes whenever one function appears or
    # goes; a file is compiled again when its own text changes, which it does when a function it names appears or goes. Counting
    # guest.h's date compiled the whole game again each time (the largest: 557 files, 35 minutes, for 66 that had changed). The code
    # files no longer read it (gen.py's code_head); objects made when they did still name it in their .d, and table.c reads it, but
    # names every function itself.
    guest_h = (f'{gen_dir}/guest.h'.replace('\\', '/').lower(),)
    items = [(c.replace('\\', '/'), f'{obj_dir}/{os.path.basename(c)[:-2]}.o', flags, guest_h) for c in sorted(glob.glob(gen_dir + '/*.c'))]
    if not items:
        sys.exit(f'no C in {gen_dir}: run  python tools/win/build3ds.py gen <game>  first')
    wanted = {it[1] for it in items}
    for o in glob.glob(obj_dir + '/*.o'):  # a new generation can come in fewer files
        if o.replace('\\', '/') not in wanted:
            os.remove(o)

    # The longest first, by each file's last compile (its object is dated at the compile's start, obj.sums at its end; a file with no
    # object yet first of all), so the slowest don't start last with the other cores idle. The files are all about 1.5 MB, but one
    # takes 3 to 220 s in a build (one game, 2026-12-08: code_039 34 s on its own, its functions of 50 to 66 KB): their size says
    # nothing. From the day's measured times, a game's compile in this order: 863 -> 831 s, its Switch 2 build 453 -> 435 s,
    # another game 134 -> 127 s; the others within a few seconds. Only the order changes: the link takes the objects by name, as before.
    def last_took(it):
        try:
            return os.path.getmtime(it[1] + '.sums') - os.path.getmtime(it[1])
        except OSError:
            return float('inf')
    compile_all(sorted(items, key=last_took, reverse=True), jobs, 'game code')
    return sorted(wanted)


def link_inputs(cmd, objs):
    """what a link is made of besides what its objects hold: the command, the objects' names, and the compiler, the libraries and the
    specs file the command names, each by size and date"""
    files = [cmd[0]] + [a.split('=', 1)[1] for a in cmd if a.startswith('-specs=')]
    dirs = [a[2:] for a in cmd if a.startswith('-L')]
    for a in cmd:
        if a.startswith('-l'):
            files += [p for p in (f'{d}/lib{a[2:]}.a' for d in dirs) if os.path.exists(p)][:1]
    return stamp(cmd + objs + [f'{f} {os.path.getsize(f)} {os.path.getmtime(f)}' for f in files])


def link(name, objs):
    out = f'{WORK}/{name}'
    elf = f'{out}/{name}.elf'
    rsp = f'{out}/link.rsp'
    cmd = [A64 + 'g++' + EXE, f'-specs={LIBNX}/switch.specs', '-g0'] + ARCH + ['-Wl,--gc-sections', f'@{rsp}'] + LIBDIRS + GL_LIBS + [
                                                                           '-lnx', '-lm',
                                                                           f'-Wl,-Map,{out}/{name}.map', '-o', elf]
    # Nothing to link when the last link was of these objects, with this command and these libraries, and no object was compiled
    # since (compile_one dates an object at its compile's start, so one made after the ELF is newer than it). A build that changed
    # nothing then leaves the ELF and the NRO as they are, and nothing goes to the card again.
    key = link_inputs(cmd, objs)
    if os.path.exists(elf) and os.path.exists(elf + '.cmd') and open(elf + '.cmd').read() == key:
        t = os.path.getmtime(elf)
        if all(os.path.getmtime(o) <= t for o in objs):
            return elf
    if os.path.exists(elf + '.cmd'):  # (a link that fails or is stopped halfway leaves no ELF that passes for the last one)
        os.remove(elf + '.cmd')
    open(rsp, 'w', newline='\n').write('\n'.join('"' + o + '"' for o in objs))
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    if r.returncode:
        undefined = sorted({l.strip() for l in r.stdout.splitlines() if 'undefined reference' in l})
        sys.exit('the link failed:\n' + '\n'.join(undefined[:40] or r.stdout.splitlines()[-40:]))
    open(elf + '.cmd', 'w').write(key)
    return elf


def smdh_title(game_dir):
    """the English short title from the game's icon (exefs/icon.bin), for the Homebrew Menu"""
    p = f'{game_dir}/exefs/icon.bin'
    if not os.path.exists(p):
        p = f'{game_dir}/icon.bin'  # tools/extract_game.py leaves it beside code.bin
    try:
        d = open(p, 'rb').read()
        if d[:4] == b'SMDH':
            t = d[8 + 0x200 * 1:8 + 0x200 * 1 + 0x80].decode('utf-16-le').split('\0')[0]  # titles[1] is English
            return t.strip() or None
    except OSError:
        pass
    return None


def game_icon(game_dir, out_jpg):
    """the Homebrew Menu's 256x256 JPEG from the game's own 48x48 SMDH icon: 5x (nearest, as the pixel art it is) on its corner colour"""
    smdh = next((p for p in (f'{game_dir}/exefs/icon.bin', f'{game_dir}/icon.bin') if os.path.isfile(p)), None)
    if not smdh:
        return None
    try:
        from PIL import Image
        sys.path.insert(0, ROOT + '/tools')
        import make_game_title
        px = make_game_title.icon_pixels(smdh)
    except Exception as e:  # no PIL: libnx's default icon
        print(f'no icon from the game ({e})', flush=True)
        return None
    small = Image.new('RGB', (48, 48))
    small.putdata([px[y][x] for y in range(48) for x in range(48)])
    big = small.resize((240, 240), Image.NEAREST)
    canvas = Image.new('RGB', (256, 256), px[0][0])
    canvas.paste(big, (8, 8))
    canvas.save(out_jpg, 'JPEG', quality=95)
    return out_jpg


def game_names(game_dir):
    """the game's long name and publisher (SMDH), for the Homebrew Menu"""
    smdh = next((p for p in (f'{game_dir}/exefs/icon.bin', f'{game_dir}/icon.bin') if os.path.isfile(p)), None)
    if not smdh:
        return '', ''
    sys.path.insert(0, ROOT + '/tools')
    import make_game_title
    return make_game_title.smdh_names(smdh)


def game_version(game_dir):
    """the game's version text for the Homebrew Menu, such as "1.1.7":
    - the game folder's version.txt (its first line), when the user wrote one: the 3DS keeps no version text of its own;
    - else, with an update in the folder (update_title.bin, am's title info, the title version at byte 16), that number split
      the way the 3DS splits it: major (6 bits), minor (6 bits), micro (4 bits). Nintendo's updates seldom follow it
      (an update's version can read 34.30.0), so version.txt is the way to the version the game shows;
    - else 1.0.0, the base game"""
    try:
        with open(f'{game_dir}/version.txt', encoding='utf-8-sig') as f:
            t = f.readline().strip()
        if t:
            return t[:15]  # (the NACP's display version holds 16 bytes with its end)
    except OSError:
        pass
    try:
        d = open(f'{game_dir}/update_title.bin', 'rb').read()
        if len(d) >= 18:
            v = struct.unpack_from('<H', d, 16)[0]
            return '%d.%d.%d' % (v >> 10, (v >> 4) & 0x3F, v & 0xF)
    except OSError:
        pass
    return '1.0.0'


def own_icon(path, out_jpg):
    """a picture of the user's for the Homebrew Menu (JPEG, PNG, BMP, WebP, any size): a 256x256 JPEG, the picture scaled to fill it and
    cut to the middle. One that is a 256x256 JPEG already goes as it is"""
    try:
        from PIL import Image
    except ImportError:
        return path  # (no PIL: as given; elf2nro takes a 256x256 JPEG)
    im = Image.open(path)
    if im.format == 'JPEG' and im.size == (256, 256) and im.mode == 'RGB':
        return path
    im = im.convert('RGBA')
    back = Image.new('RGBA', im.size, (0, 0, 0, 255))
    im = Image.alpha_composite(back, im).convert('RGB')
    k = 256 / min(im.size)
    im = im.resize((max(256, round(im.width * k)), max(256, round(im.height * k))), Image.LANCZOS)
    x, y = (im.width - 256) // 2, (im.height - 256) // 2
    im.crop((x, y, x + 256, y + 256)).save(out_jpg, 'JPEG', quality=95)
    return out_jpg


def make_nro(name, elf, title, icon, version, author='3ds-nx'):
    out = f'{WORK}/{name}'
    nacp, nro = f'{out}/{name}.nacp', f'{out}/{name}.nro'
    icon = icon or (LIBNX + '/default_icon.jpg' if os.path.exists(LIBNX + '/default_icon.jpg') else None)
    # (made of the ELF, by its date, the names and the icon's picture: the same ones give the NRO there is)
    with open(icon, 'rb') if icon else open(os.devnull, 'rb') as f:
        key = stamp([title, author, version, str(os.path.getmtime(elf)), hashlib.sha1(f.read()).hexdigest(), 'nacp utf-8'])  # (the last: NROs made before the UTF-8 names, made again)
    if os.path.exists(nro) and os.path.exists(nro + '.cmd') and open(nro + '.cmd').read() == key:
        print(f'{nro}: {os.path.getsize(nro) >> 20} MB (the one there was: nothing it is made of changed)')
        return nro
    if os.path.exists(nro + '.cmd'):
        os.remove(nro + '.cmd')
    r = subprocess.run([TOOLS + 'nacptool' + EXE, '--create', title, author, version, nacp], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode:
        sys.exit(r.stdout)
    # The title and author in UTF-8, which the homebrew menu reads: nacptool gets its arguments in Windows' ANSI code page, and
    # "game P game P" came out with a lone 0xe9 byte for the é (its Switch 2 NRO, 2026-12-08). Each of the 16 languages' entries
    # (0x300 bytes: the name in 0x200, the author in 0x100) is written again here.
    with open(nacp, 'r+b') as f:
        data = bytearray(f.read())
        for i in range(16):
            for text, at, room in ((title, i * 0x300, 0x200), (author, i * 0x300 + 0x200, 0x100)):
                b = text.encode('utf-8')[:room - 1]
                while b and (b[-1] & 0xc0) == 0x80:  # (not a character cut in two)
                    b = b[:-1]
                if b and b[-1] >= 0xc0:
                    b = b[:-1]
                data[at:at + room] = b + bytes(room - len(b))
        f.seek(0)
        f.write(data)
    cmd = [TOOLS + 'elf2nro' + EXE, elf, nro, f'--nacp={nacp}']
    if icon:
        cmd.append(f'--icon={icon}')
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode:
        sys.exit(r.stdout)
    open(nro + '.cmd', 'w').write(key)
    print(f'{nro}: {os.path.getsize(nro) >> 20} MB')
    return nro


def link_or_copy(src, dst):
    if os.path.exists(dst):
        if os.path.getsize(dst) == os.path.getsize(src) and os.path.getmtime(dst) >= os.path.getmtime(src):
            return
    try:
        same_drive = os.stat(src).st_dev == os.stat(os.path.dirname(os.path.abspath(dst))).st_dev
    except OSError:
        same_drive = False
    if not same_drive:
        card_copy.room(dst, os.path.getsize(src))  # (before the old one goes: a card without the room keeps the file it had)
    if os.path.exists(dst):
        os.remove(dst)
    try:
        os.link(src, dst)  # romfs.bin can be gigabytes: a hard link when the card's folder is on the same drive
    except OSError:
        try:
            shutil.copy2(src, dst)
        except OSError:
            try:
                os.remove(dst)  # (half a RomFS on the card: the game would start and stop where its files end)
            except OSError:
                pass
            raise


def lay_out_sd(sd, name, nro, game_dir):
    """the card's folders: the NRO for the Homebrew Menu, and the game's own files where the frontend looks for them"""
    os.makedirs(f'{sd}/switch/3ds-nx', exist_ok=True)
    # (the Switch 2's beside the Switch's, under its own name: the game's files are the same for both)
    # Only what changed is written (card_copy.py): the NRO is 20 to 200 MB, and a card takes that at a few MB a second
    card_copy.copy(nro, f'{sd}/switch/3ds-nx/{name}{"-switch2" if TARGET == "switch2" else "-dk" if BACKEND == "deko3d" else ""}.nro')
    if BACKEND == 'deko3d' or ONE:
        import dk_shaders
        dk_shaders.card_folder(sd)  # (one another compiler filled moved aside: 3ds-nx/dksh-old-<n>)
        # The shaders every game needs (port/switch/dksh) are not copied to the card: they are in the NRO (write_fixed_shaders), where
        # dkgl.cpp looks before the card. Copied as loose files they were never read, and only grew the card's folder (2026-12-08).
    gd = f'{sd}/3ds-nx/games/{name}'
    os.makedirs(gd + '/exefs', exist_ok=True)
    # your own screen layouts (tools/switch/layouts.py, made in the window): the game's layouts.txt as they are now
    import layouts
    n = layouts.sync_game(game_dir)
    if n is not None:
        print(f'layouts of your own: {n}', flush=True)
    # the game's files, an update's RomFS (update_romfs.bin) and DLC (dlc_contents.bin, dlc_<n>...): flat, as fs.cpp opens them
    for f in glob.glob(game_dir + '/*'):
        b = os.path.basename(f)
        if os.path.isfile(f) and (b.endswith(('.bin', '.romfs')) or b.startswith('dlc_') or b in ('info.json', 'render.txt', 'layouts.txt')):  # (layouts.txt: the game's own screen layouts, layouts_switch.h)
            link_or_copy(f, f'{gd}/{b}')
    for f in glob.glob(f'{game_dir}/exefs/*'):
        if os.path.isfile(f):
            link_or_copy(f, f'{gd}/exefs/{os.path.basename(f)}')
    # system_archives/<title id>.romfs: the 3DS's shared font, Mii data, bad-word list. The game's own, or the ones imported for every game
    # (games/system_archives, as the window's "3DS system files" and the builder keep them): game P game P stops without the font,
    # game K game K without the Mii data
    shared = ROOT + '/games/system_archives'
    archives = f'{game_dir}/system_archives' if glob.glob(f'{game_dir}/system_archives/*.romfs') else shared
    for f in glob.glob(f'{archives}/*.romfs'):
        os.makedirs(f'{gd}/system_archives', exist_ok=True)
        link_or_copy(f, f'{gd}/system_archives/{os.path.basename(f)}')
    # the runtime reads the title and regions from exefs/icon.bin (loader.cpp); tools/extract_game.py leaves it beside code.bin
    if os.path.exists(f'{game_dir}/icon.bin') and not os.path.exists(f'{gd}/exefs/icon.bin'):
        link_or_copy(f'{game_dir}/icon.bin', f'{gd}/exefs/icon.bin')
    # and the 3D banner with its jingle, for the screen before the game (launch_switch.cpp): the same
    if os.path.exists(f'{game_dir}/banner.bin') and not os.path.exists(f'{gd}/exefs/banner.bin'):
        link_or_copy(f'{game_dir}/banner.bin', f'{gd}/exefs/banner.bin')
    if not os.path.exists(f'{gd}/exefs/banner.bin'):
        print("  no banner.bin among the game's files: the screen before the game shows its icon, without the jingle "
              '(extract the game again to get it)')
    # what a mod gave for the card rather than the build (builder/mods.py: a texture pack under 3ds-nx/textures/<title id>/)
    extra = 0
    for base, _dirs, files in os.walk(f'{game_dir}/card'):
        for f in files:
            src = os.path.join(base, f)
            dst = os.path.join(sd, os.path.relpath(src, f'{game_dir}/card'))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            link_or_copy(src, dst)
            extra += 1
    if extra:
        print(f'  mods for the card: {extra} files (texture packs: 3ds-nx/textures/)')
    os.makedirs(f'{sd}/3ds-nx/saves', exist_ok=True)
    print(f'SD card layout in {sd}: copy its switch/ and 3ds-nx/ folders to the card\'s root')
    if not os.path.isdir(f'{gd}/system_archives'):
        print(f'  (no 3DS system files: games that load the shared font or Mii data stop without them. Import yours with the window\'s '
              f'"3DS system files" (3ds-nx.bat), or put <title id>.romfs files in {shared})')


def learn_missing(game_dir, sd):
    """the code the console met and had no recompiled code for (core.cpp's dispatch_miss writes <card>/3ds-nx/saves/<title id>/
    missing_functions.txt), added to the game's functions.txt: this build then recompiles to C with it, so each address costs one run.
    Returns how many were new."""
    import json
    try:
        info = json.load(open(f'{game_dir}/info.json'))
        tid = info['program_id'].lower()
        size = struct.unpack_from('<I', open(f'{game_dir}/exheader.bin', 'rb').read(0x40), 0x18)[0]
    except (OSError, KeyError, ValueError, struct.error):
        return 0
    root = os.path.abspath(sd + os.sep if len(sd) == 2 and sd[1] == ':' else sd)
    return learn_missing_file(game_dir, os.path.join(root, '3ds-nx', 'saves', tid, 'missing_functions.txt'))


def learn_missing_file(game_dir, met):
    """learn_missing with the console's list as a file anywhere (the window fetches it over the network too)"""
    import json
    try:
        info = json.load(open(f'{game_dir}/info.json'))
        size = struct.unpack_from('<I', open(f'{game_dir}/exheader.bin', 'rb').read(0x40), 0x18)[0]
    except (OSError, KeyError, ValueError, struct.error):
        return 0
    if not os.path.isfile(met):
        return 0
    path = f'{game_dir}/functions.txt'
    known = set()
    if os.path.isfile(path):
        known = {int(x, 16) for x in open(path).read().split()}
    # the program's text (CRO code goes through cro_entries.py), and the code a mod added in the data segment (info.json's
    # "extra_texts", builder/mods.py): an address there was dropped, and another code mod's 0x005c79f0 would have stopped the
    # game at every build (2026-12-08). Two builds of one title (a game and its modded copy) share the card's list: each takes
    # only what lies in its own code
    code = [(0x100000, 0x100000 + size)] + [(e['addr'], e['addr'] + e['size']) for e in info.get('extra_texts', ())]
    got, outside = set(), 0
    for x in open(met).read().split():
        try:
            a = int(x, 16)
        except ValueError:
            continue
        if any(lo <= a & ~1 < hi for lo, hi in code):
            got.add(a)
        elif a:
            outside += 1
    if outside:
        print(f'{outside} addresses in {met} are outside the code of this game (another build of the same title, or a jump gone wrong): not added', flush=True)
    new = got - known
    if new:
        with open(path, 'w', newline='\n') as f:
            f.writelines(f'0x{a:08x}\n' for a in sorted(known | new))
        print(f'{len(new)} addresses the console met without code, from {met}, added to functions.txt: ' +
              ' '.join(f'{a:08x}' for a in sorted(new)[:12]) + (' ...' if len(new) > 12 else ''), flush=True)
    return len(new)


_step_at = time.time()


def step_done(what):
    """one line a step with the seconds it took, so a build's log says where its time went"""
    global _step_at
    now = time.time()
    print(f'[time] {what}: {now - _step_at:.1f} s', flush=True)
    _step_at = now


FIRST_FUNCTION = re.compile(rb'^void [ft]_[0-9a-f]{8}\(CPU \*c, u32 entry\) \{', re.M)


def what_compiles(name, data):
    """the hash of what a generated file compiles to code from: a code file's functions, from the first one on. What stands before
    them is its include and prototypes, which compile to nothing: a file made when each began with guest.h (every function's
    prototype) and the same file with its own prototypes (gen.py's code_head) give the same object, byte for byte (checked on
    every file of a small game and a spread of a large one's, 2026-12-05). Any other file: all of it."""
    m = FIRST_FUNCTION.search(data) if name.startswith('code_') and name.endswith('.c') else None
    return hashlib.sha1(data[m.start():] if m else data).digest()


def c_files(gen_dir):
    """each C file and header of a generated folder: its date and the hash of what it compiles from (what_compiles)"""
    out = {}
    for f in glob.glob(gen_dir + '/*.[ch]'):
        with open(f, 'rb') as fh:
            out[os.path.basename(f)] = (os.stat(f).st_mtime_ns, what_compiles(os.path.basename(f), fh.read()))
    return out


def keep_dates(gen_dir, before):
    """The recompiler writes every file again; one that came out as it was gets its date back, so gcc doesn't compile it again (the
    game's code is most of a build's time: compile_one goes by dates). Not table.c: its date says when the C was last made (need_gen).
    Returns (files the same, files in all)."""
    same = n = 0
    for f in glob.glob(gen_dir + '/*.[ch]'):
        n += 1
        was = before.get(os.path.basename(f))
        if not was or os.path.basename(f) == 'table.c':
            continue
        with open(f, 'rb') as fh:
            if what_compiles(os.path.basename(f), fh.read()) != was[1]:
                continue
        os.utime(f, ns=(was[0], was[0]))
        same += 1
    return same, n


def regenerate(game_dir, name, gen, full=False):
    """The game's C made again when its entries (functions.txt) or the recompiler are newer than it: build3ds.py's own steps (Game,
    need_gen, do_gen), without its check for the PC's toolchain, which recompiling to C doesn't need (only Python). The Switch build
    uses the mixed C (fast code, the video decoder's range the safe way), as build3ds.py --mixed makes it.
    When only the entries changed, and by a few, just those functions are written (patch_entries.py): one new file and the table to
    compile instead of the whole game again. `full` (--full-gen) makes everything again regardless."""
    sys.path.insert(0, ROOT + '/tools/win')
    saved = dict(os.environ)
    import build3ds
    # (build3ds.py sets DEVKITPRO to the Wii U toolchain's copy when it's imported: the link here then looked for switch.ld there)
    os.environ.clear()
    os.environ.update(saved)
    g = build3ds.Game(name, game_dir)
    if gen in (None, 'gen_mixed'):
        g.mixed()
    if gen and g.gen != gen:  # an explicit --gen that this game's analysis wouldn't pick: use it as it is
        return
    # gen.py's RECOMP_PROBE (a debugging aid) is in the C it writes: the C is made again whenever it changes, coming or going, so a
    # build after a probed one never keeps the probes
    probes = os.environ.get('RECOMP_PROBE', '')
    probes_mark = f'{g.gen_dir}/probes.txt'
    if probes != (open(probes_mark).read() if os.path.isfile(probes_mark) else ''):
        full = True
    if build3ds.code_changed(g):  # (the game's code itself changed: all of it made again, not patched with the new entries)
        full = True
    if not full and not build3ds.need_gen(g):
        return
    table = f'{g.gen_dir}/table.c'
    if not full and os.path.isfile(table) and not any(os.path.getmtime(f) > os.path.getmtime(table) for f in build3ds.recompiler_sources()):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import patch_entries
        if patch_entries.patch(game_dir, log=lambda m: print(m, flush=True)) is not None:
            return
    print(f'recompiling the game to C ({g.gen}): its entries or the recompiler changed', flush=True)
    before = c_files(g.gen_dir) if os.path.isdir(g.gen_dir) else {}
    t = time.time()
    build3ds.do_gen(g, None)
    took = time.time() - t
    if probes:
        open(probes_mark, 'w').write(probes)
    elif os.path.isfile(probes_mark):
        os.remove(probes_mark)
    same, n = keep_dates(g.gen_dir, before)
    print(f'[time] the recompiler alone: {took:.1f} s; {same} of {n} files came out as they were (not compiled again)', flush=True)


def ask(prompt):
    """a line from the console, or "" with none to read (Windows calls NUL a terminal: isatty() is true for "< NUL")"""
    try:
        return input(prompt).strip()
    except (EOFError, OSError):
        return ''


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('game', help='the game folder: games/<name>')
    ap.add_argument('--gen', help='which generated C to use (default: gen_mixed, gen_abi or gen_safe, the first there)')
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 4)
    ap.add_argument('--opt', default='-O2', help='optimisation for the game code (default -O2; the A57 has 48 KB of instruction cache a core)')
    ap.add_argument('--sd', help='also lay the files out for the SD card in this folder')
    ap.add_argument('--title', help="the Homebrew Menu's name (default: the game's own, from its icon)")
    ap.add_argument('--icon', help="a picture for the Homebrew Menu, JPEG, PNG, BMP or WebP of any size, made 256x256 (default: the game's own icon)")
    ap.add_argument('--version', help="(not for releases) the Homebrew Menu's version text instead of the game's: its version.txt, "
                                      "else its update's title version as major.minor.micro, else 1.0.0; and the renderer")
    ap.add_argument('--work', help='where objects go (default build_switch/; THREEDS_NX_WORK too)')
    ap.add_argument('--target', default='switch', choices=('switch', 'switch2'),
                    help='switch (the default), or switch2: an NRO for the Switch 2, built with ounce-devkit (objects in <work>/switch2)')
    ap.add_argument('--backend', default='gl', choices=('gl', 'deko3d', 'both', 'zink'),
                    help='gl (the default: OpenGL, Mesa), or deko3d: the same backend over deko3d, shaders compiled on the PC '
                         '(objects in <work>/dk, the NRO <name>-dk.nro), or both: the two NROs, and the screen before the game '
                         'chooses between them. Switch 2: gl, zink and both are one NRO, <name>-switch2.nro, with both of its '
                         'renderers in it (Zink on the GPU, the software rasterizer)')
    ap.add_argument('--start-view', default='banner', choices=('banner', 'icon'),
                    help="what the screen before the game shows until the player chooses in the game's menu: the game's 3D banner "
                         "(the default; its icon when the game has none), or its icon. The banner's jingle plays with either")
    ap.add_argument('--no-gen', action='store_true', help="don't recompile the game to C even if its entries changed")
    ap.add_argument('--full-gen', action='store_true',
                    help="recompile the whole game to C again even when only a few entries are new (those alone are added otherwise)")
    ap.add_argument('--no-shaders', action='store_true',
                    help="deko3d: don't compile the game's shaders on this PC (dk_shaders.py prepare): the console then compiles each the "
                         "first time it appears, a stutter each")
    args = ap.parse_args()
    global JOBS, START_VIEW
    JOBS = args.jobs
    START_VIEW = args.start_view
    if args.work:
        global WORK
        WORK = os.path.abspath(args.work).replace('\\', '/')
    set_target(args.target)
    if args.backend == 'both' and args.target == 'switch2':
        print('--backend both: the Switch 2 has one NRO, with both of its renderers in it (the GPU through Zink, and the software rasterizer)', flush=True)
        args.backend = 'gl'
    global ONE
    if args.backend == 'both' and args.target == 'switch' and not os.environ.get('THREEDS_NX_TWO_NROS'):
        ONE = True  # one NRO with both renderers (one_nro_objects): the OpenGL build, deko3d's renderer added
        args.backend = 'gl'
    if args.backend == 'both':  # (THREEDS_NX_TWO_NROS=1: each renderer's NRO, as before; the game's code compiled once for both)
        rest = [a for a in sys.argv[1:] if a != 'both']
        i = rest.index('--backend')
        del rest[i]
        for b in ('gl', 'deko3d'):
            print(f'==== {b}', flush=True)
            r = subprocess.run([sys.executable, '-u', os.path.abspath(__file__)] + rest + ['--backend', b], env=dict(os.environ, THREEDS_NX_BOTH='1'))
            if r.returncode:
                sys.exit(r.returncode)
        name = os.path.basename(os.path.abspath(args.game).rstrip('/').rstrip(chr(92)))
        ready = f'{os.path.abspath(args.work) if args.work else WORK}/{name}/sd'.replace(chr(92), '/')
        if not args.sd and sys.stdin.isatty():
            got = ask("Type the SD card's drive or folder to copy everything there now (Enter: leave it on this PC): ")
            if got:
                sd = os.path.abspath(got + os.sep if len(got) == 2 and got[1] == ':' else got)
                shutil.copytree(ready, sd, dirs_exist_ok=True)
                print(f'copied {ready} onto {sd}')
        return
    global GAME_WORK, GAME_DEFS
    GAME_WORK, GAME_DEFS = WORK, list(DEFS)
    set_backend(args.backend)

    if not os.path.exists(A64 + 'gcc' + EXE):
        sys.exit(f'no devkitA64 at {DKP}: install devkitPro with the switch-dev group (https://devkitpro.org/wiki/Getting_Started), or set DEVKITPRO')
    game_dir = os.path.abspath(args.game).replace('\\', '/')
    name = os.path.basename(game_dir.rstrip('/'))
    for f in ('exheader.bin', 'code.bin'):
        if not os.path.exists(f'{game_dir}/{f}'):
            sys.exit(f'no {f} in {game_dir}: extract the game first (tools/extract_game.py)')
    build_kind(game_dir, name)
    if not args.no_gen:
        # One game to C at a time among builds running at once (the window's queue): the recompiler already takes every core and
        # gigabytes, and three side by side filled 16 GB and ran ~100 times slower (2026-12-07). gcc's part still runs side by side.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import build_lock
        with build_lock.held(os.path.join(tempfile.gettempdir(), '3ds-nx-tools', 'recompiler.lock'),
                             'waiting for another build to finish turning its game into C (one at a time: each takes every core)'):
            if args.sd:
                learn_missing(game_dir, args.sd)
            regenerate(game_dir, name, args.gen, args.full_gen)
    step_done('the game to C (entries learnt, recompiled or patched)')
    gen = args.gen or next((g for g in ('gen_mixed', 'gen_abi', 'gen_safe') if os.path.isdir(f'{game_dir}/{g}')), 'gen_abi')
    gen_dir = f'{game_dir}/{gen}'
    if not os.path.isdir(gen_dir):
        sys.exit(f'no {gen_dir}: the game has no recompiled C (python tools/win/build3ds.py gen {name})')

    if not os.path.isfile(f'{game_dir}/functions.txt'):
        print(f'warning: no functions.txt in {game_dir}: code reached only by hand-written jumps (video decoders) will be missing, and the '
              f'game stops there. Run  tools/find_entries.py {game_dir} --write  and  tools/cro_entries.py {game_dir}  (this build recompiles to C again by itself).', flush=True)
    os.makedirs(f'{WORK}/{name}', exist_ok=True)
    # (the runtime's objects are every game's: another build at the same time waits for these, build_lock.py)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import build_lock
    with build_lock.held(f'{WORK}/runtime.lock', 'waiting for another build to finish the runtime it shares with this one'):
        objs = build_runtime(name, args.jobs)
        if ONE:
            objs = one_nro_objects(objs, args.jobs)
    step_done('runtime compiled')
    objs += build_game(name, gen_dir, args.jobs, args.opt)
    step_done("the game's C compiled")
    elf = link(name, objs)
    long_name, publisher = game_names(game_dir)
    icon = own_icon(args.icon, f'{WORK}/{name}/own_icon.jpg') if args.icon else game_icon(game_dir, f'{WORK}/{name}/icon.jpg')
    # The version: the game's, and on the Switch which renderer this NRO is (each its own NRO there), so the Homebrew Menu tells them
    # apart. The author: the game's publisher as its icon names it, never changed (the title and icon can be).
    version = args.version or game_version(game_dir) + ('' if ONE or TARGET == 'switch2' else ' (deko3d)' if BACKEND == 'deko3d' else ' (OpenGL)')
    nro = make_nro(name, elf, args.title or long_name or smdh_title(game_dir) or name, icon, version, publisher or '3ds-nx')
    step_done('linked, the NRO made')
    def card(got):  # ("I:" alone would be that drive's current folder: a bare drive is its root)
        return os.path.abspath(got + os.sep if len(got) == 2 and got[1] == ':' else got).replace('\\', '/')
    sd = card(args.sd) if args.sd else None
    shaders = None
    if (BACKEND == 'deko3d' or ONE) and not args.no_shaders:
        # every shader the game's files show, compiled here once: the console then finds them in its pack instead of compiling each
        # as it first appears (a stutter each). Kept in the work folder between builds: a later build compiles only what changed.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import dk_shaders
        print("shaders: making and compiling what the game's files show (the first time for a game takes several minutes)", flush=True)
        shaders = f'{WORK}/{name}/dksh'
        dk_shaders.prepare(game_dir, shaders, jobs=max(args.jobs, 4), card=sd)  # (a card's runs add what they met: fs_keys.bin)
        step_done('shaders made and compiled')
    # Everything for the card, laid out as it is, on this PC: pasted onto the card's root it's ready. The game's files are hard links
    # (no second copy of a romfs); the shaders are the game's own pack (3ds-nx/cache/<title id>/shaders.bin), so pasting it over a card
    # replaces nothing the console compiled itself, or another game's. One folder for both renderers' NROs (--backend both).
    # (the Switch 2's in the Switch's folder: its NRO is <name>-switch2.nro, the game's files the same, so one paste serves both consoles)
    ready = f'{(GAME_WORK or WORK)[:-len("/switch2")] if TARGET == "switch2" else GAME_WORK or WORK}/{name}/sd'
    lay_out_sd(ready, name, nro, game_dir)
    if shaders:
        dk_shaders.install(shaders, ready, game_dir)
    print(f'ready for the card: paste the switch and 3ds-nx folders in {ready} onto its root', flush=True)
    if not sd and sys.stdin.isatty() and not os.environ.get('THREEDS_NX_BOTH'):  # (both: asked once, after the second)
        got = ask("Or type the SD card's drive or folder to copy them there now (Enter: leave them on this PC): ")
        if got:
            sd = card(got)
    if sd:
        lay_out_sd(sd, name, nro, game_dir)
        if shaders:
            dk_shaders.install(shaders, sd, game_dir)
    step_done('laid out for the card' + (' and copied onto it' if sd else ''))
    if shaders:
        print(dk_shaders.STUTTER_NOTE)


if __name__ == '__main__':
    main()
