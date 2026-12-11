#!/usr/bin/env python3
"""What the 3ds-nx windows share, with no window in it: the settings (~/.3ds-nx/gui.json), the requirement checks, the downloads that fix
them, reading a game (a dump or an extracted folder: its name, icon, update and DLC beside it), the build's command line and what its
output says, and the console's card reached as a drive, by FTP or by Toronja Transfer (console_link.py).

tools/switch/gui.py (the classic Tkinter window) and tools/switch/gui_material.py (the Material 3 one, Flet) both use it.

It also runs one step of a build on its own, so a window can run it as a process it can stop:

    python tools/switch/gui_core.py extract <dump> <games/name> [--update U] [--dlc D] [--mod M ...] [--keys <3DS key folder>]
    python tools/switch/gui_core.py cardmods <games/name> --mod M ...

extracts a dump (decrypting it first with your own 3DS's keys if it's encrypted, builder/decrypt.py), adds its update and DLC
(builder/dumps.py) and puts mods in (builder/mods.py), as the PC builder does: a mod's code, exheader and RomFS go into the build; a
texture pack goes to games/<name>/card/, which build_switch.py copies onto the card (3ds-nx/textures/<title id>/). cardmods does only that
second part, for a game already extracted.

Your console's prod.keys go to ~/.3ds-nx/prod.keys and are only ever read by hacBrewPack: nothing here prints or copies them elsewhere."""
import base64
import ftplib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import webbrowser
import zipfile
import zlib

VERSION = '0.8.1'  # the tool's release (0.x.y: y for small updates, x for larger ones)
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
HOME = os.path.join(os.path.expanduser('~'), '.3ds-nx')
SETTINGS = os.path.join(HOME, 'gui.json')
NXTOOLS = os.path.join(ROOT, 'third_party', 'nxtools')  # hacBrewPack and nx-hbloader when the window downloads them (not in git)
WIN = os.name == 'nt'


def quiet_children():
    """Windows, a window with no console (3ds-nx.bat starts it with pythonw): every program it starts would open a console window
    of its own, and a build's Python then one for each gcc it runs (dozens of windows popping up, a user's report of 0.7.1). So
    every process started from here gets no window (CREATE_NO_WINDOW), unless it asks for a console of its own, and a Python step
    runs with python.exe instead of pythonw.exe: python.exe then has a hidden console, which gcc and the rest share."""
    if not WIN:
        return
    import ctypes
    if ctypes.windll.kernel32.GetConsoleWindow():
        return  # (started from a console: what it starts shares that one)
    plain = subprocess.Popen.__init__

    def init(self, args, *a, **kw):
        flags = kw.get('creationflags', 0) or 0
        if not flags & subprocess.CREATE_NEW_CONSOLE:
            kw['creationflags'] = flags | subprocess.CREATE_NO_WINDOW
            if isinstance(args, (list, tuple)) and args and os.path.basename(str(args[0])).lower() == 'pythonw.exe':
                console = os.path.join(os.path.dirname(str(args[0])), 'python.exe')
                if os.path.isfile(console):
                    args = [console] + list(args[1:])
        plain(self, args, *a, **kw)
    subprocess.Popen.__init__ = init


quiet_children()
ARCHIVES = os.path.join(ROOT, 'games', 'system_archives')  # the 3DS's shared font, Mii data...: build_switch.py puts them on the card
BUILD_SWITCH = os.path.join(HERE, 'build_switch.py')
DUMP_EXTS = ('.3ds', '.cci', '.cia', '.cxi', '.app')
SHARE_EXT = '.3dsnx-shaders'
TTX_PORT = 28302

# the language of the messages below: 'en' or 'es'. gui_material sets it from its m_lang setting; the steps it runs as processes
# (extract, cardmods) get it through THREEDS_NX_LANG (build_env)
LANG = 'es' if os.environ.get('THREEDS_NX_LANG') == 'es' else 'en'


def tr(en, es):
    """a message in the window's language: English, or Spanish when LANG is 'es'"""
    return es if LANG == 'es' else en

# (switch-dev brings deko3d and uam too, but the build makes its own from third_party/deko3d and third_party/uam. gcc, on Windows: the
# C++ compiler for this PC that devkitPro's shell doesn't have at first, for the programs that make the deko3d shaders here)
DKP_PACKAGES = 'switch-dev switch-mesa switch-libdrm_nouveau switch-glad' + (' gcc' if os.name == 'nt' else '')


def host_compiler_path(s):
    """the C++ compiler for this PC that tools/switch/dk_shaders.py would use (its host_compiler), or None"""
    own = os.path.join(s['devkitpro'], 'msys2', 'usr', 'bin', 'g++.exe' if os.name == 'nt' else 'g++')
    if os.name == 'nt' and os.path.isfile(own):  # (devkitPro's own first on Windows: a MinGW one on the path can't build uam)
        return own
    import dk_shaders
    for cc in ('g++', 'clang++', 'c++'):
        p = shutil.which(cc)
        if p and 'devkit' not in p.replace('\\', '/').lower() and dk_shaders.posix_compiler(p):
            return p
    return own if os.path.isfile(own) else None
LINKS = {
    'python': 'https://www.python.org/downloads/',
    'devkitpro': 'https://devkitpro.org/wiki/Getting_Started',
    'devkitpro_installer': 'https://github.com/devkitPro/installer/releases/latest',
    # (its author's account, The-4n, is gone from GitHub: a mirror of the source at its last version, 3.05, commit 745b16ec)
    'hacbrewpack': 'https://github.com/rlaphoenix/hacBrewPack',
    'hbloader': 'https://github.com/switchbrew/nx-hbloader',
    'lockpick': 'https://github.com/saneki/Lockpick_RCM',
    'ftpd': 'https://github.com/mtheall/ftpd/releases/latest',
    'decrypt': 'https://github.com/xxmichibxx/Batch-CIA-3DS-Decryptor-Redux',
    'sysfiles': 'https://3ds.hacks.guide/godmode9-usage',
    'ounce': 'https://github.com/ouncebrew/ounce-devkit',
    'ounce_install': 'https://raw.githubusercontent.com/ouncebrew/ounce-devkit/main/install.sh',
}

for _p in (HERE, os.path.join(ROOT, 'builder')):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def default_work():
    """build_switch.py's own default: THREEDS_NX_WORK or build_switch/ in the repository"""
    return (os.environ.get('THREEDS_NX_WORK') or os.path.join(ROOT, 'build_switch')).replace('\\', '/')


