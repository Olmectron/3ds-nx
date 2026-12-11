# 3ds-nx

Turns **your own** 3DS games into native Nintendo Switch homebrew (NRO) by static recompilation: the game's ARM code
is translated to C and compiled for the Switch, and the 3DS GPU, audio and services are reimplemented. It is not an
emulator: each game becomes a program of its own.

> [!WARNING]
> **Use at your own risk.** 3ds-nx is unofficial software provided "as is", with no warranty of any kind. The authors
> are not responsible for any damage, data loss, lost saves, bricked consoles, bans or other consequences of using it.
> **Back up your SD card and your saves before you start**, and only use dumps of games you own. See
> [Disclaimer](#disclaimer).

![The 3ds-nx window](docs/images/en-home.png)

## What it does

- **One window for everything** (Windows): checks the requirements, reads your dump with its update, DLC and mods,
  builds the port and sends it to the console.
- **Switch and Switch 2.** Switch: deko3d (the fastest, the default) and OpenGL in one NRO. Switch 2: GPU (OpenGL
  over Vulkan) or CPU.
- **Texture packs** in the Citra/Azahar format, managed from the window, with no rebuild.
- **Screen layouts:** five in every game, plus your own, drawn in the window and sent with no rebuild.
- **Code mods** (code.ips/.bps, exheader, RomFS) built into the port.
- **Shaders ready from the first start**, and shareable between your consoles (deko3d).
- **Sending to the console** through the SD card in your PC, FTP, Toronja Transfer, or a local folder.
- **On the console:** a start screen with the game's 3D banner and jingle and its settings (save slot, resolution,
  layout, language, New 3DS mode for games that use the C-stick and ZL/ZR), buttons you can touch, and an in-game menu
  per game.
