# Using the tool

Open it with **`3ds-nx.bat`**. The sections are on the left; the bottom bar always shows what is running, with
**Cancel** and **Show log**. During a build it shows the step (**Step 3 of 5**, say), the time so far and, when the step
can tell, the time left in it, and whether this is the game's **first build** (the longest: often 20 minutes to over an
hour) or one **again** (only what changed: much quicker). The log, with every detail, opens by itself only if something
fails. The language (English or Spanish) is in **Settings**.

## 1. Home: requirements

![Home](images/en-home.png)

The list shows what is ready and what is missing: Python, devkitPro (devkitA64), libnx and switch-tools, switch-mesa
(OpenGL), deko3d and uam (they come with 3ds-nx as sources), a C++ compiler for this PC (g++, which makes the deko3d
shaders; **Install the Switch packages** adds it to devkitPro's shell), and the optional items (hacBrewPack and `prod.keys` for the NSP forwarder, your 3DS keys for encrypted
dumps). Optional items are only needed for what their row says. Use the button on a row to fix it, then
**Check again**.

## 2. Game: build a port

![Game](images/en-game.png)

1. **Choose dump…** (`.3ds`, `.cci`, `.cia`), or an already extracted folder. Name, publisher, icon and title ID come
   from the dump.
2. **Short name:** used for the NRO and its folders (lowercase letters, digits, `_`).
3. **Update, DLC and mods:** found automatically when they sit next to the dump; otherwise **Choose…**. See
   [Mods and texture packs](mods-and-textures.md).
4. **Console:** Switch or Switch 2. **Renderer** (Switch): *Both* (recommended: one NRO; it starts with deko3d, the
   fastest, and OpenGL is there for a game that has problems with it), *deko3d* or *OpenGL*.
   **Start screen:** what the screen before the game shows, its *3D banner* or its *icon*. Both go to the card, and the
   game's own menu changes it later.
5. **Build.** The steps and the percentage show at the bottom.

The result is a folder ready for the card, with `switch/` and `3ds-nx/`. A second build of the same game, or of another
game, is much faster: everything already compiled is reused.

Build time depends mostly on the CPU: more cores, faster builds (all cores are used by default).

**Crashed on the console?** If a game closes by itself while you play, it may have reached code the translation did not
find. The game notes that address on the SD card. This button reads the note through the connection chosen in **Console**
and adds it to the game; then **Build** (a few minutes: only what changed is compiled) and **Send port** again. With the
SD card in the PC, **Build** reads it by itself. See [When something goes wrong](troubleshooting.md).

**Add to queue** instead of **Build** lines up several games: each keeps the options it had when added. **At the same
time** builds more than one at once: faster on a strong PC, but on a modest one it can slow everything down or run out of
memory.

## 3. Console: send the port

![Console](images/en-console.png)

Choose the connection (see [Sending to the console](sending.md)), **Test connection**, then **Send port**. The
game appears in the Homebrew Menu. Open it in application mode (hold R while opening a game) for all the memory.

**Saves on the console:** each game has 9 save slots, chosen in the console's start screen options. Here you can back a slot up to
this PC, restore a backup, copy one slot into another, or delete one. Replacing or deleting backs the slot up first.
Close the game on the console before you do: a running game writes its save again.

## 4. Layouts: your own screen layouts

![Layouts](images/en-layouts.png)

Every game has five layouts. Here you draw more: add top and bottom screens (a screen can be there more than once), drag
them, drag a corner to change the size, or use **In a row**, **In a column**, **In a grid** and the centre buttons. The
ticked layouts go with every game you build; **Send layouts** puts them into the games already on the console, with no
build. More in [Screen layouts](layouts.md).

## 5. Textures: texture packs

![Textures](images/en-textures.png)

Send texture packs to the console and turn them on or off per game, without rebuilding. Details in
[Mods and texture packs](mods-and-textures.md#texture-packs-no-rebuild).

## 6. Shaders: share them between your consoles (deko3d only)

![Shaders](images/en-shaders.png)

Export the shaders a console compiled while you played with deko3d, and import them into your other console so it
doesn't compile them again. Details in [Sharing shaders](shaders.md).

## 7. Settings

![Settings](images/en-settings.png)

Paths (devkitPro, games, work folder, your 3DS keys, `prod.keys`, hacBrewPack), language, theme, and the defaults
(console, renderer). Keys stay where they are: they are only read locally and are never copied or uploaded.

## Without the window

Everything the window does can be done with `tools/switch/build_switch.py`; see the
[Switch port reference](../port/switch/README.md) (Spanish).