def find_devkitpro(given=None):
    """Where devkitPro is. On Windows its installer sets DEVKITPRO to /opt/devkitpro, a path of its own shell (MSYS2) that Windows
    does not have: taken as it was, every requirement under it read as missing however often devkitPro was installed. A folder
    that holds no devkitA64 gives way to the first that does: C:/devkitPro, the one devkitPro's programs on the PATH are in, or
    devkitPro on another drive. With none found, the given one stays (or the default), so the row says where it looked."""
    given = (given or os.environ.get('DEVKITPRO') or '').replace(os.sep, '/')
    if not WIN:
        return given or '/opt/devkitpro'
    has = lambda d: os.path.isdir(os.path.join(d, 'devkitA64'))
    if given and not given.startswith('/') and has(given):
        return given
    places = ['C:/devkitPro']
    for d in os.environ.get('PATH', '').split(os.pathsep):  # (the installer adds <devkitPro>/tools/bin and <devkitPro>/msys2/usr/bin)
        d = d.replace(os.sep, '/').rstrip('/')
        for tail in ('/tools/bin', '/msys2/usr/bin'):
            if d.lower().endswith(tail):
                places.append(d[:-len(tail)])
    places += [f'{c}:/devkitPro' for c in 'DEFGHIJKLMNOPQRSTUVWXYZ' if os.path.isdir(f'{c}:/devkitPro')]
    for d in places:
        if has(d):
            return d
    return given if given and not given.startswith('/') else 'C:/devkitPro'


def default_settings():
    return {
        'devkitpro': find_devkitpro(),
        'work': os.path.join(os.path.expanduser('~'), '3ds-nx-build'),  # the classic window's (short: Windows keeps paths under 260 characters)
        'dump': '', 'name': '',
        'keys': os.path.join(HOME, 'prod.keys'),
        'hacbrewpack': os.path.join(NXTOOLS, 'hacbrewpack' + ('.exe' if WIN else '')),
        'hbloader': os.path.join(NXTOOLS, 'nx-hbloader'),
        'ftp_host': '192.168.1.2', 'ftp_port': '5000',
        'target': 'Switch',  # the classic window's choice of console
        'backend': 'OpenGL',  # the classic window's renderer
        # the Material window's (m_*: kept apart from the classic window's own)
        'm_source': '', 'm_name': '', 'm_update': '', 'm_dlc': '', 'm_mod': '', 'm_mods': [], 'm_dest': '',
        'm_target': 'switch', 'm_backend': 'both', 'm_shaders': True, 'm_start_view': 'banner',
        'm_jobs': os.cpu_count() or 4, 'm_gen': '', 'm_opt': '-O2', 'm_title': '', 'm_icon': '', 'm_version': '0.1.0',
        'm_work': '', 'm_no_gen': False, 'm_entries': False, 'm_reextract': False,
        'm_link': 'sd', 'm_sd': '', 'm_ttx_host': '192.168.1.2', 'm_ttx_port': str(TTX_PORT),
        'm_ready': '', 'm_nsp': True,
        'm_games': os.path.join(ROOT, 'games'), 'm_3ds_keys': os.path.join(os.path.expanduser('~'), '.3ds'),
        'm_theme': 'system', 'm_lang': 'en', 'm_log_open': False,
    }


def load_settings():
    s = default_settings()
    try:
        with open(SETTINGS, encoding='utf-8') as f:
            s.update(json.load(f))
    except (OSError, ValueError):
        pass
    s['devkitpro'] = find_devkitpro(s.get('devkitpro'))  # (a saved /opt/devkitpro, or a folder devkitPro is no longer in)
    if not s.get('m_lang_picked'):  # (every save wrote m_lang 'es' with the rest before the window had a language choice: not a choice)
        s['m_lang'] = 'en'
    return s


def save_settings(s):
    os.makedirs(HOME, exist_ok=True)
    tmp = SETTINGS + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(s, f, indent=2)
    os.replace(tmp, SETTINGS)


def clock(seconds):
    seconds = int(seconds)
    return f'{seconds // 60} min {seconds % 60:02d} s' if seconds >= 60 else f'{seconds} s'


