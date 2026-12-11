"""Your own screen layouts: where the 3DS's two screens go in the console's 1280x720 picture (the same on a Switch and a Switch 2).

The window's Layouts section edits them; they are kept in ~/.3ds-nx/layouts.json. The ones marked to go with the games are written
to each game's layouts.txt, which the build lays out on the card (3ds-nx/games/<name>/layouts.txt) and the game reads at start
(port/switch/layouts_switch.h), after the five layouts every game has. Nothing is compiled: a layouts.txt put on the card later
gives a game already there the new layouts.

    python tools/switch/layouts.py list                         your layouts
    python tools/switch/layouts.py text                         the layouts.txt the marked ones make
    python tools/switch/layouts.py send <card or ftp://host:port or ttx://host:port> [game ...]
                                                                that file into the games on a console (every game there, or the named)
"""
import json
import os
import sys

W, H = 1280, 720
SCREEN = {'top': (400, 240), 'bottom': (320, 240)}  # the 3DS's own sizes: 5:3 and 4:3
MAX_SENT = 12      # layouts_switch.h: MAX_LAYOUTS less the five built in
MAX_SCREENS = 8    # layouts_switch.h: MAX_ITEMS
MIN_W = 64
MIN_OPACITY = 10   # per cent: a screen less opaque than this can't be found again in the editor or the game
BUILT_IN = ('Side by side', 'Large top', 'Large bottom', 'Top only', 'Bottom only')

HOME = os.path.join(os.path.expanduser('~'), '.3ds-nx')
PATH = os.path.join(HOME, 'layouts.json')


def clean_name(name):
    """as the console's menu can show it: ASCII, 24 characters at most"""
    out = ''.join(c if 32 <= ord(c) < 127 else '?' for c in (name or '').replace('=', '-').replace('#', ' ')).strip()
    return out[:24].strip() or 'Layout'


def opacity_of(item):
    """a screen's opacity in per cent, 10 to 100 (100 when it has none: every layout made before screens had one)"""
    try:
        return max(MIN_OPACITY, min(100, int(round(float(item.get('opacity', 100))))))
    except (TypeError, ValueError):
        return 100


def height_for(screen, w):
    sw, sh = SCREEN[screen]
    return int(round(w * sh / sw))


def width_for(screen, h):
    sw, sh = SCREEN[screen]
    return int(round(h * sw / sh))


