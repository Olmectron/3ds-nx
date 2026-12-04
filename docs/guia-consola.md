# En la consola

## La pantalla de inicio

Al abrir un port aparece una pantalla antes del juego:

| Opción | Qué hace |
|---|---|
| **Renderizador** | Switch: dice cuál abriste, **deko3d** (`<juego>-dk.nro`, rápido: habla directo con la GPU) u **OpenGL** (`<juego>.nro`, el más estable y probado). Switch 2: se elige **GPU** (OpenGL sobre Vulkan) o **CPU**. |
| **Resolución (portátil / dock)** | Veces la resolución del 3DS, de 1x a 5x. |
| **Layout** | Pantallas lado a lado, la de arriba grande, la de abajo grande, o solo la de arriba. |
| **Mostrar FPS** | En una esquina. |
| **Mostrar esta pantalla al iniciar** | Apágala para entrar directo al juego. |

**Iniciar el juego** con A. B vuelve al Homebrew Menu. Si ocultaste la pantalla, **mantén B al abrir el juego** para
verla otra vez. Lo que eliges se guarda por juego en `sdmc:/3ds-nx/launch/<nombre>.txt`.

Si deko3d da problemas con un juego, abre el otro NRO (el que no termina en `-dk`): no hace falta recompilar.

## Controles

| Switch | 3DS |
|---|---|
| A B X Y, cruceta, L R | igual |
| + / − | Start / Select |
| Stick izquierdo / derecho | Circle Pad / C-stick |
| Pantalla táctil | Pantalla de abajo |
| **L3** (presionar el stick izquierdo) | Activa o quita el **puntero** para la pantalla de abajo: el stick izquierdo lo mueve, **ZR** toca |
| **R3** (presionar el stick derecho) | **Menú**: resolución, FPS, layout, idioma, cerrar el juego |
| Mantener + y − 1.5 s | Cerrar el juego de forma limpia |
| Joy-Con 2 en modo mouse (Switch 2) | Mueve el puntero |

## amiibo

Cuando el juego busca un amiibo, el lector NFC se abre solo: acerca la figura al stick derecho del Joy-Con o al centro
del Pro Controller. Si el NFC está apagado, no hay control con lector o la figura no se puede leer, para el juego
simplemente no hay figura: sigue buscando sin congelarse, y el lector se vuelve a intentar cada segundo (por si
conectas un control mientras tanto).

## Shaders

La PC deja un paquete con los shaders del juego en `sdmc:/3ds-nx/cache/<title id>/`. Los que la consola encuentra al
jugar se compilan una vez y se guardan; para llevarlos a otra consola tuya usa la sección **Shaders** de la
[herramienta](guia-herramienta.md#4-shaders-compartirlos-entre-tus-consolas).

## Texture packs y mods

Sin recompilar, como en los emuladores de 3DS:

- **Texture packs:** `sdmc:/3ds-nx/textures/<TITLE ID>/` (o `sdmc:/3ds-nx/load/textures/<TITLE ID>/`), con el mismo
  formato de PNG y `pack.json` de esos emuladores. Se cargan en segundo plano; mientras, se ve la textura original.
- **Mods de RomFS:** `sdmc:/3ds-nx/mods/<TITLE ID>/romfs/<ruta>` reemplaza ese archivo del juego (o de su
  actualización). Solo archivos que el juego ya tiene.

En `sdmc:/3ds-nx/switch.txt`: `textures = 0|1`, `texture_mb = 256` (memoria para las imágenes) y `mods = 0|1`.

## Pantalla compartida

Con toronja-link, otra consola puede mostrar y tocar la pantalla de abajo. Se abre desde el menú (R3). Detalles en la
[referencia del port](../port/switch/README.md#compartir-pantallas-con-otra-consola-toronja-link).

## Si algo sale mal

Ver [Si el juego se congela o se cierra](../port/switch/README.md#si-el-juego-se-congela-o-se-cierra).