def size_text(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f'{n:.0f} {unit}' if unit in ('B', 'KB') else f'{n:.1f} {unit}'
        n /= 1024
    return f'{n:.1f} GB'


# ---------------------------------------------------------------- what's installed
def dkp_path(s, *p):
    return os.path.join(s['devkitpro'], *p)


def check_items(s):
    """(name, needed for, ok, detail, [(button, action)]) for each requirement"""
    exe = '.exe' if WIN else ''
    items = []
    py_ok = sys.version_info >= (3, 10)
    items.append((tr('Python 3.10 or newer', 'Python 3.10 o más nuevo'), tr('everything', 'todo'), py_ok, sys.version.split()[0],
                  [(tr('Download Python', 'Descargar Python'), ('url', LINKS['python']))]))
    gcc = dkp_path(s, 'devkitA64', 'bin', 'aarch64-none-elf-gcc' + exe)
    dkp_fix = [(tr('Download and install devkitPro', 'Descargar e instalar devkitPro'), ('devkitpro',)),
               (tr('devkitPro page', 'Página de devkitPro'), ('url', LINKS['devkitpro']))]
    build, missing = tr('building', 'compilar'), tr('missing: ', 'falta: ')
    items.append(('devkitPro (devkitA64)', build, os.path.isfile(gcc), gcc, dkp_fix))
    need = [dkp_path(s, 'libnx', 'lib', 'libnx.a'), dkp_path(s, 'tools', 'bin', 'elf2nro' + exe), dkp_path(s, 'tools', 'bin', 'nacptool' + exe)]
    miss = [p for p in need if not os.path.isfile(p)]
    pkg_fix = [(tr('Install the Switch packages', 'Instalar paquetes de Switch'), ('pacman',))]
    items.append((tr('libnx and switch-tools', 'libnx y switch-tools'), build, not miss,
                  missing + ', '.join(os.path.basename(m) for m in miss) if miss else 'ok', pkg_fix))
    libs = ['libEGL.a', 'libglapi.a', 'libdrm_nouveau.a', 'libglad.a']
    miss = [l for l in libs if not os.path.isfile(dkp_path(s, 'portlibs', 'switch', 'lib', l))]
    miss += [h for h in ('EGL/egl.h', 'GLES3/gl3.h') if not os.path.isfile(dkp_path(s, 'portlibs', 'switch', 'include', *h.split('/')))]
    items.append(('switch-mesa, libdrm_nouveau, glad (OpenGL)', build, not miss, missing + ', '.join(miss) if miss else 'ok', pkg_fix))
    # deko3d (the Switch's own renderer): its library and its shader compiler come with 3ds-nx as sources, and the shaders are made on
    # this PC by small programs the build compiles here
    need = [os.path.join(ROOT, 'third_party', 'deko3d', 'source'), os.path.join(ROOT, 'third_party', 'deko3d', 'include', 'deko3d.h'),
            os.path.join(ROOT, 'third_party', 'uam', 'sources.txt'), os.path.join(ROOT, 'third_party', 'uam', 'source')]
    miss = [p for p in need if not os.path.exists(p)]
    items.append((tr('deko3d and uam (come with 3ds-nx)', 'deko3d y uam (vienen con 3ds-nx)'), tr('the deko3d renderer', 'el renderer deko3d'), not miss,
                  missing + ', '.join(os.path.relpath(m, ROOT).replace(os.sep, '/') for m in miss) +
                  tr(': download 3ds-nx again, whole', ': descarga 3ds-nx otra vez, completo') if miss else 'ok', []))
    cxx = host_compiler_path(s)
    items.append((tr('C++ compiler for this PC (g++)', 'Compilador de C++ para esta PC (g++)'), tr("deko3d's shaders", 'los shaders de deko3d'),
                  bool(cxx), cxx or tr("none on the path nor in devkitPro's shell", 'ninguno en el path ni en la consola de devkitPro'),
                  pkg_fix if WIN else []))
    # the Switch 2's devkit, beside devkitPro's: libounce (libnx's place) and OunceVK (OpenGL)
    need2 = [dkp_path(s, 'libounce', 'lib', 'libnx.a'), dkp_path(s, 'libounce', 'switch2_rules'), dkp_path(s, 'portlibs', 'switch2', 'lib', 'libEGL.a')]
    miss2 = [p for p in need2 if not os.path.isfile(p)]
    opt, page, pick_file = tr(' (optional)', ' (opcional)'), tr('Page', 'Página'), tr('Choose file…', 'Elegir archivo…')
    items.append(('ounce-devkit' + opt, tr('the Switch 2 NRO', 'el NRO de Switch 2'), not miss2,
                  missing + ', '.join(os.path.basename(m) for m in miss2) if miss2 else 'ok',
                  [(tr('Install (libounce, OunceVK)', 'Instalar (libounce, OunceVK)'), ('ounce',)), (page, ('url', LINKS['ounce']))]))
    try:
        import PIL  # noqa: F401
        pil = True
    except ImportError:
        pil = False
    nsp, download = tr('the NSP', 'el NSP'), tr('Download', 'Descargar')
    items.append(('Pillow' + opt, tr("the game's icon", 'el ícono del juego'), pil,
                  'ok' if pil else tr('without it, the default icon', 'sin él, el ícono por defecto'),
                  [(tr('Install with pip', 'Instalar con pip'), ('pip', 'pillow'))]))
    items.append(('hacBrewPack' + opt, nsp, os.path.isfile(s['hacbrewpack']), s['hacbrewpack'],
                  [(tr('How to get it', 'Cómo obtenerlo'), ('hacbrewpack',)), (pick_file, ('pick_file', 'hacbrewpack')),
                   (page, ('url', LINKS['hacbrewpack']))]))
    hbl = os.path.isfile(os.path.join(s['hbloader'], 'source', 'main.c'))
    items.append(('nx-hbloader' + opt, nsp, hbl, s['hbloader'],
                  [(download, ('hbloader',)), (tr('Choose folder…', 'Elegir carpeta…'), ('pick_dir', 'hbloader')),
                   (page, ('url', LINKS['hbloader']))]))
    items.append((tr("Your console's prod.keys", 'prod.keys de tu consola') + opt, nsp, os.path.isfile(s['keys']), s['keys'],
                  [(tr('Get from the console by FTP', 'Traer de la consola por FTP'), ('keys_ftp',)), (pick_file, ('pick_file', 'keys')),
                   ('Lockpick_RCM', ('url', LINKS['lockpick']))]))
    have = sorted(f[:-6] for f in os.listdir(ARCHIVES) if f.endswith('.romfs')) if os.path.isdir(ARCHIVES) else []
    items.append((tr('3DS system files', 'Archivos de sistema del 3DS') + opt,
                  tr('games that use the shared font or Miis', 'los juegos que usan la fuente o los Mii'), bool(have),
                  tr(f'{len(have)} imported', f'{len(have)} importados') if have else
                  tr('the shared font and Mii data: from your 3DS (GodMode9: CTRNAND/title/0004009b)',
                     'la fuente compartida y los Mii: de tu 3DS (GodMode9: CTRNAND/title/0004009b)'),
                  [(tr('Import from folder…', 'Importar desde carpeta…'), ('sysarc',)),
                   (tr('How to get them (GodMode9)', 'Cómo sacarlos (GodMode9)'), ('url', LINKS['sysfiles']))]))
    return items


def is_optional(name):
    """a requirement's name marked optional (in either language)"""
    return name.endswith((' (optional)', ' (opcional)'))


def requirement_label(name):
    return name.rsplit(' (', 1)[0] if is_optional(name) else name


dkp_console = None  # the devkitPro console open_dkp_console opened last, while it runs


def open_dkp_console(s, cmd):
    """a command in devkitPro's MSYS2 shell, in a console of its own (pacman may ask; its progress is easier to follow there).
    Returns a line for the log.
    One at a time: each requirement row has the install button, and two pacman at once stop the second with "failed to init
    transaction (unable to lock database)" (a user's report of 0.7.3). A lock left by a console closed halfway, with no pacman
    running, is cleared first."""
    global dkp_console
    bash = dkp_path(s, 'msys2', 'usr', 'bin', 'bash.exe' if WIN else 'bash')
    if WIN and os.path.isfile(bash):
        if dkp_console is not None and dkp_console.poll() is None:
            return tr('The devkitPro console is still open: wait for it to finish (it installs everything missing at once), '
                      'close it, then press "Check again".\n',
                      'La consola de devkitPro sigue abierta: espera a que termine (instala todo lo que falta de una vez), '
                      'ciérrala y pulsa «Volver a revisar».\n')
        done = tr('Done. Press Enter to close', 'Listo. Enter para cerrar')
        cleared = tr('(a lock left by an earlier install, with nothing installing now: cleared)',
                     '(un bloqueo que dejó una instalación anterior, sin nada instalándose ahora: quitado)')
        unlock = ("if [ -f /var/lib/pacman/db.lck ] && ! ps -W | grep -qi 'pacman.exe'; then "
                  f"rm -f /var/lib/pacman/db.lck; echo '{cleared}'; fi; ")
        dkp_console = subprocess.Popen([bash, '-lc', f'export DEVKITPRO=/opt/devkitpro; {unlock}{cmd}; echo; read -p "{done}"'],
                                       creationflags=subprocess.CREATE_NEW_CONSOLE)
        return tr(f'A console opened with: {cmd}\nWhen it finishes, press "Check again".\n',
                  f'Se abrió una consola con: {cmd}\nCuando termine, pulsa «Volver a revisar».\n')
    if not WIN:
        return tr(f'In a terminal:  {cmd}\n', f'En una terminal:  {cmd}\n')
    return None  # no devkitPro yet: its installer brings the shell


def pacman_command():
    return f'pacman -S --needed --noconfirm {DKP_PACKAGES}' if WIN else f'sudo dkp-pacman -S --needed {DKP_PACKAGES}'


def ounce_command():
    return f'curl -fsSL {LINKS["ounce_install"]} -o /tmp/ounce-install.sh && sh /tmp/ounce-install.sh'


# ---------------------------------------------------------------- downloads (each takes log(text) and status(text) callbacks)
def fetch(url, dest, status=None):
    req = urllib.request.Request(url, headers={'User-Agent': '3ds-nx-gui'})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, 'wb') as f:
        total = int(r.headers.get('Content-Length') or 0)
        got = 0
        while True:
            b = r.read(1 << 16)
            if not b:
                break
            f.write(b)
            got += len(b)
            if total and status:
                status(tr('downloading', 'descargando') + f' {os.path.basename(dest)}: {got * 100 // total}%')
    if status:
        status('')
    return dest


