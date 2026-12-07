# Sending to the console

The **Console**, **Textures** and **Shaders** sections share one connection setting:

| Connection | When | Notes |
|---|---|---|
| **SD card** | The console's card in a reader on this PC | The fastest |
| **FTP** | An FTP server running on the console (ftpd, or the Homebrew Menu's own) | Type its IP address and port (usually 5000) |
| **Toronja Transfer** | The Toronja Transfer app open on the console (port 28302) | Faster than FTP; every file is checked with a CRC |
| **Local folder** | Any folder on this PC | Lays out `switch/`, `3ds-nx/` and the rest there, ready to copy to a card later |

**Test connection** says what was reached (free space on a card, the app's version over Toronja Transfer).

## Toronja Transfer

[Toronja Transfer](https://github.com/Olmectron/toronja/releases) is a small homebrew app that moves files between a
PC and the console's SD card. Copy its NRO for your console to `/switch/`, open it from the Homebrew Menu, and it shows
its address. Press + to close it.

Version 1.2.0 adds moving, copying and deleting folders on the card, so the **Textures** section turns packs on and off
instantly through it, as with FTP.

> [!NOTE]
> FTP and Toronja Transfer have no password. Use them only on a local network you trust, and close the app when you
> are done.

## Layout on the card

```
sdmc:/switch/3ds-nx/<name>.nro        the port (Homebrew Menu entry)
sdmc:/3ds-nx/games/<name>/            the game's data
sdmc:/3ds-nx/saves/<TITLE ID>/        saves
sdmc:/3ds-nx/cache/<TITLE ID>/        shaders
sdmc:/3ds-nx/textures/<TITLE ID>/     the active texture pack
sdmc:/3ds-nx-mods/<TITLE ID>/         texture packs waiting to be turned on
sdmc:/3ds-nx/mods/<TITLE ID>/romfs/   RomFS mods
```
