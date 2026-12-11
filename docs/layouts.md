# Screen layouts

A 3DS has two screens; the console has one. A layout says where each of the two goes in the console's picture.

## The five every game has

| Layout | What you see |
|---|---|
| **Side by side** | Top screen on the left, bottom on the right |
| **Large top** | Top screen large, bottom small beside it |
| **Large bottom** | Bottom screen large, top small beside it |
| **Top only** | The top screen alone, as large as fits |
| **Bottom only** | The bottom screen alone, as large as fits |

Choose one in the start screen's options or in the menu (+ and −). **R3** goes to the next one while you play; the menu's
**Layouts on R3** chooses which ones take part.

## Your own

![The Layouts section](images/en-layouts.png)

In the window's **Layouts** section:

1. **New layout**, and give it a name (it is what the game's menu shows).
2. Place the screens. The dark rectangle is the console's picture (1280×720, the same on a Switch and a Switch 2); the
   top screen is blue, the bottom one orange.
   - **Drag** a screen to move it. Edges catch on the picture's edges and middle, and on the other screens.
   - **Drag its corner** to change the size. **Keep proportion** holds the screen's own shape; turn it off to stretch.
   - **In a row**, **In a column**, **In a grid**: all the screens placed for you, as large as they fit.
   - **Centre across**, **Centre down**, **As large as fits**: for the screen you clicked.
   - **Add top screen** / **Add bottom screen**: a screen can be there more than once (8 in a layout at most). Touch
     works on every bottom screen shown.
   - The X, Y, width and height boxes take exact numbers.
   - **Opacity** (10 to 100%) for the screen you clicked: below 100%, the screens drawn before it show through. Use
     **Bring to front** to put it over another.
3. Tick the layouts that should go with your games (12 at most).

Then:

- **New builds** take the ticked layouts by themselves. The **Game** section shows them too, to tick or untick before a
  build.
- **Games already on the console:** in **Layouts**, choose the connection and press **Send layouts**. Nothing is built;
  the layouts are there the next time the game starts.

Your layouts come after the five in the game's menu and on R3.

> Three screens or more cost nothing with a GPU renderer. The software renderer draws each one on the CPU, so a game that
> is already slow there may lose a little speed.

## The file

The layouts travel as `3ds-nx/games/<name>/layouts.txt` on the card, which you can also write by hand:

```
layout = Stacked
top = 240 0 800 480
bottom = 480 480 320 240
```

Each `top` or `bottom` line is `x y width height` in the 1280×720 picture, and may end with a fifth number: the screen's
opacity in per cent (10 to 100; 100 without it), as in `bottom = 960 480 320 240 60`. Names are plain letters, 24 at most.
Screens are drawn in the order written, so a later one covers an earlier one (or shows it through, with less than 100%).
Delete the file to go back to the five. Ports built before this option read the line and ignore the fifth number.