def latest_asset(repo, pick):
    req = urllib.request.Request(f'https://api.github.com/repos/{repo}/releases/latest', headers={'User-Agent': '3ds-nx-gui'})
    with urllib.request.urlopen(req, timeout=30) as r:
        rel = json.load(r)
    for a in rel.get('assets', []):
        if pick(a['name'].lower()):
            return a['browser_download_url'], a['name']
    return None, None


def get_devkitpro(log, status=None):
    if not WIN:
        log(tr(f"On Linux/macOS: follow {LINKS['devkitpro']} (devkitPro's pacman), then install the packages.\n",
               f"En Linux/macOS: sigue {LINKS['devkitpro']} (pacman de devkitPro), luego instala los paquetes.\n"))
        webbrowser.open(LINKS['devkitpro'])
        return
    url, name = latest_asset('devkitPro/installer', lambda n: n.endswith('.exe'))
    if not url:
        webbrowser.open(LINKS['devkitpro_installer'])
        return
    exe = fetch(url, os.path.join(tempfile.gettempdir(), name), status)
    log(tr(f'Opening the devkitPro installer ({name}). Tick "Switch Development" when choosing components.\n'
           'When it finishes, press "Install the Switch packages", then "Check again".\n',
           f'Abriendo el instalador de devkitPro ({name}). Marca «Switch Development» al elegir componentes.\n'
           'Al terminar, pulsa «Instalar paquetes de Switch» y luego «Volver a revisar».\n'))
    os.startfile(exe)


def get_hacbrewpack(log, status=None):
    """returns where hacbrewpack landed, or None. Its author's page and its ready-made downloads are gone (2026-12): what is left on
    GitHub is its source, so this opens that page and says what to do with it."""
    log(tr("hacBrewPack's own page is gone, and no copy of it offers a ready-made program. Opening a copy of its source "
           '(version 3.05): build it there with "make" (copy config.mk.template to config.mk first), or use a hacbrewpack you '
           'already have, then pick it with "Choose file…". It is only needed for the NSP forwarder.\n',
           'La página de hacBrewPack ya no existe, y ninguna copia ofrece el programa ya hecho. Se abre una copia de su código '
           '(versión 3.05): compílalo ahí con «make» (copia antes config.mk.template a config.mk), o usa un hacbrewpack que ya '
           'tengas, y elígelo con «Elegir archivo…». Solo hace falta para el forwarder NSP.\n'))
    webbrowser.open(LINKS['hacbrewpack'])
    return None


def get_hbloader(log, status=None):
    """returns where nx-hbloader landed"""
    os.makedirs(NXTOOLS, exist_ok=True)
    z = fetch('https://github.com/switchbrew/nx-hbloader/archive/refs/heads/master.zip', os.path.join(tempfile.gettempdir(), 'nx-hbloader.zip'),
              status)
    dest = os.path.join(NXTOOLS, 'nx-hbloader')
    shutil.rmtree(dest, ignore_errors=True)
    with zipfile.ZipFile(z) as zf:
        top = zf.namelist()[0].split('/')[0]
        zf.extractall(NXTOOLS)
    os.replace(os.path.join(NXTOOLS, top), dest)
    log(tr(f'nx-hbloader in {dest}\n', f'nx-hbloader en {dest}\n'))
    return dest


def ftp_connect(host, port):
    ftp = ftplib.FTP()
    ftp.connect(host, int(port), timeout=15)
    ftp.login()
    return ftp


def get_keys(s, log):
    """the console's prod.keys (Lockpick_RCM leaves them on its card) by FTP into s['keys'] (~/.3ds-nx/prod.keys): never printed"""
    ftp = ftp_connect(s['ftp_host'], s['ftp_port'])
    for p in ('/switch/prod.keys', '/switch/Lockpick_RCM/prod.keys', '/prod.keys'):
        buf = io.BytesIO()
        try:
            ftp.retrbinary('RETR ' + p, buf.write)
        except ftplib.error_perm:
            continue
        os.makedirs(os.path.dirname(s['keys']) or HOME, exist_ok=True)
        with open(s['keys'], 'wb') as f:
            f.write(buf.getvalue())
        log(tr(f'prod.keys copied from {p} to {s["keys"]} (only hacBrewPack reads them; they are not copied anywhere else)\n',
               f'prod.keys traídas de {p} a {s["keys"]} (solo las lee hacBrewPack; no se copian a ningún otro lado)\n'))
        ftp.quit()
        return True
    ftp.quit()
    log(tr('No prod.keys found on the console: run Lockpick_RCM on it (it leaves them in sdmc:/switch/prod.keys).\n',
           'No encontré prod.keys en la consola: corre Lockpick_RCM en ella (las deja en sdmc:/switch/prod.keys).\n'))
    return False


def import_archives(src, log):
    import dumps  # the PC builder's importer: NCCH contents (.app), their RomFS, or <title id>.romfs files
    got = dumps.import_system_archives(src, ARCHIVES, tempfile.mkdtemp(prefix='3ds-nx-sysarc-'))
    log(tr(f'System files imported: {len(got)} ({", ".join(got) or "none: check the folder"}) in {ARCHIVES}\n'
           'Build the games again and send them: the files go with each game.\n',
           f'Archivos de sistema importados: {len(got)} ({", ".join(got) or "ninguno: revisa la carpeta"}) en {ARCHIVES}\n'
           'Vuelve a compilar los juegos y envíalos: se copian con cada juego.\n'))
    return got


# ---------------------------------------------------------------- a game: a dump, or a folder already extracted
def png_bytes(rows):
    """rows of (r, g, b) as a PNG, with zlib alone (no Pillow needed)"""
    h, w = len(rows), len(rows[0])
    raw = b''.join(b'\0' + bytes(c for px in row for c in px) for row in rows)

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw, 9)) +
            chunk(b'IEND', b''))


def slug(text):
    return re.sub(r'[^a-z0-9_]+', '', (text or '').lower())[:24]


def smdh_of_folder(folder):
    return next((p for p in (os.path.join(folder, 'exefs', 'icon.bin'), os.path.join(folder, 'icon.bin')) if os.path.isfile(p)), None)


def smdh_names(smdh):
    """(name, publisher) from SMDH bytes: English, else Japanese"""
    for lang in (1, 0):
        at = 8 + lang * 0x200
        short = smdh[at:at + 0x80].decode('utf-16-le', 'replace').split('\0')[0]
        long_ = smdh[at + 0x80:at + 0x180].decode('utf-16-le', 'replace').split('\0')[0]
        if short:
            return ' '.join((long_ if len(long_) > len(short) else short).split()), \
                smdh[at + 0x180:at + 0x200].decode('utf-16-le', 'replace').split('\0')[0].strip()
    return '', ''


