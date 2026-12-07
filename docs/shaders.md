# Sharing shaders between your consoles (deko3d only)

> [!IMPORTANT]
> This only applies to the **deko3d** renderer, so **only between Switch 1 consoles**. Switch 2 ports have no deko3d
> renderer, and deko3d shaders are compiled for the Switch 1's GPU, which the Switch 2 can't use. OpenGL on Switch 1
> and the GPU renderer on Switch 2 keep their own shader cache in another format, which this does not share.

## Why

When you build a port, the PC compiles every shader it can find in the game's files and puts them in the port. While
you play with deko3d, the console still meets a few shaders the files didn't show; it compiles each of those once (a
short stutter the first time an effect appears) and keeps it in `sdmc:/3ds-nx/cache/<TITLE ID>/`.

A shader pack (`.3dsnx-shaders` file) carries those shaders to your other console, so it doesn't have to compile them
again and doesn't stutter in the same places.

## How

In the tool's **Shaders** section:

1. **Export from the console where you played.** Choose the connection to that console, pick the game (or
   **Look on the console** to list the games that have shaders there, with how many each has), then **Export…** and
   save the `.3dsnx-shaders` file.
2. **Import into your other console.** Choose the connection to the other console, choose the `.3dsnx-shaders` file:
   the tool shows which game it is for and how many shaders it has, and picks that game under **Add them to** (you can
   pick another region of the same game there). **Import** copies them into that game's
   `sdmc:/3ds-nx/cache/<TITLE ID>/` folder, adding them to what the console already had (nothing is lost). Close the
   game first: it reads its shaders when it starts.

The file holds only compiled shaders for one game, identified by its title ID. Share it only between your own
consoles: vertex shaders are translations of the game's own code.

## Compile the new ones on the PC

**Compile the new ones** (SD card or FTP connection): the shaders the game asked for on the console and didn't have yet
are fetched, compiled on the PC and sent back, so they are ready the next time you open the game.
