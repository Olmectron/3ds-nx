"""An NSP that starts a game's NRO from the HOME menu, as an installed title: nx-hbloader built to load that NRO, packed with
hacBrewPack and your own console's keys. Started this way the game has the application's memory without holding R.

    python tools/switch/make_forwarder.py games/<name> --keys <prod.keys> --hbloader <nx-hbloader source> --hacbrewpack <hacbrewpack.exe> [--out dir]

The NRO must be at sdmc:/switch/3ds-nx/<name>.nro (build_switch.py --sd lays it out so). The title ID is 01FF3D followed by the 3DS
title's own digits, so each game's forwarder has its own. A second folder of the same title (a copy built with a mod) gets the next ID. Installing it needs a CFW with signature patches (Atmosphere and its
sigpatches); the keys are only read, by hacBrewPack, and never copied anywhere.
"""
import argparse
import json
import re
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))).replace('\\', '/')
sys.path.insert(0, ROOT + '/tools/switch')
import build_switch  # noqa: E402  (names and icon from the game's SMDH)

DKP_MSYS = 'C:/devkitPro/msys2/usr/bin/bash.exe'


def msys(cmd, cwd):
    """a command in devkitPro's MSYS2, with its make and devkitA64"""
    r = subprocess.run([DKP_MSYS, '-lc', f'export DEVKITPRO=/opt/devkitpro; cd "{cwd}" && {cmd}'], stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, errors='replace')
    if r.returncode:
        sys.exit(r.stdout[-3000:])
    return r.stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('game')
    ap.add_argument('--keys', required=True, help="your console's prod.keys (Lockpick_RCM)")
    ap.add_argument('--hbloader', required=True, help='a checkout of switchbrew/nx-hbloader')
    ap.add_argument('--hacbrewpack', required=True)
    ap.add_argument('--out', default=ROOT + '/build_switch/nsp')
    ap.add_argument('--work', default=None)
    ap.add_argument('--video-capture', action='store_true',
                    help="let the console's capture button record video in this game (the HOME menu's NACP VideoCapture: Enable)")
    args = ap.parse_args()
    # absolute: hacBrewPack runs in the work folder, where a relative path (the window's third_party/nxtools/...) means nothing
    args.keys, args.hbloader, args.hacbrewpack = (os.path.abspath(p) for p in (args.keys, args.hbloader, args.hacbrewpack))

    game_dir = os.path.abspath(args.game).replace('\\', '/')
    name = os.path.basename(game_dir.rstrip('/'))
    with open(game_dir + '/info.json', encoding='utf-8') as f:
        program = int(json.load(f)['program_id'], 16)
    # Two folders of one 3DS title (a game and a copy of it built with a mod) would get the same ID, and installing one forwarder would
    # replace the other's: the others, in name order after the shortest, go 0x2000 apart (application IDs are multiples of that)
    same = []
    for other in os.listdir(os.path.dirname(game_dir)):
        try:
            with open(f'{os.path.dirname(game_dir)}/{other}/info.json', encoding='utf-8') as f:
                if int(json.load(f)['program_id'], 16) == program:
                    same.append(other)
        except (OSError, KeyError, ValueError):
            pass
    same.sort(key=lambda n: (len(n), n))
    variant = same.index(name) if name in same else 0
    if variant > 7:
        sys.exit(f'{len(same)} folders of this title: only 8 can have a forwarder each')
    tid = '01ff3d%06x%04x' % ((program >> 8) & 0xffffff, variant * 0x2000)  # 0004000000123400 -> 01ff3d0001234000 (npdmtool takes no higher)
    long_name, publisher = build_switch.game_names(game_dir)
    title = long_name or name
    work = (args.work or ROOT + '/build_switch') + f'/forwarder_{name}'
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)

    # the loader, made to load this game's NRO, with the forwarder's title ID in its NPDM
    src = work + '/hbloader'
    shutil.copytree(args.hbloader, src, ignore=shutil.ignore_patterns('.git', 'build', '*.nso', '*.npdm'))
    main_c = open(src + '/source/main.c', encoding='utf-8').read()
    assert '#define DEFAULT_NRO "sdmc:/hbmenu.nro"' in main_c, 'nx-hbloader has changed: DEFAULT_NRO is not where this expects it'
    main_c = main_c.replace('#define DEFAULT_NRO "sdmc:/hbmenu.nro"', f'#define DEFAULT_NRO "sdmc:/switch/3ds-nx/{name}.nro"')
    open(src + '/source/main.c', 'w', encoding='utf-8', newline='\n').write(main_c)
    # the title ID in place, in the text as it is (npdmtool's parser takes the file's own layout, not a rewritten one)
    text = open(src + '/hbl.json', encoding='utf-8').read()
    assert text.count('"0x010000000000100D"') == 3, "nx-hbloader's hbl.json has changed: its title ID isn't where this expects it"
    text = text.replace('"0x010000000000100D"', f'"0x{tid}"').replace('"name": "hbloader"', f'"name": "{name[:15]}"')
    # an application, not the album applet nx-hbloader's NPDM is made for: as an applet, the game's libnx couldn't open AM when the title
    # was started from HOME (2345-0031, InitFail_AM, 2026-11-21)
    text, n = re.subn(r'("type":\s*"application_type",\s*"value":\s*)2', r'\g<1>1', text)
    assert n == 1, "nx-hbloader's hbl.json has changed: its application_type isn't where this expects it"
    open(src + '/hbl.json', 'w', encoding='utf-8', newline='\n').write(text)
    print(msys('make 2>&1 | tail -3', src).strip())
    nso = next((f for f in os.listdir(src) if f.endswith('.nso')), None)
    npdm_out = next((f for f in os.listdir(src) if f.endswith('.npdm')), None)
    if not nso or not npdm_out:
        sys.exit('nx-hbloader built no .nso/.npdm')

    exefs, control = work + '/exefs', work + '/control'
    os.makedirs(exefs)
    os.makedirs(control)
    shutil.copy(f'{src}/{nso}', exefs + '/main')
    shutil.copy(f'{src}/{npdm_out}', exefs + '/main.npdm')
    # the HOME menu's name and icon (hacBrewPack puts the title ID and the names in every language)
    r = subprocess.run([build_switch.TOOLS + 'nacptool' + build_switch.EXE, '--create', title, publisher or '3ds-nx', '1.0.0', control + '/control.nacp'],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode:
        sys.exit(r.stdout)
    # recording with the capture button: the NACP's VideoCapture byte (0x3035; 0 disabled, nacptool's default, 2 enabled)
    with open(control + '/control.nacp', 'r+b') as f:
        f.seek(0x3035)
        f.write(bytes([2 if args.video_capture else 0]))
    print('video recording with the capture button: ' + ('on' if args.video_capture else 'off'))
    icon = build_switch.game_icon(game_dir, work + '/icon.jpg')
    if icon:
        shutil.copy(icon, control + '/icon_AmericanEnglish.dat')

    os.makedirs(args.out, exist_ok=True)
    r = subprocess.run([args.hacbrewpack, '-k', args.keys, '--titleid', tid, '--titlename', title[:255], '--titlepublisher', (publisher or '3ds-nx')[:127],
                        '--exefsdir', exefs, '--controldir', control, '--noromfs', '--nologo', '--nspdir', work + '/nsp', '--ncadir', work + '/nca',
                        '--tempdir', work + '/temp', '--backupdir', work + '/backup'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                       errors='replace', cwd=work)
    print('\n'.join(l for l in r.stdout.splitlines() if 'key' not in l.lower() or 'error' in l.lower())[-1500:])
    nsps = [f for f in os.listdir(work + '/nsp')] if os.path.isdir(work + '/nsp') else []
    if r.returncode or not nsps:
        sys.exit('hacBrewPack made no NSP')
    out = f'{args.out}/{name} [{tid}].nsp'
    shutil.move(f'{work}/nsp/{nsps[0]}', out)
    print(f'{out}: {os.path.getsize(out) >> 10} KB')


if __name__ == '__main__':
    main()