def game_info(path, keys_folder=None):
    """what the window shows of a game: {kind: 'dump'|'folder', name, publisher, title_id, icon (PNG base64 or None), encrypted,
    version, short (a name for games/<short>), error}"""
    out = {'path': path, 'kind': 'folder' if os.path.isdir(path) else 'dump', 'name': '', 'publisher': '', 'title_id': '', 'icon': None,
           'encrypted': False, 'version': 0, 'dump_kind': '', 'error': '', 'extracted': False}
    try:
        import dumps
        if out['kind'] == 'folder':
            out['short'] = slug(os.path.basename(os.path.normpath(path)))
            out['extracted'] = os.path.isfile(os.path.join(path, 'code.bin'))
            try:
                with open(os.path.join(path, 'info.json'), encoding='utf-8') as f:
                    out['title_id'] = json.load(f).get('program_id', '').upper()
            except (OSError, ValueError):
                pass
            smdh = smdh_of_folder(path)
            if smdh:
                data = open(smdh, 'rb').read()
                if data[:4] == b'SMDH':
                    out['name'], out['publisher'] = smdh_names(data)
                    out['icon'] = base64.b64encode(png_bytes(dumps.smdh_icon(data))).decode()
            if not out['extracted']:
                out['error'] = tr('This folder has no code.bin: it is not an extracted game (games/<name>).',
                                  'Esta carpeta no tiene code.bin: no es un juego extraído (games/<nombre>).')
            return out
        if keys_folder:
            import decrypt
            decrypt.use_keys(keys_folder)
        d = dumps.Dump(path)
        out['title_id'] = '%016X' % d.title_id
        out['dump_kind'], out['version'] = d.kind, d.version
        try:
            out['encrypted'] = d.encrypted()
            d.read_names()
            out['name'], out['publisher'] = d.name or '', d.publisher or ''
            if d.icon:
                out['icon'] = base64.b64encode(png_bytes(d.icon)).decode()
        except Exception as e:  # an encrypted dump without keys: its name stays unknown, it can still be chosen
            out['error'] = str(e)
        finally:
            d.f.close()
        out['short'] = slug(out['name'].split(':')[0].split('\n')[0]) if out['name'] else slug(os.path.splitext(os.path.basename(path))[0])
    except Exception as e:
        out['error'] = str(e)
        out.setdefault('short', slug(os.path.splitext(os.path.basename(path))[0]))
    return out


def nearby_extras(dump_path):
    """the newest update and the DLC for this game in the folder it came from, as the PC builder finds them: {'update': path, 'dlc': path}"""
    found = {}
    try:
        import dumps
        game = dumps.Dump(dump_path)
        unique = game.unique
        game.f.close()
        folder = os.path.dirname(os.path.abspath(dump_path))
        best = {}
        for n in sorted(os.listdir(folder))[:400]:
            p = os.path.join(folder, n)
            if os.path.normcase(p) == os.path.normcase(os.path.abspath(dump_path)) or not n.lower().endswith(DUMP_EXTS):
                continue
            try:
                d = dumps.Dump(p)
            except Exception:
                continue
            try:
                if d.unique == unique and d.kind in ('update', 'dlc') and (d.kind not in best or d.version > best[d.kind]):
                    best[d.kind], found[d.kind] = d.version, p
            finally:
                d.f.close()
    except Exception:
        pass
    return found


def known_games(games_dir):
    """{title id (16 hex, lower): (name, folder)} for every extracted game under games_dir"""
    out = {}
    if not os.path.isdir(games_dir):
        return out
    for n in sorted(os.listdir(games_dir)):
        d = os.path.join(games_dir, n)
        try:
            with open(os.path.join(d, 'info.json'), encoding='utf-8') as f:
                tid = json.load(f)['program_id'].lower().removeprefix('0x').rjust(16, '0')
        except (OSError, ValueError, KeyError):
            continue
        name = n
        smdh = smdh_of_folder(d)
        if smdh:
            data = open(smdh, 'rb').read()
            if data[:4] == b'SMDH':
                name = smdh_names(data)[0] or n
        out[tid] = (name, d)
    return out


# ---------------------------------------------------------------- the build's steps, as command lines
GENS = ('gen_mixed', 'gen_abi', 'gen_safe')
OPTS = ('-O2', '-O3', '-Os', '-O1')


def build_argv(game_dir, target='switch', backend='both', shaders=True, jobs=None, work=None, gen=None, opt=None, title=None, icon=None,
               version=None, no_gen=False, python=None, start_view='banner'):
    """build_switch.py's command line: unbuffered (-u), so its lines arrive as they're printed"""
    if target == 'switch2':
        backend = 'gl'  # (the Switch 2 has no deko3d)
    argv = [python or sys.executable, '-u', BUILD_SWITCH, game_dir, '--backend', backend, '--target', target]
    if not shaders and backend != 'gl':
        argv.append('--no-shaders')
    if jobs:
        argv += ['--jobs', str(int(jobs))]
    if work:
        argv += ['--work', work]
    if gen:
        argv += ['--gen', gen]
    if opt and opt != '-O2':
        argv.append(f'--opt={opt}')  # (as one word: argparse would take "-O3" alone for an option)
    if title:
        argv += ['--title', title]
    if icon:
        argv += ['--icon', icon]
    if version and version != '0.1.0':
        argv += ['--version', version]
    if no_gen:
        argv.append('--no-gen')
    if start_view == 'icon':  # (what the screen before the game shows: the 3D banner unless told)
        argv += ['--start-view', 'icon']
    return argv


def extract_argv(dump, game_dir, update=None, dlc=None, mods=(), keys=None, python=None):
    argv = [python or sys.executable, '-u', os.path.abspath(__file__), 'extract', dump, game_dir]
    if update:
        argv += ['--update', update]
    if dlc:
        argv += ['--dlc', dlc]
    for m in mods:
        if m:
            argv += ['--mod', m]
    if keys:
        argv += ['--keys', keys]
    return argv


def entries_argvs(game_dir, python=None):
    py = python or sys.executable
    return [[py, '-u', os.path.join(ROOT, 'tools', 'find_entries.py'), game_dir, '--write'],
            [py, '-u', os.path.join(ROOT, 'tools', 'cro_entries.py'), game_dir]]


def nsp_argv(s, game_dir, out_dir, work, python=None):
    return [python or sys.executable, '-u', os.path.join(HERE, 'make_forwarder.py'), game_dir, '--keys', s['keys'], '--hbloader', s['hbloader'],
            '--hacbrewpack', s['hacbrewpack'], '--out', out_dir, '--work', work] + (['--video-capture'] if s.get('m_nsp_video') else [])


def ready_folder(work, name, target='switch'):
    """where build_switch.py leaves the card's folders for a game (it says so too: "ready for the card: ...")"""
    w = (work or default_work()).replace('\\', '/')
    return f'{w}/switch2/{name}/sd' if target == 'switch2' else f'{w}/{name}/sd'


