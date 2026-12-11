# When something goes wrong

Start here: **back up your saves** (the tool's **Console** section does it), then find your case below.

## The tool doesn't open, or asks for Python again

`3ds-nx.bat` looks for Python 3.10 or newer in this order: the `py` launcher, `python` on the PATH (not the Microsoft
Store's stand-in, which isn't a Python), then the folders Python installs into (`%LocalAppData%\Programs\Python`,
`C:\Program Files`, `C:\`). If none is found, or only an older one, it says so and opens python.org.

What it tried is written to **`launcher.log`**, beside `3ds-nx.bat`: send that file with a report.

## The game closes by itself in the middle of playing

The most likely cause is **missing code**. It is expected now and then, and the tool fixes it for you.

**Why it happens.** 3ds-nx translates the game's code to C on your PC, before the game ever runs. To do that it reads
the whole program and follows every call, every table of functions in the data, and the gaps between the functions it
already knows. That finds nearly everything. What it cannot see is an address the game only works out while it runs.
An emulator never has this problem because it translates code at the moment it is reached, on the console; a Switch port
has no translator on board, so code that was never translated cannot run.

**What the game does.** When it reaches such an address it writes it down and **keeps running**: that code is run
instruction by instruction by a small interpreter on the console, much slower than translated code but enough to go on.

- the address goes to `sdmc:/3ds-nx/saves/<title ID>/missing_functions.txt`;
- the log (`log.txt` in the same folder) has `[interp] no recompiled code at … interpreted from now on, slowly`.

If a spot of the game is slow where it wasn't, or a list of missing functions is on the card, the steps below put that
code in the port. Only an address that isn't the game's code at all (a jump to nowhere) still closes the game, with
`no recompiled code at 0x…` at the end of the log. Your save is not touched either way.

**What you do.**

1. In the tool, open **Game** with that game chosen and press **Crashed on the console?**, then **Read from the
   console**. It reads the list through the connection chosen in **Console** (the SD card in the PC, FTP or Toronja
   Transfer) and adds the addresses to the game.
2. Press **Build**. Only the files that changed are compiled, so this takes a few minutes, not a full build.
3. **Send port** again and keep playing from your save.

With the SD card in the PC, **Build** reads the list by itself: you can skip step 1.

Each missing address costs one such round. If the tool says **nothing new** and the game still closes at the same place,
it is a different problem: see [Reporting a problem](#reporting-a-problem).

From the command line: `python tools/switch/build_switch.py games/<name> --sd <card>` does the same.

## The game stops at the start

- It may need the 3DS system files (shared font, Mii data): import them in **Home**.
- Try the other renderer in the start screen's options (Y; hold B while the game starts if the screen is turned off).
- Open it in application mode (hold R while opening a game from the HOME menu), not from the album: the album gives
  homebrew very little memory.

## The start screen's banner is not smooth

- The GPU draws the start screen. A start that ended during that screen's first half second leaves the file
  `sdmc:/3ds-nx/launch/start-screen-gpu.trying` on the card, and from then on the screen is drawn without the GPU, so
  that a console where the GPU's drawing fails still starts its games. Delete that file to have the GPU draw it again.

## It looks wrong

- Try the other renderer in the start screen's options (Y).
- In the in-game menu (+ and −), **Advanced options**: change one option at a time. **Restore default options** undoes
  them all.
- With a texture pack or a mod, try without it to see which one it is.

## It is slow or stutters

- A short stutter the first time something appears is a shader being compiled on the console; it is kept afterwards.
  See [Sharing shaders](shaders.md).
- Open the in-game menu. If the game is under its speed, the menu says what the limit is (the GPU, the game's own code,
  or the render thread) and what helps, the recommended option first.
- On Switch 1, a line at the top left says the clocks recommended for that game. 3ds-nx never changes the console's
  clocks; set them with a clock tool such as sys-clk, at your own risk past the official maximums.
- **Advanced options > Show resolution** and **Show clocks and load** put small readings under the frame rate while you
  play.

## Reporting a problem

1. In the in-game menu, set **Advanced options > Log** to **Detailed**.
2. Make it happen again.
3. Take `sdmc:/3ds-nx/saves/<title ID>/log.txt` (the run before it is `log.txt.prev`), and `missing_functions.txt` if
   it is there.
4. Say which console, which renderer, and what you were doing. Read the log before sharing it, and never share dumps,
   keys or built ports.
