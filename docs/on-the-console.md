# On the console

## Start screen

Before the game, a screen shows it as a 3DS's HOME Menu does: the game's **3D banner**, moving, with its jingle. The
banner turns a little as you move the console or the controller. Two buttons sit under it:

- **A, Start:** starts the game.
- **Y, Options:** opens the options below. B or Y there goes back to the banner.
- **B:** back to the Homebrew Menu.

| Option | What it does |
|---|---|
| **Renderer** | Switch: **deko3d**, the fastest and the best choice for every game, or **OpenGL**, slower, for a game that has problems or won't start with deko3d; both are in the same NRO. Switch 2: **GPU** (OpenGL over Vulkan) or **CPU**. |
| **Save slot** | 1 to 9: each slot is a separate save for this game. |
| **Resolution (handheld / docked)** | 1x to 5x the 3DS resolution. |
| **Screen layout** | Screens side by side, large top, large bottom, top only, bottom only, or [one of your own](layouts.md). |
| **Show FPS** | In a corner. Off unless you turn it on; kept per game. |
| **Game language** | The game's language, from the ones its region has. |
| **The start screen shows** | **The 3D banner**, or **the game's icon** on a plate of glass. The jingle plays with either. The tool sets which one a port starts with; a game without a banner shows its icon. |
| **Show the start screen** | Turn it off to go straight into the game. |

If you hid the screen, **hold B while opening the game** to see it again. Choices are kept per game in
`sdmc:/3ds-nx/launch/<name>.txt`. If deko3d has trouble with a game, choose OpenGL here: no rebuild needed.

## Controls

| Switch | 3DS |
|---|---|
| A B X Y, D-pad, L R | Same |
| + / − | Start / Select |
| Left / right stick | Circle Pad / C-stick |
| Touch screen | Bottom screen |
| **L3** | Toggles a **pointer** for the bottom screen: left stick moves it, **ZR** touches |
| **+ and − together** | **Menu**: resolution, FPS, layout, language, advanced options, close the game |
| **R3** | Next screen layout (the menu's **Layouts on R3** chooses which ones take part) |
| Hold + and − for 6 s | Close the game cleanly |
| Joy-Con 2 in mouse mode (Switch 2) | Moves the pointer |

## Saves

Saves are in `sdmc:/3ds-nx/saves/`, per title ID. Each game has 9 save slots, chosen in the start screen's options (slot 1 is
the one every save made before slots is in; slots 2 to 9 are `slot2/` to `slot9/` there). The tool's **Console** section
backs them up, restores, copies and deletes them. Two ports of the same game (for example with and without a code mod)
share the same saves.

## In-game menu (+ and −)

The menu never changes the console's clocks. While it is open, a line at the top left (Switch 1) says the clocks recommended
for that game, from what was measured while you played it, or that no change is recommended: set them with a clock tool such
as sys-clk. The official maximums are CPU 1785, GPU 460 handheld and 768 docked, memory 1600 MHz.

Every option is kept per game. **Restore default options** (press A twice) puts them all back.
**Advanced options** holds what only helps a game that looks or runs wrong:

- **Show resolution**: the resolution the game is drawn at, under the frame rate.
- **Show clocks and load**: three short lines under the frame rate, the CPU, GPU and memory clocks in MHz and how busy
  each is (the GPU's load is Switch 1 only).
- **Log**:
  - **Normal** (the default): start-up, problems, and the game's speed every 10 s.
  - **Detailed**: everything. Use it when reporting a problem.
  - **Crashes only**: start-up, plus the last lines before a crash or a freeze.
- **Local play**: see [Local play](#local-play) below.
- **One eye (3D games)**: on by default. A game that draws the top screen once for each eye, though the 3D is off,
  draws it once: the picture is the same and the game runs faster. It turns itself off in a game where the two
  passes are not alike. Turn it off if a game's top screen looks wrong.
- **Start screen shows**: the 3D banner or the game's icon, as on the start screen's options.

## Local play

Games with local wireless multiplayer, Download Play rooms included, can play between consoles that each run their own
port of the same game. **Advanced options > Local play**:

- **Local wireless** (the default): the consoles find each other by themselves, with no router.
- **Same network**: consoles on the same Wi-Fi or LAN.
- **Off**.

With local wireless, both consoles must open the game as the same title: the same forwarder (the NSP the tool makes)
installed on both, or the Homebrew Menu opened over the same game on both. With **Same network** any title will do.

![Local play between two consoles](images/local-play.png)

It takes effect the next time the game starts. It works between consoles running 3ds-nx ports, not with a real 3DS.

## Miis

Games that ask for the console's Miis get the ones made in **the Switch's own Mii editor** (System Settings > Mii): the
first one is the player's. A console with no Mii of its own lends its stock ones.

## amiibo

When the game looks for an amiibo, the NFC reader opens by itself: hold the figure to the right Joy-Con's stick or the
center of the Pro Controller. Without a reader the game simply sees no figure.

A figure that has never been given an owner and a nickname: when the game asks for that, the console's own amiibo settings
open. Set it up there, then hold the figure to the reader again in the game.

While the screens are shared with Toronja Link, the figure can also be held to the other console's reader: it is read there,
and what the game saves to it is written there (hold it to the reader again when that console asks).

## Shaders

The PC leaves a pack with the game's shaders in `sdmc:/3ds-nx/cache/<title ID>/`. Shaders the console meets while
playing are compiled once (a short stutter that one time) and kept. To take them to another of your consoles, see
[Sharing shaders](shaders.md).

## Texture packs and mods

See [Mods and texture packs](mods-and-textures.md).

## Screen sharing

With Toronja Link, another console can show the game's screens, touch the bottom one and play with its own controller,
motion controls and amiibo reader included. Turn it on from the menu (+ and −): **Share screens**.

The two consoles find each other on the same network, or by local wireless with no router: for that one, open Toronja
Link from the Album's Homebrew Menu, or as the same title as the game (the Homebrew Menu over the same game on both
consoles).

![Screen sharing with Toronja Link](images/toronja-link.png)

## If something goes wrong

- The game closes by itself while you play: it may have reached code the translation did not find. The tool fixes it:
  see [When something goes wrong](troubleshooting.md#the-game-closes-by-itself-in-the-middle-of-playing).
- The game freezes or looks wrong: try the other renderer in the start screen's options (Y) first.
- The game's log is `sdmc:/3ds-nx/saves/<TITLE ID>/log.txt` (the previous run's is `log.txt.prev`). It is what to
  attach when reporting a problem. Set **Advanced options > Log** to **Detailed** and do it again first, and check the
  log before sharing it.
- Every case, step by step: [When something goes wrong](troubleshooting.md). More in the
  [Switch port reference](../port/switch/README.md) (Spanish).