def build_env(s):
    return dict(os.environ, DEVKITPRO=s['devkitpro'], RECOMP_CRO_BASE='0x1C000000', PYTHONUNBUFFERED='1', PYTHONIOENCODING='utf-8',
                THREEDS_NX_LANG=LANG)


class BuildProgress:
    """build_switch.py's lines read as progress: feed() each one; it returns what changed, or None.
    {'phase': key, 'label': text, 'fraction': 0..1 or None, 'pass': 'gl'|'deko3d'|None, 'ready': folder}"""
    PHASES = ('gen', 'runtime', 'game', 'link', 'shaders', 'ready')

    def __init__(self):
        self.pass_ = None
        self.phase = None
        self.total = 0
        self.ready = None
        self.shaders_done = None
        self.kind = None  # 'first' or 'again' (build_switch.build_kind), and its line
        self.kind_text = ''

    def feed(self, line):
        t = line.rstrip('\r\n')
        m = re.match(r'^==== (gl|deko3d)\s*$', t)
        if m:
            self.pass_ = m.group(1)
            return {'pass': self.pass_}
        m = re.match(r'^build: (first|again)\b', t)
        if m:
            self.kind, self.kind_text = m.group(1), t[len('build: '):]
            return {'kind': self.kind}
        if t.startswith('recompiling the game to C'):
            return self._set('gen', None)
        m = re.match(r'^(runtime|game code): (\d+) files', t)
        if m:
            self.total = int(m.group(2))
            return self._set('runtime' if m.group(1) == 'runtime' else 'game', 0.0)
        m = re.match(r'^\s+(\d+)/(\d+)\s*$', t)
        if m and self.phase in ('runtime', 'game'):
            return self._set(self.phase, int(m.group(1)) / max(1, int(m.group(2))))
        if re.search(r'\.nro: \d+ MB$', t):
            return self._set('link', 1.0)
        if t.startswith('shaders:'):
            return self._set('shaders', None)
        m = re.match(r'^\s+(\d+) shaders for the game, (\d+) compiled now', t)
        if m:
            self.shaders_done = (int(m.group(1)), int(m.group(2)))
            return self._set('shaders', 1.0)
        m = re.match(r'^ready for the card: paste the switch and 3ds-nx folders in (.+) onto its root', t)
        if m:
            self.ready = m.group(1).strip()
            out = self._set('ready', 1.0)
            out['ready'] = self.ready
            return out
        return None

    def _set(self, phase, fraction):
        self.phase = phase
        return {'phase': phase, 'fraction': fraction, 'pass': self.pass_}


# ---------------------------------------------------------------- the console's card
def removable_drives():
    """[(root 'I:\\', label)] for the removable drives (an SD card in a reader); [] off Windows"""
    if not WIN:
        return []
    import ctypes
    k = ctypes.windll.kernel32
    out = []
    mask = k.GetLogicalDrives()
    old = k.SetErrorMode(1)  # (an empty card reader: no "insert a disk" box)
    try:
        for i in range(26):
            if not mask & (1 << i):
                continue
            root = f'{chr(65 + i)}:\\'
            if k.GetDriveTypeW(ctypes.c_wchar_p(root)) != 2:  # DRIVE_REMOVABLE
                continue
            label = ctypes.create_unicode_buffer(261)
            fs = ctypes.create_unicode_buffer(261)
            ok = k.GetVolumeInformationW(ctypes.c_wchar_p(root), label, 261, None, None, None, fs, 261)
            if ok:
                out.append((root, label.value or ''))
    finally:
        k.SetErrorMode(old)
    return out


def link_target(kind, s):
    """the place console_link.open_link takes for a connection: 'I:', 'ftp://h:p', 'ttx://h:p', or a local folder (kind 'folder': the
    card's folders laid out there, to copy onto a card later)"""
    if kind == 'folder':
        dest = (s.get('m_dest') or '').strip()
        if not dest:
            raise RuntimeError(tr('choose the local folder', 'elige la carpeta local'))
        os.makedirs(dest, exist_ok=True)
        return dest
    if kind == 'ftp':
        return f'ftp://{s["ftp_host"].strip()}:{str(s["ftp_port"]).strip() or 5000}'
    if kind == 'ttx':
        return f'ttx://{s["m_ttx_host"].strip()}:{str(s["m_ttx_port"]).strip() or TTX_PORT}'
    sd = (s.get('m_sd') or '').strip()
    if not sd:
        raise RuntimeError(tr('choose the SD card (or a folder)', 'elige la tarjeta SD (o una carpeta)'))
    return sd.rstrip('\\/') if len(sd.rstrip('\\/')) == 2 else sd


def open_link(kind, s):
    import console_link
    return console_link.open_link(link_target(kind, s))


def console_missing(kind, s, game_dir):
    """The code the console met and had no translation for, taken into the game's functions.txt: the game writes each such address to
    3ds-nx/saves/<title id>/missing_functions.txt on the card just before it stops, and the next build translates it. Read through
    the connection chosen in Console (card, folder, FTP or Toronja Transfer). (the game's list was on the console, addresses new)."""
    import json
    import tempfile
    try:
        tid = json.load(open(os.path.join(game_dir, 'info.json')))['program_id'].lower()
    except (OSError, KeyError, ValueError):
        raise RuntimeError(tr('this game has not been extracted yet: build it once first', 'este juego aún no se ha extraído: compílalo una vez primero'))
    remote = f'/3ds-nx/saves/{tid}/missing_functions.txt'
    link = open_link(kind, s)
    try:
        if not link.exists(remote):
            return False, 0
        tmp = os.path.join(tempfile.gettempdir(), '3ds-nx-tools', f'missing-{tid}.txt')
        os.makedirs(os.path.dirname(tmp), exist_ok=True)
        link.get(remote, tmp)
    finally:
        link.close()
    import build_switch
    return True, build_switch.learn_missing_file(game_dir, tmp)


def ttx_ping(link):
    """Toronja Transfer's PING: (free bytes, total bytes, the console's name)"""
    link._ask(0, '')
    link._status()
    free, total = struct.unpack('<QQ', link._take(16))
    n = struct.unpack('<H', link._take(2))[0]
    return free, total, link._take(n).decode(errors='replace')


def list_dir(link, path):
    """[(name, is_folder)] in a folder on the card, whichever way it's reached ([] if there's no such folder)"""
    import console_link
    if isinstance(link, console_link.CardLink):
        p = link._p(path)
        if not os.path.isdir(p):
            return []
        return [(n, os.path.isdir(os.path.join(p, n))) for n in sorted(os.listdir(p))]
    if isinstance(link, console_link.TtxLink):
        link._ask(1, path)
        try:
            link._status()
        except OSError:
            return []
        count, size = struct.unpack('<II', link._take(8))
        body, out, at = link._take(size), [], 0
        for _ in range(count):
            is_dir, _sz, _t, n = struct.unpack_from('<BQQH', body, at)
            at += 19
            out.append((body[at:at + n].decode(errors='replace'), bool(is_dir)))
            at += n
        return sorted(out)
    out = []
    try:
        for name, facts in link.ftp.mlsd(path):
            if name not in ('.', '..'):
                out.append((name, facts.get('type') == 'dir'))
        return sorted(out)
    except ftplib.all_errors:
        pass
    try:
        lines = []
        link.ftp.retrlines(f'LIST {path}', lines.append)
        for l in lines:
            parts = l.split(None, 8)
            if len(parts) == 9 and parts[8] not in ('.', '..'):
                out.append((parts[8], l.startswith('d')))
        return sorted(out)
    except ftplib.all_errors:
        return []


