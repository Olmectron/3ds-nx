# Mods and texture packs

A port is the game's code already translated and compiled. That decides where each kind of mod goes:

| Kind of mod | Files | Where it goes | Rebuild? |
|---|---|---|---|
| **Texture pack** | `tex1_*.png`, `pack.json` (Citra/Azahar format) | The card, from the **Textures** section | No |
| **RomFS mod** (models, text, sounds, textures inside the game's files) | a `romfs/` folder | Built in from the **Game** section, or the card's `3ds-nx/mods/<title ID>/romfs/` | Not needed on the card |
| **Code mod** | `code.bin`, `code.ips`, `code.bps`, `exheader.bin` | Built in from the **Game** section | **Yes** |
| Luma plugin | `.3gx` | Not supported: it changes the game in memory while it runs | — |
| Cheats | Gateway / Action Replay codes | Not supported yet | — |

> [!IMPORTANT]
> **Anything that changes code must be added when the port is built.** The code on the console is already
> recompiled, so a patch to the original code has nothing to apply to. Add the mod in the **Game** section and build
> again.

## Texture packs (no rebuild)

![Textures section](images/en-textures.png)

1. Open **Textures** and choose the connection to the console (SD card, FTP, Toronja Transfer or local folder).
2. **File…** (`.zip`, `.7z`, `.rar`) or **Folder…** to choose the pack.
3. The tool reads it:
   - If the pack names its game (a folder named with the 16-digit title ID), it says which game it is for.
   - If it doesn't, it asks you to **choose the game** (or type its title ID).
   - If the mod also contains code, exheader or RomFS parts, a red box explains that those parts must be built in,
     with an **Add to the build** button.
4. Give the pack a name and **Send to the console**. With **Turn it on when done** checked, it is enabled right away.

In **On the console**, **Read the console** lists every game's packs:

- **Turn on** moves a stored pack into the game's folder. The pack that was on goes back to storage.
- **Turn off** moves the active pack back to storage.
- **Delete** removes a stored pack from the card.

Close the game before changing packs. Texture packs need the OpenGL (GPU) renderer.

### Folders on the card

```
sdmc:/3ds-nx-mods/<TITLE ID>/<pack name>/   packs sent from the PC, waiting
sdmc:/3ds-nx/textures/<TITLE ID>/           the pack that is on (the folder the game reads)
sdmc:/3ds-nx/textures/<TITLE ID>/.3dsnx-pack  the active pack's name, so it can go back to storage
```

One pack is on per game, as in Citra. A pack you copied by hand into `3ds-nx/textures/<TITLE ID>/` shows as
"set by hand"; turning it off stores it as `pack-anterior`.

Over the SD card, a local folder and FTP, turning a pack on or off is an instant move. Over Toronja Transfer it is
instant with version 1.2.0 or later; older versions copy the pack through the PC.

## Mods built into the port

![Mods in the Game section](images/en-game.png)

In **Game → Update, DLC and mods**, add mods with **File…** or **Folder…**. Accepted layouts:

- Luma's: `luma/titles/<TITLE ID>/` with `romfs/`, `code.ips` / `code.bps` / `code.bin`, `exheader.bin`.
- The same files without the `luma/titles/<TITLE ID>/` folders.
- Several versions side by side (one folder per game version): the tool picks the one made for your dump.

Each mod shows what is built in and what is copied to the card. Mods apply in list order, each over the previous one.
A mod for another region or edition of the game is refused with the title ID it was made for.

Code patches that grow the game's data segment and put new code there are supported: the tool finds that code and
recompiles it with the game.

## RomFS mods on the card (no rebuild)

Files under `sdmc:/3ds-nx/mods/<TITLE ID>/romfs/<path>` replace that file of the game (or of its update) at run time.
Only files the game already has. Turn it off with `mods = 0` in `sdmc:/3ds-nx/switch.txt`.

## Settings in `sdmc:/3ds-nx/switch.txt`

| Key | Default | Meaning |
|---|---|---|
| `textures` | 1 | Load texture packs |
| `texture_mb` | 256 | Memory for decoded texture pictures |
| `mods` | 1 | Load RomFS mods from `3ds-nx/mods` |
