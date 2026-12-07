# On the console

## Launch screen

A screen shows before the game:

| Option | What it does |
|---|---|
| **Renderer** | Switch: **deko3d** (fast, talks to the GPU directly) or **OpenGL** (the most tested); both are in the same NRO. Switch 2: **GPU** (OpenGL over Vulkan) or **CPU**. |
| **Resolution (handheld / docked)** | 1x to 5x the 3DS resolution. |
| **Layout** | Screens side by side, large top, large bottom, or top only. |
| **Show FPS** | In a corner. |
| **Show this screen at start** | Turn it off to go straight into the game. |

A starts the game, B goes back to the Homebrew Menu. If you hid the screen, **hold B while opening the game** to see it
again. Choices are kept per game in `sdmc:/3ds-nx/launch/<name>.txt`. If deko3d has trouble with a game, choose OpenGL
here: no rebuild needed.

## Controls

| Switch | 3DS |
|---|---|
| A B X Y, D-pad, L R | Same |
| + / − | Start / Select |
| Left / right stick | Circle Pad / C-stick |
| Touch screen | Bottom screen |
| **L3** | Toggles a **pointer** for the bottom screen: left stick moves it, **ZR** touches |
| **+ and − together** | **Menu**: resolution, FPS, layout, language, advanced options, close the game |
| **R3** | Next screen layout |
| Hold + and − for 6 s | Close the game cleanly |
| Joy-Con 2 in mouse mode (Switch 2) | Moves the pointer |

## Saves

Saves are in `sdmc:/3ds-nx/saves/`, per title ID. Back them up like any other file. Two ports of the same game (for
example with and without a code mod) share the same saves.

## amiibo

When the game looks for an amiibo, the NFC reader opens by itself: hold the figure to the right Joy-Con's stick or the
center of the Pro Controller. Without a reader the game simply sees no figure.

## Shaders

The PC leaves a pack with the game's shaders in `sdmc:/3ds-nx/cache/<title ID>/`. Shaders the console meets while
playing are compiled once (a short stutter that one time) and kept. To take them to another of your consoles, see
[Sharing shaders](shaders.md).

## Texture packs and mods

See [Mods and texture packs](mods-and-textures.md).

## Screen sharing

With Toronja Link, another console can show and touch the bottom screen. Open it from the menu (+ and −).

## If something goes wrong

- The game freezes or closes: try the other renderer on the launch screen first.
- The game's log is `sdmc:/3ds-nx/saves/<TITLE ID>/log.txt` (the previous run's is `log.txt.prev`). It is what to
  attach when reporting a problem; check it before sharing.
- More in the [Switch port reference](../port/switch/README.md) (Spanish).
