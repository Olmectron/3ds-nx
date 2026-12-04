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
import glob
import hashlib
import os
import re
import shutil
import subprocess
import sys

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


def renderer_id():
    """which renderer this build is, for the screen before the game (port/switch/launch_switch.cpp's k_renderers): its file alone gets it"""
    return 'dk' if BACKEND == 'deko3d' else 'gl'


def runtime_flags(game_name=None):
    """the runtime's compile line. Only frontend_switch.cpp takes the game's name: with it on every file, each game compiled the whole
    runtime again (250 files) instead of sharing it"""
    return ([A64 + 'g++' + EXE] + ARCH + DEFS + INC + ['-std=gnu++20', '-O2', '-g0', '-w', '-ffunction-sections', '-fno-strict-aliasing',
                                                       '-include', f'{PORT}/switch/shim.h'] +
            ([f'-DRECOMP_GAME_NAME="{game_name}"'] if game_name else []))


GAME_WORK = None  # where the game's code is compiled: the target's folder, the same for gl and deko3d (main sets it)
GAME_DEFS = None


def game_flags(gen_dir, opt):
    # as on the other hosts: floating point that matches a 3DS, and the lowering's casts
    return [A64 + 'gcc' + EXE] + ARCH + (GAME_DEFS or DEFS) + [opt, '-ffp-contract=off', '-fno-math-errno', '-fno-strict-aliasing', '-std=gnu11', '-w',
                                                f'-I{PORT}', f'-I{RT}', f'-I{gen_dir}']


def stamp(cmd):
    return hashlib.sha1('\0'.join(cmd).encode()).hexdigest()