def test_link(link):
    """a line saying what the connection reached"""
    import console_link
    if isinstance(link, console_link.CardLink):
        if not os.path.isdir(link.root):
            raise RuntimeError(tr(f'{link.root} does not exist', f'{link.root} no existe'))
        names = os.listdir(link.root)
        free = shutil.disk_usage(link.root).free
        tail = tr(' (it has the 3ds-nx folder already)', ' (ya tiene la carpeta 3ds-nx)') if '3ds-nx' in names else ''
        return tr(f'{link.root}: {size_text(free)} free{tail}', f'{link.root}: {size_text(free)} libres{tail}')
    if isinstance(link, console_link.TtxLink):
        free, total, name = ttx_ping(link)
        return tr(f'{name}: {size_text(free)} free of {size_text(total)}', f'{name}: {size_text(free)} libres de {size_text(total)}')
    names = [n for n, _d in list_dir(link, '/')]
    return 'FTP: ' + (', '.join(names[:8]) or tr('connected', 'conectado'))


def cache_titles(link):
    """the title ids with a folder in the card's /3ds-nx/cache (games played or prepared there with deko3d)"""
    return [n.lower() for n, is_dir in list_dir(link, '/3ds-nx/cache') if is_dir and re.fullmatch(r'[0-9a-fA-F]{16}', n)]


def folder_files(folder):
    """[(local, remote relative path, size)] under a folder"""
    out = []
    for base, _dirs, files in os.walk(folder):
        for f in sorted(files):
            p = os.path.join(base, f)
            out.append((p, os.path.relpath(p, folder).replace(os.sep, '/'), os.path.getsize(p)))
    return out


class Cancelled(Exception):
    pass


def send_folder(link, folder, progress=None, cancelled=lambda: False, extra=()):
    """every file under `folder` onto the card's root (console_link.copy_tree), then `extra` [(local, remote)]: progress(file, sent, total)
    with the bytes of the whole lot. A file the card has already, the same size and no older, stays (CardLink: the romfs is gigabytes)."""
    import console_link
    files = folder_files(folder)
    total = sum(sz for _l, _r, sz in files) + sum(os.path.getsize(l) for l, _r in extra)
    state = {'base': 0, 'file': None, 'last': 0}

    def each(rel, done, size):
        if cancelled():
            raise Cancelled()
        if rel != state['file']:
            state['file'], state['last'] = rel, 0
        state['base'] += done - state['last']
        state['last'] = done
        if progress:
            progress(rel, state['base'], total)
    console_link.copy_tree(link, folder, '/', each)
    state['base'] = sum(sz for _l, _r, sz in files)  # (what was skipped as already there counts as sent)
    for local, remote in extra:
        state['file'], state['last'] = None, 0
        link.put(local, remote, lambda d, s, r=remote: each(r.lstrip('/'), d, s))
    if progress:
        progress('', total, total)
    return len(files) + len(extra), total


def nsp_for(work, name):
    """the forwarder NSP make_forwarder.py made for a game, if any"""
    d = os.path.join(work or default_work(), 'nsp')
    if os.path.isdir(d):
        for n in sorted(os.listdir(d)):
            if n.startswith(name + ' [') and n.endswith('.nsp'):
                return os.path.join(d, n)
    return None


def read_game_log(link, tid, lines=200):
    tmp = tempfile.mktemp(suffix='.txt')
    try:
        link.get(f'/3ds-nx/saves/{tid}/log.txt', tmp)
        with open(tmp, encoding='utf-8', errors='replace') as f:
            return f.read().splitlines()[-lines:]
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def kill_tree(proc):
    """a process and everything it started (build_switch.py starts gcc, and a second Python with --backend both)"""
    if proc is None or proc.poll() is not None:
        return
    if WIN:
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        import signal
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except OSError:
            proc.kill()


def popen(argv, env=None, cwd=None):
    """a step's process: its output and errors as lines, no window, stdin closed (build_switch.py asks for a card only on a terminal)"""
    kw = {}
    if WIN:
        kw['creationflags'] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw['start_new_session'] = True
    return subprocess.Popen(argv, cwd=cwd or ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding='utf-8', errors='replace', bufsize=1, **kw)


def open_folder(path):
    if WIN:
        os.startfile(os.path.normpath(path))
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', path])
    else:
        subprocess.Popen(['xdg-open', path])


# ---------------------------------------------------------------- extract: a dump (and its update, DLC and mods) into games/<name>
MOD_EXTS = ['zip', '7z', 'rar']


def mod_summary(path, title_id):
    """what a mod holds for a game, for the window: {'ok', 'error', 'built': [...], 'card': [...]} in words. title_id: hex text"""
    import mods
    out = {'ok': False, 'error': '', 'built': [], 'card': []}
    try:
        m = mods.Mod(path, int(title_id, 16))
    except (mods.ModError, OSError, ValueError) as e:
        out['error'] = str(e)
        return out
    try:
        if m.romfs:
            out['built'].append(tr(f'RomFS: {len(m.romfs)} files', f'RomFS: {len(m.romfs)} archivos'))
        if m.code:
            out['built'].append(m.code.rsplit('/', 1)[-1])
        if m.exheader:
            out['built'].append('exheader')
        if len(m.variants) > 1:
            out['built'].append(tr(f'{len(m.variants)} versions: the one made for your game is used',
                                   f'{len(m.variants)} versiones: se usa la hecha para tu juego'))
        if m.textures:
            out['card'].append(tr(f'texture pack: {len(m.textures)} files → 3ds-nx/textures/{m.title_id:016X}',
                                  f'texture pack: {len(m.textures)} archivos → 3ds-nx/textures/{m.title_id:016X}'))
        out['ok'] = True
    finally:
        m.close()
    return out


def mods_marker(game_dir, name='mods.txt'):
    """the mods the game's folder was extracted with (mods.txt, gui_core extract writes it: a rebuild with others extracts again), or
    whose card part it has (card_mods.txt, from cardmods)"""
    try:
        return [l for l in open(os.path.join(game_dir, name), encoding='utf-8').read().splitlines() if l]
    except OSError:
        return []


def cardmods_argv(game_dir, mods_list, python=None):
    argv = [python or sys.executable, '-u', os.path.abspath(__file__), 'cardmods', game_dir]
    for m in mods_list:
        argv += ['--mod', m]
    return argv


