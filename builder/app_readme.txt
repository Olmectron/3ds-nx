3Dii U Builder {version} (beta)
=========================

3Dii U Builder turns your own 3DS game dumps into games you install on your Wii U. There's nothing else to install: this folder is the whole program.


WHAT YOU NEED

- A Windows 10 or 11 PC (64-bit). While a game builds, drive C: needs about three times the game's size free.
- Your 3DS game dump: a .3ds, .cci, .cia, .cxi or .app file, encrypted or decrypted. Its update and DLC too, if you want them in.
- For encrypted dumps: boot9.bin and seeddb.bin from your own 3DS, from GodMode9. Put them in C:\Users\<you>\.3ds, or choose their folder in the builder.
  - boot9.bin: open [M:] MEMORY VIRTUAL, highlight boot9.bin and press Y, then open [0:] SDCARD, press Y again and choose Copy.
  - seeddb.bin: press HOME, choose More..., then Build support files. It lands in gm9/out on the SD card.
  Each row under "Your Files" in the builder has an "Info" button with these steps, and the Help page's questions and answers have them too.
- Your Wii U's otp.bin, from your own console's NAND backup. The game is packed with it. The builder never shows the key and never stores it.
- A Wii U with Aroma and WUP Installer GX2, and its SD card.
- Your 3DS's system files: a few small files every 3DS keeps in its own memory, the system font many games write their text in, the
  parts Miis are drawn from and the list of bad words games check typed names against. Games load them from the console, so dumps don't
  have them: Mii games stop without the Mii parts, and game T without the word list. From your own 3DS, either way:
  - Azahar: File > Set Up System Files, with the Artic Setup Tool running on your 3DS. The builder then finds them by itself.
  - GodMode9: [1:] SYSNAND CTRNAND > title holds them in two folders, 0004009b (the font and the Mii parts) and 000400db (the word list).
    Highlight 0004009b and press Y, open [0:] SDCARD, press Y again and choose Copy (not Move); then copy 000400db the same way, next to it.
    In the builder, press "Folder" next to "3DS System Files" and choose that 0004009b folder. Copied this way the files are
    encrypted, so the builder needs your 3DS keys (boot9.bin) to read them.
  The builder also looks in Citra's user folder, and in Downloads, Desktop and Documents. It copies them once and keeps them for every game after.


GETTING STARTED

1. Unzip the whole "3Dii U Builder" folder to a short path such as C:\Games. Keep the engine folder next to the exe, and don't run it from inside the zip.
   If Windows says a path is too long while unzipping, or the builder says files are missing, unzip it again into a shorter folder.
2. Open "3Dii U Builder.exe". This beta isn't signed, so Windows may say it "protected your PC": click "More info", then "Run anyway".
3. Click the big "+" tile (or press Ctrl+O) and choose your dump. The builder then asks about the game's update, DLC and mods.
4. Under "Your Files", each light turns cyan once the builder has that file.
5. Under "Put it on", choose your SD card or a folder, then press "Build It!".
   Big games take a while: the game's code is recompiled for the Wii U and its shaders are compiled ahead of time.
   The first build also compiles the builder's own runtime, so it takes a few minutes longer than the rest.
6. Put the SD card in the Wii U and install the game with WUP Installer GX2.
   If you installed an earlier build of the same game, delete it first (System Settings > Data Management), then install the new one. Deleting a game deletes its saves.


WHICH GAMES WORK

- "Complete on Wii U": finished. Confirmed on a real Wii U to run as the game should, with no known problems left:
  game M2.
- "Plays on Wii U": tested on a real Wii U, and it plays; some things may still be rough:
  game T, game M4, one engine: game M5, game M5,
  one engine: game M8 + game M7, one engine: game M7,
  game L, game L,
  and The Legend of game Z1 (the American version).
  Either badge shows when your dump is the same edition that was tested. They were tested without updates.
- "Runs in Cemu" (the Games page): built with this builder and played in the Cemu emulator, not yet on a real Wii U:
  game M3, game Z2, game S, game K, game R,
  game W, game A: game A, game I, game M1, game Y
  and The Legend of game Z3.