def compile_one(src, obj, cmd):
    """recompiles when the source, a header it read (the .d file) or the command line changed"""
    dep, key = obj[:-2] + '.d', obj + '.cmd'
    full = cmd + ['-MMD', '-MF', dep, '-c', src, '-o', obj]
    if os.path.exists(obj) and os.path.exists(key) and open(key).read() == stamp(full) and os.path.exists(dep):
        t = os.path.getmtime(obj)
        text = open(dep, errors='replace').read().replace('\\\n', ' ')
        # (the target's own path has a colon on Windows, C:/...: what follows the first colon AND a space or a line's end are the files)
        deps = re.split(r':(?=\s)', text, maxsplit=1)[-1].split()
        if all(os.path.exists(d) and os.path.getmtime(d) <= t for d in deps if d != '\\'):
            return None
    r = subprocess.run(full, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    if r.returncode:
        return f'{os.path.basename(src)}:\n{r.stdout[-3000:]}'
    open(key, 'w').write(stamp(full))
    return None


def compile_all(items, jobs, what):
    print(f'{what}: {len(items)} files', flush=True)
    failed = []
    with concurrent.futures.ThreadPoolExecutor(jobs) as ex:
        futs = {ex.submit(compile_one, *it): it for it in items}
        for i, f in enumerate(concurrent.futures.as_completed(futs), 1):
            err = f.result()
            if err:
                failed.append(err)
                print(err, flush=True)
            if i % 200 == 0:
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
            f = flags + [f'-DRENDERER_ID="{renderer_id()}"']
        items.append((s, o, f))
    if BACKEND == 'deko3d':  # uam, the deko3d shader compiler, built in: dkgl.cpp compiles on the console what the card doesn't have
        items += uam_items(f'{WORK}/uam')
        items += deko3d_items(f'{WORK}/deko3d')
    compile_all(items, jobs, 'runtime')
    return [o for _, o, _ in items]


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
    items = [(c.replace('\\', '/'), f'{obj_dir}/{os.path.basename(c)[:-2]}.o', flags) for c in sorted(glob.glob(gen_dir + '/*.c'))]
    if not items:
        sys.exit(f'no C in {gen_dir}: run  python tools/win/build3ds.py gen <game>  first')
    wanted = {o for _, o, _ in items}
    for o in glob.glob(obj_dir + '/*.o'):  # a new generation can come in fewer files
        if o.replace('\\', '/') not in wanted:
            os.remove(o)
    compile_all(items, jobs, 'game code')
    return sorted(wanted)


def link(name, objs):
    out = f'{WORK}/{name}'
    elf = f'{out}/{name}.elf'
    rsp = f'{out}/link.rsp'
    open(rsp, 'w', newline='\n').write('\n'.join('"' + o + '"' for o in objs))
    cmd = [A64 + 'g++' + EXE, f'-specs={LIBNX}/switch.specs', '-g0'] + ARCH + ['-Wl,--gc-sections', f'@{rsp}'] + LIBDIRS + GL_LIBS + [
                                                                           '-lnx', '-lm',
                                                                           f'-Wl,-Map,{out}/{name}.map', '-o', elf]
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    if r.returncode:
        undefined = sorted({l.strip() for l in r.stdout.splitlines() if 'undefined reference' in l})
        sys.exit('the link failed:\n' + '\n'.join(undefined[:40] or r.stdout.splitlines()[-40:]))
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


def make_nro(name, elf, title, icon, version, author='3ds-nx'):
    out = f'{WORK}/{name}'
    nacp, nro = f'{out}/{name}.nacp', f'{out}/{name}.nro'
    r = subprocess.run([TOOLS + 'nacptool' + EXE, '--create', title, author, version, nacp], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode:
        sys.exit(r.stdout)
    cmd = [TOOLS + 'elf2nro' + EXE, elf, nro, f'--nacp={nacp}']
    icon = icon or (LIBNX + '/default_icon.jpg' if os.path.exists(LIBNX + '/default_icon.jpg') else None)
    if icon:
        cmd.append(f'--icon={icon}')
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode:
        sys.exit(r.stdout)
    print(f'{nro}: {os.path.getsize(nro) >> 20} MB')
    return nro


def link_or_copy(src, dst):
    if os.path.exists(dst):
        if os.path.getsize(dst) == os.path.getsize(src) and os.path.getmtime(dst) >= os.path.getmtime(src):
            return
        os.remove(dst)
    try:
        os.link(src, dst)  # romfs.bin can be gigabytes: a hard link when the card's folder is on the same drive
    except OSError:
        shutil.copy2(src, dst)


def lay_out_sd(sd, name, nro, game_dir):
    """the card's folders: the NRO for the Homebrew Menu, and the game's own files where the frontend looks for them"""
    os.makedirs(f'{sd}/switch/3ds-nx', exist_ok=True)
    # (the Switch 2's beside the Switch's, under its own name: the game's files are the same for both)
    shutil.copy2(nro, f'{sd}/switch/3ds-nx/{name}{"-switch2" if TARGET == "switch2" else "-dk" if BACKEND == "deko3d" else ""}.nro')
    if BACKEND == 'deko3d':  # the shaders every game needs, compiled (tools/switch/dk_shaders.py fixed): dkgl.cpp finds them by their text's hash
        os.makedirs(f'{sd}/3ds-nx/dksh', exist_ok=True)
        fixed = glob.glob(f'{PORT}/switch/dksh/*.dksh')
        for f in fixed:
            shutil.copy2(f, f'{sd}/3ds-nx/dksh/{os.path.basename(f)}')
        if not fixed:
            print(f'  (no compiled shaders in {PORT}/switch/dksh: run  python tools/switch/dk_shaders.py fixed  first, or the screen stays black)')
    gd = f'{sd}/3ds-nx/games/{name}'
    os.makedirs(gd + '/exefs', exist_ok=True)
    # the game's files, an update's RomFS (update_romfs.bin) and DLC (dlc_contents.bin, dlc_<n>...): flat, as fs.cpp opens them
    for f in glob.glob(game_dir + '/*'):
        b = os.path.basename(f)
        if os.path.isfile(f) and (b.endswith(('.bin', '.romfs')) or b.startswith('dlc_') or b == 'info.json'):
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
    os.makedirs(f'{sd}/3ds-nx/saves', exist_ok=True)
    print(f'SD card layout in {sd}: copy its switch/ and 3ds-nx/ folders to the card\'s root')
    if not os.path.isdir(f'{gd}/system_archives'):
        print(f'  (no 3DS system files: games that load the shared font or Mii data stop without them. Import yours with the window\'s '
              f'"3DS system files" (3ds-nx.bat), or put <title id>.romfs files in {shared})')


def regenerate(game_dir, name, gen):
    """The game's C made again when its entries (functions.txt) or the recompiler are newer than it: build3ds.py's own steps (Game,
    need_gen, do_gen), without its check for the PC's toolchain, which recompiling to C doesn't need (only Python). The Switch build
    uses the mixed C (fast code, the video decoder's range the safe way), as build3ds.py --mixed makes it."""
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
    if not build3ds.need_gen(g):
        return
    print(f'recompiling the game to C ({g.gen}): its entries or the recompiler changed', flush=True)
    build3ds.do_gen(g, None)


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
    ap.add_argument('--icon', help='a 256x256 JPEG for the Homebrew Menu')
    ap.add_argument('--version', default='0.1.0')
    ap.add_argument('--work', help='where objects go (default build_switch/; THREEDS_NX_WORK too)')
    ap.add_argument('--target', default='switch', choices=('switch', 'switch2'),
                    help='switch (the default), or switch2: an NRO for the Switch 2, built with ounce-devkit (objects in <work>/switch2)')
    ap.add_argument('--backend', default='gl', choices=('gl', 'deko3d', 'both', 'zink'),
                    help='gl (the default: OpenGL, Mesa), or deko3d: the same backend over deko3d, shaders compiled on the PC '
                         '(objects in <work>/dk, the NRO <name>-dk.nro), or both: the two NROs, and the screen before the game '
                         'chooses between them. Switch 2: gl, zink and both are one NRO, <name>-switch2.nro, with both of its '
                         'renderers in it (Zink on the GPU, the software rasterizer)')
    ap.add_argument('--no-gen', action='store_true', help="don't recompile the game to C even if its entries changed")
    ap.add_argument('--no-shaders', action='store_true',
                    help="deko3d: don't compile the game's shaders on this PC (dk_shaders.py prepare): the console then compiles each the "
                         "first time it appears, a stutter each")
    args = ap.parse_args()
    if args.work:
        global WORK
        WORK = os.path.abspath(args.work).replace('\\', '/')
    set_target(args.target)
    if args.backend == 'both' and args.target == 'switch2':
        print('--backend both: the Switch 2 has one NRO, with both of its renderers in it (the GPU through Zink, and the software rasterizer)', flush=True)
        args.backend = 'gl'
    if args.backend == 'both':  # each renderer's NRO, OpenGL's first; the game's code is compiled once for both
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
    if not args.no_gen:
        regenerate(game_dir, name, args.gen)
    gen = args.gen or next((g for g in ('gen_mixed', 'gen_abi', 'gen_safe') if os.path.isdir(f'{game_dir}/{g}')), 'gen_abi')
    gen_dir = f'{game_dir}/{gen}'
    if not os.path.isdir(gen_dir):
        sys.exit(f'no {gen_dir}: the game has no recompiled C (python tools/win/build3ds.py gen {name})')

    if not os.path.isfile(f'{game_dir}/functions.txt'):
        print(f'warning: no functions.txt in {game_dir}: code reached only by hand-written jumps (video decoders) will be missing, and the '
              f'game stops there. Run  tools/find_entries.py {game_dir} --write  and  tools/cro_entries.py {game_dir}  (this build recompiles to C again by itself).', flush=True)
    os.makedirs(f'{WORK}/{name}', exist_ok=True)
    objs = build_runtime(name, args.jobs) + build_game(name, gen_dir, args.jobs, args.opt)
    elf = link(name, objs)
    long_name, publisher = game_names(game_dir)
    icon = args.icon or game_icon(game_dir, f'{WORK}/{name}/icon.jpg')
    nro = make_nro(name, elf, args.title or long_name or smdh_title(game_dir) or name, icon, args.version,
                   f'{publisher} (3ds-nx)' if publisher else '3ds-nx')
    def card(got):  # ("I:" alone would be that drive's current folder: a bare drive is its root)
        return os.path.abspath(got + os.sep if len(got) == 2 and got[1] == ':' else got).replace('\\', '/')
    sd = card(args.sd) if args.sd else None
    shaders = None
    if BACKEND == 'deko3d' and not args.no_shaders:
        # every shader the game's files show, compiled here once: the console then finds them in its pack instead of compiling each
        # as it first appears (a stutter each). Kept in the work folder between builds: a later build compiles only what changed.
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import dk_shaders
        print("shaders: making and compiling what the game's files show (the first time for a game takes several minutes)", flush=True)
        shaders = f'{WORK}/{name}/dksh'
        dk_shaders.prepare(game_dir, shaders, jobs=max(args.jobs, 4), card=sd)  # (a card's runs add what they met: fs_keys.bin)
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
    if shaders:
        print(dk_shaders.STUTTER_NOTE)


if __name__ == '__main__':
    main()