- **What the games can use:** amiibo, local multiplayer between consoles (Download Play rooms included), motion
  controls, the console's own Miis, and a second console as the other screen through Toronja Link. See
  [Playing on the console](#playing-on-the-console).

## Requirements

3ds-nx **includes no games, keys or Nintendo files**. You need:

| What | For |
|---|---|
| Your own dumps (`.3ds`, `.cci`, `.cia`), plus update and DLC if you have them | The game |
| `boot9.bin` and `seeddb.bin` from your 3DS | Encrypted dumps only |
| System files from your 3DS (shared font, Mii) | Some games load them from the console |
| `prod.keys` from your Switch | Only for the NSP forwarder (a HOME menu icon) |

On the PC: Windows 10 or later, Python 3.10+ and devkitPro. The window checks all of this and tells you what is missing.
On the console: a Switch or Switch 2 that runs homebrew.

## Quick start

1. **Back up** your SD card and your saves.
2. Double-click **`3ds-nx.bat`**. The first time it installs the window's library (Flet).
3. **Home:** install whatever the list says is missing, then **Check again**.
4. **Game:** choose your dump, optionally its update, DLC and mods, then **Build**.
5. **Console:** choose how to reach the SD card and **Send port**.
6. On the console, open the game from the Homebrew Menu (preferably in application mode: hold R while opening a game).

Texture packs: **Textures** section, see [Mods and texture packs](docs/mods-and-textures.md). Your own screen layouts:
**Layouts** section, see [Screen layouts](docs/layouts.md).

## Playing on the console

What a port can do once it runs. Each has its section in [On the console](docs/on-the-console.md).

### amiibo

The console's own NFC reader stands in for the 3DS's. When the game looks for an amiibo the reader opens by itself:
hold the figure to the right Joy-Con's stick or the middle of the Pro Controller. The game reads the figure and writes
to it as on a 3DS. A figure with no owner or nickname yet is set up in the console's own amiibo settings, which open
when the game asks.

![amiibo](docs/images/amiibo.png)

### Local multiplayer

Games with local wireless multiplayer, Download Play rooms included, play between consoles that each run their own
port of the same game. It works between consoles running 3ds-nx ports, not with a real 3DS. Two ways, chosen in the
in-game menu (**Advanced options > Local play**):

- **Local wireless** (the default): no router. Both consoles must open the game **as the same title**: the same
  forwarder (the NSP the tool makes) installed on both, or the Homebrew Menu opened over the same game on both.
- **Same network**: both consoles on the same Wi-Fi or LAN. Any title will do.

![Local multiplayer](docs/images/local-play.png)

### A second console as the other screen (Toronja Link)

[Toronja Link](https://github.com/Olmectron/toronja/tree/link-touch/tools/gameshare/receiver-nx) is a small homebrew
app for a second Switch or Switch 2. It shows the game's top or bottom screen, and sends back its touches, buttons,
motion and amiibo reader, so two consoles work as the 3DS's two screens. The second console needs no game. Turn it on
from the in-game menu (+ and −): **Share screens**.

- **Same network:** nothing else to set up.
- **Local wireless** (no router): open Toronja Link from the Album's Homebrew Menu, or as the same title as the game.

![Screen sharing with Toronja Link](docs/images/toronja-link.png)

### Companion apps

Both come with each [release](https://github.com/Olmectron/3ds-nx/releases), for the Switch and the Switch 2, and are
open source in [Olmectron/toronja](https://github.com/Olmectron/toronja):

| App | What it is for |
|---|---|
| **[Toronja Link](https://github.com/Olmectron/toronja/tree/link-touch/tools/gameshare/receiver-nx)** | The second console of screen sharing (above) |
| **[Toronja Transfer](https://github.com/Olmectron/toronja/tree/main/tools/transfer-nx)** | Receives the port from the tool over the network, faster than FTP. See [Sending to the console](docs/sending.md) |

### Also

- **Motion controls** from the Joy-Con or Pro Controller, for games that use the 3DS's gyroscope.
- **Miis:** games get the ones made in the Switch's own Mii editor; the first one is the player's.
- **New 3DS mode** (start screen > Settings > Controls): the right stick as the C-stick, and ZL/ZR, for games made
  for them. Turn it on only for games that use them.
- **9 save slots** per game, and the game's language, chosen before it starts.

## How it works, and its one catch

The game's code is translated on your PC, before it runs. The tool reads the whole program to find every function, and
finds nearly all of them. Now and then a game reaches code that could only be found while running: it then **keeps
running**, that code interpreted slowly on the console, and notes the address on the SD card (`missing_functions.txt`).

The fix takes a few minutes and no skill: in **Game**, press **Crashed on the console?**, then **Build** (only what
changed is compiled) and **Send port** again, and that code runs at full speed. Most games never need it.
Details in [When something goes wrong](docs/troubleshooting.md).

## Documentation

- [Using the tool](docs/tool-guide.md): every section of the window, step by step
- [Mods and texture packs](docs/mods-and-textures.md): what needs a rebuild and what doesn't
- [Screen layouts](docs/layouts.md): the five every game has, and how to make your own
- [On the console](docs/on-the-console.md): start screen, in-game menu, controls, local play, Miis, amiibo, screen
  sharing
- [When something goes wrong](docs/troubleshooting.md): a game that closes (missing code), looks wrong or runs slow, and
  how to report it
- [Sending to the console](docs/sending.md): SD card, FTP, Toronja Transfer, local folder
- [Sharing shaders](docs/shaders.md) between your consoles (deko3d only)
- [Switch port reference](port/switch/README.md) (Spanish): `switch.txt`, command line, forwarder, deko3d, Switch 2
- [Architecture](ARCHITECTURE.md) and [the Wii U port](docs/wiiu.md) this project comes from

## Built on

- **[3dsrecomp](https://github.com/nathsou/3dsrecomp)** by Nathan Soufflet (EUPL-1.2): the recompiler and runtime.
- **[3Dii U](https://github.com/J-Glitch2502/3dii-u)**: the Wii U port this one starts from.
- **[devkitPro](https://devkitpro.org/)**, libnx, switch-mesa, **[deko3d](https://github.com/devkitPro/deko3d)** and
  **[UAM](https://github.com/devkitPro/uam)**.

Full notices are in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

## Disclaimer

- **No warranty.** The software is provided "as is", without warranty of any kind. You use it at your own risk. The
  authors and contributors are not liable for any damage to your hardware, software or data, lost saves, corrupted SD
  cards, console bans, or any other harm resulting from its use.
- **Your own backups.** Keep backups of your SD card, saves and NAND before installing or running homebrew. Running
  homebrew on a console may carry risks of its own; follow the instructions of the tools you use for that.
- **Your own games only.** Use only dumps you made yourself from games and consoles you own. A built port contains
  code from your game: it is for your own consoles, **do not share or distribute it**, and do not share keys, dumps or
  system files.
- **Not affiliated with Nintendo.** 3ds-nx is an independent project, not affiliated with, endorsed or sponsored by
  Nintendo. "Nintendo Switch", "Nintendo 3DS" and other names are trademarks of their respective owners, used only to
  describe compatibility.
- **Mods are third-party content.** Mods and texture packs belong to their authors and come with their own terms;
  3ds-nx only applies them to your own copy.
- **Network transfers** (FTP, Toronja Transfer) have no password: use them only on a local network you trust.

## License

[EUPL-1.2](LICENSE).