def fit(item, keep=True):
    """the screen inside the picture, whole numbers, not smaller than can be read; keep: at its own proportion"""
    w = max(MIN_W, min(W, int(round(item['w']))))
    h = max(MIN_W * 3 // 5, min(H, int(round(item['h']))))
    if keep:
        h = height_for(item['screen'], w)
        if h > H:
            h, w = H, width_for(item['screen'], H)
    item['w'], item['h'] = w, h
    item['x'] = max(0, min(W - w, int(round(item['x']))))
    item['y'] = max(0, min(H - h, int(round(item['y']))))
    return item


def new_screen(screen, items=()):
    """a screen to add: a third of the picture wide, a step away from the last one so it isn't hidden behind it"""
    w = 480 if screen == 'top' else 400
    n = len(items)
    return fit({'screen': screen, 'x': 40 + 36 * (n % 8), 'y': 40 + 36 * (n % 8), 'w': w, 'h': height_for(screen, w), 'opacity': 100})


def center(item, across=True, down=True):
    if across:
        item['x'] = (W - item['w']) // 2
    if down:
        item['y'] = (H - item['h']) // 2
    return item


def arrange(items, how):
    """every screen at its own proportion, as large as they all fit: 'row' side by side, 'column' one over the other,
    'grid' in rows of two. In the order they are in, centred in the picture."""
    items = [i for i in items]
    if not items:
        return items
    if how == 'grid' and len(items) > 2:
        rows = [items[k:k + 2] for k in range(0, len(items), 2)]
        each = H // len(rows)
        for r, row in enumerate(rows):
            ratio = sum(SCREEN[i['screen']][0] / SCREEN[i['screen']][1] for i in row)
            h = min(each, int(W / ratio))
            x = (W - sum(width_for(i['screen'], h) for i in row)) // 2
            for i in row:
                i['w'], i['h'] = width_for(i['screen'], h), h
                i['x'], i['y'] = x, r * each + (each - h) // 2
                x += i['w']
        return items
    if how == 'column':
        # the same width for all would leave the bottom screen taller: the same share of the height each, by its own proportion
        total = sum(SCREEN[i['screen']][1] / SCREEN[i['screen']][0] for i in items)  # heights at width 1
        w = min(W, int(H / total))
        hs = [height_for(i['screen'], w) for i in items]
        y = (H - sum(hs)) // 2
        for i, h in zip(items, hs):
            i['w'], i['h'] = w, h
            i['x'], i['y'] = (W - w) // 2, y
            y += h
        return items
    ratio = sum(SCREEN[i['screen']][0] / SCREEN[i['screen']][1] for i in items)  # widths at height 1
    h = min(H, int(W / ratio))
    x = (W - sum(width_for(i['screen'], h) for i in items)) // 2
    for i in items:
        i['w'], i['h'] = width_for(i['screen'], h), h
        i['x'], i['y'] = x, (H - h) // 2
        x += i['w']
    return items


def snap(item, others, moving=True, near=10):
    """the screen's edges onto the picture's edges and middle and the other screens' edges, when within a few pixels"""
    xs = [0, W, W // 2] + [v for o in others for v in (o['x'], o['x'] + o['w'])]
    ys = [0, H, H // 2] + [v for o in others for v in (o['y'], o['y'] + o['h'])]
    if moving:
        for mine, lines, key, size in ((('x', 'w'), xs, 'x', 'w'), (('y', 'h'), ys, 'y', 'h')):
            best = None
            for line in lines:
                for off in (0, item[size], item[size] / 2):
                    d = line - (item[key] + off)
                    if abs(d) <= near and (best is None or abs(d) < abs(best)):
                        best = d
            if best is not None:
                item[key] += best
    else:  # resizing from the lower right corner: the right edge onto a line
        best = None
        for line in xs:
            d = line - (item['x'] + item['w'])
            if abs(d) <= near and (best is None or abs(d) < abs(best)):
                best = d
        if best is not None:
            item['w'] += best
    return item


def load():
    """[{'name', 'send', 'screens': [{'screen', 'x', 'y', 'w', 'h', 'opacity'}]}]"""
    try:
        with open(PATH, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for lay in data if isinstance(data, list) else []:
        try:
            screens = [fit({'screen': s['screen'], 'x': s['x'], 'y': s['y'], 'w': s['w'], 'h': s['h'], 'opacity': opacity_of(s)}, keep=False)
                       for s in lay['screens'] if s.get('screen') in SCREEN][:MAX_SCREENS]
            out.append({'name': clean_name(lay['name']), 'send': bool(lay.get('send', True)), 'screens': screens})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def save(lays):
    os.makedirs(HOME, exist_ok=True)
    tmp = PATH + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(lays, f, indent=1)
    os.replace(tmp, PATH)


def sent(lays):
    """the layouts that go with the games: marked, with a screen at least, twelve at most"""
    return [l for l in lays if l.get('send', True) and l['screens']][:MAX_SENT]


def text(lays):
    """the layouts.txt the console reads (layouts_switch.h)"""
    lines = ['# your own screen layouts, after the five every game has: made in the 3ds-nx window (Layouts)',
             '# layout = name; then top = x y width height / bottom = x y width height, in 1280x720 pixels',
             '# a fifth number is the screen\'s opacity in per cent (10 to 99): what is behind it, drawn before it, shows through']
    for l in sent(lays):
        lines.append(f'layout = {clean_name(l["name"])}')
        for s in l['screens'][:MAX_SCREENS]:
            s = fit(dict(s), keep=False)
            op = opacity_of(s)
            lines.append(f'{s["screen"]} = {s["x"]} {s["y"]} {s["w"]} {s["h"]}' + (f' {op}' if op < 100 else ''))
    return '\n'.join(lines) + '\n'


def sync_game(game_dir):
    """the game's layouts.txt as your layouts are now. Only once you have made layouts in the window: a layouts.txt written by
    hand in a game's folder is left alone until then. Returns how many layouts went in, or None when nothing was written."""
    if not os.path.isfile(PATH):
        return None
    lays = load()
    path = os.path.join(game_dir, 'layouts.txt')
    body = text(lays)
    try:
        if open(path, encoding='utf-8', newline='').read() == body:
            return len(sent(lays))
    except OSError:
        pass
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(body)
    return len(sent(lays))


def games_on(link, names):
    """of these game folders, the ones the console has"""
    return [n for n in names if link.exists(f'/3ds-nx/games/{n}/exheader.bin')]


def send(link, names, lays=None, log=print):
    """layouts.txt into each of these games on the console, with no build: they have the layouts at their next start"""
    import tempfile
    lays = load() if lays is None else lays
    tmp = os.path.join(tempfile.gettempdir(), '3ds-nx-tools', 'layouts.txt')
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text(lays))
    done = 0
    for n in names:
        link.put(tmp, f'/3ds-nx/games/{n}/layouts.txt')
        log(f'{n}: {len(sent(lays))} layouts')
        done += 1
    return done


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ('list', 'text', 'send'):
        sys.exit(__doc__)
    lays = load()
    if sys.argv[1] == 'list':
        for l in lays:
            print(f'{"x" if l["send"] else " "} {l["name"]}: ' + ', '.join(f'{s["screen"]} {s["w"]}x{s["h"]} at {s["x"]},{s["y"]}' + (f' {opacity_of(s)}%' if opacity_of(s) < 100 else '')
                                                                     for s in l['screens']))
    elif sys.argv[1] == 'text':
        sys.stdout.write(text(lays))
    else:
        if len(sys.argv) < 3:
            sys.exit(__doc__)
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import console_link
        link = console_link.open_link(sys.argv[2])
        try:
            games = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'games')
            names = sys.argv[3:] or games_on(link, sorted(n for n in os.listdir(games) if os.path.isfile(os.path.join(games, n, 'exheader.bin'))))
            send(link, names, lays)
        finally:
            link.close()


if __name__ == '__main__':
    main()