def cmd_cardmods(a):
    """the card's part of mods (texture packs) into an already extracted game's card/ folder; what they'd build in needs the dump"""
    import mods
    try:
        info = json.load(open(os.path.join(a.game, 'info.json'), encoding='utf-8'))
        tid = int(info['program_id'], 16)
        card = os.path.join(a.game, 'card')
        shutil.rmtree(card, ignore_errors=True)
        with open(os.path.join(a.game, 'card_mods.txt'), 'w', encoding='utf-8', newline='') as f:
            f.writelines(p + chr(10) for p in a.mod)
        for p in a.mod:
            m = mods.Mod(p, tid)
            try:
                if m.code or m.exheader or m.romfs:
                    print(os.path.basename(p) + tr(": the part that is built in (code, exheader, RomFS) needs the game's dump; skipped",
                                                   ': lo que se compila dentro (código, exheader, RomFS) necesita el dump del juego; se omite'),
                          flush=True)
                for member, dest in m.card_files():
                    out = os.path.join(card, *dest.split('/'))
                    os.makedirs(os.path.dirname(out), exist_ok=True)
                    with m.open(member) as src, open(out, 'wb') as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
                if m.textures:
                    print(tr(f'{os.path.basename(p)}: texture pack, {len(m.textures)} files for the card',
                             f'{os.path.basename(p)}: texture pack, {len(m.textures)} archivos para la tarjeta'), flush=True)
            finally:
                m.close()
    except (mods.ModError, OSError, ValueError, KeyError) as e:
        sys.exit(f'*** {e}')


def cmd_extract(a):
    import decrypt
    import dumps
    import mods
    try:
        extract(a, decrypt, dumps, mods)
    except (dumps.DumpError, decrypt.DecryptError, mods.ModError, OSError) as e:  # said plainly, not as a traceback
        sys.exit(f'*** {e}')


def extract(a, decrypt, dumps, mods):
    decrypt.use_keys(a.keys)
    game = dumps.Dump(a.dump)
    if game.kind not in ('game', 'demo'):
        sys.exit(tr(f'{os.path.basename(a.dump)}: this is {"an update" if game.kind == "update" else "DLC" if game.kind == "dlc" else "something else"}, '
                    'not the game. Choose the game first.',
                    f'{os.path.basename(a.dump)}: es {"una actualización" if game.kind == "update" else "DLC" if game.kind == "dlc" else "otra cosa"}, '
                    'no el juego. Elige el juego primero.'))
    extras = []
    for path, kind in ((a.update, 'update'), (a.dlc, 'dlc')):
        if path:
            d = dumps.Dump(path)
            if d.kind != kind or d.unique != game.unique:
                sys.exit(tr(f'{os.path.basename(path)} is not {"the update" if kind == "update" else "the DLC"} of this game.',
                            f'{os.path.basename(path)} no es {"la actualización" if kind == "update" else "el DLC"} de este juego.'))
            extras.append(d)
    encrypted = [d for d in [game] + extras if d.encrypted()]
    if encrypted and not decrypt.have_keys(a.keys):
        sys.exit(tr(f'{os.path.basename(encrypted[0].path)} is encrypted: put boot9.bin and seeddb.bin from your 3DS in '
                    f'{a.keys or decrypt.KEYS_DEFAULT} (or decrypt it first with GodMode9).',
                    f'{os.path.basename(encrypted[0].path)} está cifrado: pon boot9.bin y seeddb.bin de tu 3DS en {a.keys or decrypt.KEYS_DEFAULT} '
                    '(o descífralo antes con GodMode9).'))
    mod_list = [mods.Mod(p, game.title_id) for p in a.mod]
    update = next((d for d in extras if d.kind == 'update'), None)
    dlc = next((d for d in extras if d.kind == 'dlc'), None)
    game_dir = os.path.abspath(a.out)
    tmp = game_dir.rstrip('/\\') + '_decrypting'
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    os.makedirs(game_dir, exist_ok=True)
    for f in os.listdir(game_dir):  # what an earlier extraction left: an update's or DLC's files, or a mod's changes (the gen_* C stays)
        p = os.path.join(game_dir, f)
        if os.path.isfile(p) and (f.endswith(('.bin', '.romfs')) or f.startswith('dlc_') or f == 'info.json'):
            os.remove(p)
    try:
        print(tr(f'{game.title_id:016X}: extracting into {game_dir}', f'{game.title_id:016X}: extrayendo en {game_dir}'), flush=True)
        plain = {d: dumps.Dump(decrypt.to_plain(d.path, os.path.join(tmp, d.kind), d.kind)) if d.encrypted() and d.kind != 'dlc' else d
                 for d in [game] + extras}
        sources = {}
        if dlc:
            sources = decrypt.dlc_contents(dlc.path, tmp) if dlc.encrypted() else dumps.plain_dlc_sources(dlc, tmp)
        last = [-1]

        def prog(what):
            def f(d, t):
                pct = d * 100 // max(1, t)
                if pct // 10 != last[0]:
                    last[0] = pct // 10
                    print(f'  {what}: {pct}%', flush=True)
            return f
        dumps.extract_program(plain[game], game_dir, prog(tr('the game', 'el juego')))
        last[0] = -1
        if update:
            info = dumps.add_update(update, plain[update], game_dir, prog(tr('the update', 'la actualización')))
            print(tr(f'update v{update.version}: its code runs as {info["program_id"]}',
                     f'actualización v{update.version}: su código corre como {info["program_id"]}'), flush=True)
        if dlc:
            n = dumps.add_dlc(dlc, sources, game_dir, prog(tr('the DLC', 'el DLC')))
            print(tr(f'DLC: {n} contents', f'DLC: {n} contenidos'), flush=True)
        mods.apply(mod_list, game_dir, lambda t: print(t, flush=True))
        for m in mod_list:
            m.close()
        with open(os.path.join(game_dir, 'mods.txt'), 'w', encoding='utf-8', newline='') as f:
            f.write(''.join(p + '\n' for p in a.mod))
    finally:
        for d in [game] + extras:
            d.f.close()
        shutil.rmtree(tmp, ignore_errors=True)
    print(tr(f'extracted: {game_dir}', f'extraído: {game_dir}'), flush=True)


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    e = sub.add_parser('extract', help='a dump (and its update, DLC and mods) into a game folder')
    e.add_argument('dump')
    e.add_argument('out', help='games/<name>')
    e.add_argument('--update')
    e.add_argument('--dlc')
    e.add_argument('--mod', action='append', default=[])
    e.add_argument('--keys', help='boot9.bin and seeddb.bin from your own 3DS (default ~/.3ds), for encrypted dumps')
    c = sub.add_parser('cardmods', help="the card's part of mods (texture packs) for an already extracted game")
    c.add_argument('game', help='games/<name>')
    c.add_argument('--mod', action='append', default=[])
    a = ap.parse_args()
    for s in (sys.stdout, sys.stderr):
        if s:
            s.reconfigure(errors='backslashreplace')
    if a.cmd == 'extract':
        cmd_extract(a)
    elif a.cmd == 'cardmods':
        cmd_cardmods(a)


if __name__ == '__main__':
    main()