- The right stick is a New 3DS's C-stick, and ZL and ZR are its own, for games that support the Circle Pad Pro: a New 3DS answers
  them as one, and so does the Wii U. game Z3 needs it to get past its Circle Pad Pro screen.
- "Untested": every other game, and any game with a mod. It may play, it may not start, or it may stop partway.
  Reports on these games help the most.


IF A GAME RUNS SLOWLY OR FREEZES ON THE WII U

- Turn off the SDCafiine and FTP (FTPiiU) plugins while you play: open Aroma's plugin menu (L + D-pad Down + Minus), switch both off, then
  start the game again. Aroma comes with FTPiiU switched on. It works on the same processor cores as the game and holds it up: games have
  slowed to a crawl and frozen with their sound looping until it was off. With SDCafiine on, a tester's game M2 ran very
  slowly everywhere.
- The first time a game shows a new kind of scene it can stutter for a moment while the console makes that scene's shaders. It keeps them,
  so the next time is smooth.


UPDATES

- When it starts, the builder asks GitHub for the list of its releases; it only downloads the one you choose. If there's an update, the
  Build page offers it; Help > Check for updates asks again at any time.
- Press "Update" and the new version is downloaded into the builder's data folder, %LOCALAPPDATA%\3Dii U Builder\app. It opens from then
  on: at once with "Restart now", or the next time you start the builder. The folder you unzipped is never changed.
- If an update goes wrong: hold Shift while starting the builder to open the copy you unzipped, or delete the folder
  %LOCALAPPDATA%\3Dii U Builder\app and the copy you unzipped runs again. A version that fails to start is set aside by itself, and
  Help > Check for updates offers it again.


REPORTING A PROBLEM

- If a build fails, press "Details" and copy what it says.
- Say which game it is (title and region), and whether you added an update, DLC or a mod.
- For a game that goes wrong on the Wii U, say where in the game it happens and what you saw.


WHAT STAYS ON YOUR PC

- The builder works in %LOCALAPPDATA%\3Dii U Builder.
  It keeps its compiled runtime there for the next game, plus up to 2 GB of each game's compiled code, so building a game again
  (with its update, or after a Builder update) only compiles what changed. It deletes each game's other work files when the build ends.
  Deleting that folder frees the space; the builder makes it again.
- The games don't use the SD card: their saves, settings and the shaders your console makes for them stay on the console.
- Your dumps are never changed. Your keys are only read.
- The games you build are made from your dumps and your keys: don't share them.

- When you pick a game, the builder downloads its cover art from GameTDB (art.gametdb.com) for the game's start-up screens and Wii U Menu icon.
  It sends only the four letters of the game's product code. The "Art" pill on the game's tile lets you choose your own picture for the start-up screens, another for the Wii U Menu icon, or remove them to use the game's icon.
  Its "GamePad bezel" line takes a picture the GamePad shows beside the screens, a bezel or overlay, in place of black: any picture, scaled to fill
  the GamePad (854x480), its edges cut where its shape differs. "GamePad start screen" gives the GamePad a start-up picture of its own,
  shown as it is (the TV's otherwise), and "This game's sound" a start-up sound for that game alone, in place of the one for all games.
- With a SteamGridDB key (Help page, "Art and sound"; the key is free, on steamgriddb.com under Preferences, API) each game gets a banner for
  its start-up screens and an icon for the Wii U Menu from SteamGridDB instead. The builder sends the game's name (and its names in other
  regions, if SteamGridDB doesn't know this one) and your key there, and nothing else; the key stays in the builder's settings on this PC.
- A start-up sound is yours to add (Help page, "Art and sound"): choose a WAV file and every game you build plays it while it starts.
- The builder asks GitHub for the list of its releases, and downloads one from there only when you press "Update".

UI and art design by syntcity.

The builder comes with no game, no game data and no keys. This is a beta, with no warranty.
Third-party notices.txt lists the open-source software it carries.
