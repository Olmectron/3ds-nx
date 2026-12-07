# 3ds-nx: juegos de 3DS → Nintendo Switch (1)

Port para Switch del pipeline de [3Dii U](https://github.com/J-Glitch2502/3dii-u): el código ARM del juego se recompila a C
(`third_party/3dsrecomp`), y ese C se compila con **devkitA64 + libnx** a un `.nro` que corre desde el Homebrew Menu.

**Estado: experimental.** El runtime y el port compilan y enlazan sin errores con devkitA64 (GCC 16.1) y libnx, y dan un `.nro`.
Esto se probó con un juego sintético mínimo. Todavía **no se ha corrido en una consola ni con un juego real**.

Igual que 3Dii U, este repositorio no trae juegos, llaves ni archivos de Nintendo. Todo sale de tus propios dumps.

## En qué se diferencia del port de Wii U

| | Wii U (`port/wiiu`) | Switch (`port/switch`) |
|---|---|---|
| CPU | PowerPC big-endian: lecturas con byte-swap (`lwbrx`) | AArch64 little-endian, igual que el 3DS: memoria directa, sin swaps |
| Memoria del guest | bloque plano de 512 MB | bloque plano de 512 MB (`memalign`): no hay reservas de 4 GiB con commit diferido |
| Gráficos | GX2 con shaders precompilados (CafeGLSL) | **rasterizador por software** del runtime (tiene rutas NEON para AArch64) |
| Núcleos | guest en core 1, GPU en core 2 | guest en core 1, GPU (raster) en core 2, input/audio/present en core 0 |
| Audio | 2 voces AX | `audout`, remuestreado de 32728 Hz a 48 kHz |
| Teclado | teclado propio dibujado | el applet de teclado de la consola (`swkbd`) |
| Paquete | WUP firmado con la llave de tu `otp.bin` | `.nro` homebrew: no lleva llaves ni firma |

Los cambios al runtime compartido son pocos y van bajo `#ifdef __SWITCH__`:
- `core.cpp`: reserva de memoria del guest.
- `kernel.cpp`: pila de 8 MB por hilo del guest (sale del heap) y fijar los hilos del guest al core 1.
- `loader.cpp`: la zona horaria local (newlib no tiene `tm_gmtoff`).

## Requisitos

- [devkitPro](https://devkitpro.org/wiki/Getting_Started) con el grupo `switch-dev` (devkitA64, libnx, `elf2nro` y `nacptool`).
- Python 3, para el recompilador y el build.
- Una Switch con CFW (Atmosphère) y el Homebrew Menu.
- **Abrirlo desde un juego manteniendo R (title takeover)**, no desde el Álbum. El modo applet solo deja ~440 MB, y el guest
  necesita 512 MB más los hilos. El programa lo revisa al arrancar y te avisa.

## La ventana (lo más fácil)

Doble clic en `3ds-nx.bat` (en la raíz del proyecto). Si falta Python, el archivo abre su página de descarga.

1. **Requisitos**: revisa devkitPro y sus paquetes de Switch, Pillow, hacBrewPack, nx-hbloader y tus `prod.keys`. Cada cosa que
   falte tiene su botón: descarga e instala devkitPro, abre una consola con `pacman` para los paquetes, instala Pillow con pip,
   baja hacBrewPack y nx-hbloader a `third_party/nxtools/`, o trae tus `prod.keys` de la consola por FTP (a `~/.3ds-nx/`, nunca al repo).
2. **Juego**: elige el dump descifrado y un nombre corto; luego cada paso con su botón, o «Todo». Compilar ya traduce a C solo
   cuando hace falta.
3. **Consola**: IP y puerto del FTP (ftpd), probar la conexión y leer el log del juego.

Los ajustes se guardan en `~/.3ds-nx/gui.json`.

## Compilar un juego (línea de comandos)

```bash
python tools/extract_game.py <tu dump descifrado> games/<nombre>
python tools/find_entries.py games/<nombre> --write
python tools/cro_entries.py games/<nombre>
python tools/win/build3ds.py gen <nombre>
python tools/win/build3ds.py trial <nombre> 20000
python tools/switch/build_switch.py games/<nombre> --sd out/sd
```

En Windows, si el repo está en una ruta muy larga, usa `--work C:/nxb` (o la variable `THREEDS_NX_WORK`). Así los objetos
quedan dentro del límite de 260 caracteres.

`find_entries.py` y `cro_entries.py` encuentran el código que solo se alcanza a mano (decodificadores de video, tablas de saltos):
sin ellos, game Z1 se detuvo al reproducir el video de una piedra. El `trial` en PC es opcional, pero se recomienda mucho. En la consola no se puede compilar al momento el código que se le escapó
al análisis estático: ese código simplemente falta. El trial lo encuentra y lo agrega a `functions.txt`. Después vuelve a correr `gen`.

Si aun así la consola llega a una dirección sin código, la guarda en `sdmc:/3ds-nx/saves/<title id>/missing_functions.txt`.
Compila otra vez con `--sd <la tarjeta>` y el build la suma sola a `functions.txt`. Cuando son pocas direcciones nuevas no se
recompila el juego entero a C: solo se escriben esas funciones (`tools/switch/patch_entries.py`, en `code_patch_NNN.c`) y se
vuelve a enlazar, unos minutos en lugar de la hora del juego más grande. `--full-gen` lo regenera todo.

Luego copia `out/sd/switch/` y `out/sd/3ds-nx/` a la raíz de la SD:

```
sdmc:/switch/3ds-nx/<nombre>.nro
sdmc:/3ds-nx/games/<nombre>/      exheader.bin code.bin romfs.bin exefs/ [update_romfs.bin dlc_*] [system_archives/]
sdmc:/3ds-nx/saves/<title id>/    partidas guardadas y log.txt
```

## Ajustes sin recompilar: `sdmc:/3ds-nx/switch.txt`

El menú del juego (L3) escribe este archivo de nuevo al cerrarse. También se puede editar a mano:

```
res_handheld = 3       # resolución interna, en veces la del 3DS (1 a 5), en modo portátil
res_docked = 4         # ... y en dock (4x = 1600x960 la pantalla superior)
show_fps = 1           # fps en una esquina
layout = 0             # 0 lado a lado, 1 superior grande, 2 inferior grande, 3 solo superior
renderer = gl          # gl: la GPU del Switch (OpenGL/Mesa); soft: el rasterizador por software
uber = 1               # un shader nuevo se dibuja al instante con uno general (sin tirón); el suyo se compila en los cuadros siguientes, uno por cuadro, y se guarda para el siguiente inicio
gpu_vs = 1             # vertex shaders: 0 en la CPU, 1 en la GPU, 2 en la GPU comparando cada uno con la CPU (diagnóstico)
gpu_threads = 3        # hilos del rasterizador, contando el hilo de GPU (core 2): de 1 a 4
worker_cores = 0,1     # el core de cada worker después del hilo de GPU
textures = 1           # texture packs de sdmc:/3ds-nx/textures/<title id>/ (solo con renderer = gl)
texture_mb = 256       # MB de imágenes de los packs que se guardan decodificadas (las menos usadas se sueltan)
mods = 1               # archivos de sdmc:/3ds-nx/mods/<title id>/romfs/ en lugar de los del juego
```

Cada 2 segundos, `log.txt` anota los fps del juego, qué tan ocupados están el hilo de GPU y los hilos del juego, y los
*underruns* de audio. Con esos números se decide qué ajustar.

Cada etapa de shader (vertex y fragment) se compila una sola vez y se combinan con *program pipelines*. Todas las que usa
una sesión se anotan en `sdmc:/3ds-nx/cache/<title id>/`, y al iniciar el juego se compilan todas antes del primer cuadro
(una pantalla negra más larga al principio, y luego sin tirones donde ya se jugó). Compilar en otro hilo no funciona con
este Mesa (los programas de un contexto compartido no son válidos en el otro) y no tiene caché de disco.

## Texture packs y mods (sin recompilar)

- **Texture packs** con el formato de Citra/Azahar/Toronja: la carpeta del juego, `<title id>` en 16 dígitos hexadecimales
  (p. ej. `0004000000033500`), en `sdmc:/3ds-nx/textures/` (o `sdmc:/3ds-nx/load/textures/`), con los PNG en cualquier
  subcarpeta (`tex1_<ancho>x<alto>_<HASH>_<formato>[_mip<n>].png`) y su `pack.json` si lo trae (`use_new_hash`,
  `skip_mipmap`, `flip_png_files`, y `"textures"` que da a un archivo más hashes). Sin `pack.json` se usa el hash antiguo,
  como en Citra. Las imágenes se decodifican en otro hilo: la textura del juego se ve hasta que la suya está lista. Solo PNG
  (los DDS/KTX y los mapas normales `.norm.png` se ignoran); solo con `renderer = gl`.
- **Mods de RomFS** al estilo LayeredFS de Luma: `sdmc:/3ds-nx/mods/<title id>/romfs/<ruta>` reemplaza ese archivo del
  RomFS (el del update, si el update lo trae). Por ahora solo archivos que el juego ya tiene; los nuevos se ignoran.
- `log.txt` dice qué se encontró: `[tex] pack: N replacements ...` y `[mods] N romfs files replaced ...`.

## Mods en la herramienta (ventana «Compilar un juego»)

En «Actualización, DLC y mods» se añaden varios mods, cada uno como carpeta, `.zip`, `.7z` o `.rar` (los dos últimos los lee el
`tar.exe` de Windows), en el orden de la lista. Cada fila dice qué hará con él:

- **Se compila dentro**: lo de Luma (`luma/titles/<title id>/`): `code.bin`, `code.ips`/`code.bps`, `exheader.bin` y `romfs/`. Necesita
  elegir el dump del juego (se extrae de nuevo con los mods; `games/<nombre>/mods.txt` dice con cuáles se extrajo). Si el mod trae
  varias versiones del parche (una carpeta por versión del juego, p. ej. `v100/3ds`, `v110/citra`), se usa la que su `code.bps` dice
  hecha para el código del juego. Del `exheader.bin` de un mod solo se toma la distribución del código (sus bytes 0x10–0x3F); el title
  id, el de las partidas y los permisos siguen siendo los del juego. Si el parche agrega código donde crece la sección de datos (como
  lo hacen algunos parches grandes), ese código se detecta y se recompila también (`extra_texts` en `info.json`).
- **Se copia al final a la tarjeta**: un texture pack (`load/textures/<title id>/`, `tex1_*.png`, `pack.json`) va a
  `games/<nombre>/card/` y el build lo deja en `3ds-nx/textures/<title id>/` de la carpeta lista. Esto funciona también con una carpeta
  ya extraída (sin dump). Los archivos de otro title id (otra región) del mismo paquete se ignoran.

En «Enviar a la consola», además de tarjeta SD, FTP y Toronja Transfer, **Carpeta local** deja el port en cualquier carpeta de la PC con
las carpetas de la tarjeta (`switch/3ds-nx/`, `3ds-nx/games/`, `3ds-nx/textures/`, `3ds-nx/nsp/`...), listo para copiarlo a la raíz de
una tarjeta después.

## Controles

| Switch | 3DS |
|---|---|
| A B X Y, cruceta, L R | igual |
| ZL ZR | L R; o ZL ZR del Circle Pad Pro / New 3DS si el juego los lee |
| + / − | Start / Select |
| Stick izquierdo | Circle Pad |
| Stick derecho | C-stick |
| Pantalla táctil | pantalla inferior, donde esté dibujada |
| Presionar el stick izquierdo (L3) | activa o quita el puntero para tocar la pantalla de abajo (en dock o sin tocar la pantalla): el stick izquierdo lo mueve y ZR toca |
| + y − juntos | menú: resolución portátil/dock, layout, layouts de R3, mostrar fps, idioma del juego, opciones avanzadas, restaurar opciones, cerrar el juego |
| Presionar el stick derecho (R3) | siguiente layout de pantalla, de los marcados en el menú |
| Mantener B al abrir el juego | muestra la pantalla de inicio aunque se haya ocultado (renderizador, resolución, layout) |
| Mantener + y − juntos 6 s | cerrar el juego de forma limpia, con cuenta regresiva (logs completos, vuelve al menú HOME) |
| Giroscopio de los Joy-Con | giroscopio y acelerómetro (la orientación de los ejes no está calibrada) |

En el menú: arriba/abajo elige, izquierda/derecha o A cambia, B regresa o cierra; + y − juntos también lo cierran. El juego no
recibe botones mientras está abierto. Todas las opciones son de cada juego (`sdmc:/3ds-nx/launch/<juego>.txt`); "Restore
default options" (A dos veces) las regresa a las de fábrica. "Advanced options" tiene solo lo que sirve para un juego no
probado que se vea o corra mal con lo de fábrica: GPU effects, vertex shaders en CPU, exact vertex depth y Log one frame
(para un reporte).
El idioma se toma de la consola la primera vez; el que se elige en el menú se guarda para ese juego (`settings.ini` en su
carpeta de partidas) y se aplica al reiniciar el juego. Un shader nuevo se dibuja unos cuadros con el shader general (lento en esta GPU) mientras se compila el suyo, uno por cuadro.

## Archivos de sistema del 3DS (fuente compartida, Mii)

Algunos juegos los cargan de la consola misma: game P game P se detiene sin la fuente compartida (`0004009b00014002`) y game K
game K sin los datos de Mii (`0004009b00010202`). Vienen de **tu** 3DS: copia `tools/switch/3ds-nx archivos de sistema.gm9` a `gm9/scripts/` de la SD del 3DS y córrelo en
GodMode9 (HOME → Scripts): deja `0004009b` y `000400db` en `gm9/out/3ds-nx`. Pasa la SD a la PC e importa esa carpeta en la ventana
(«Requisitos» → «Archivos de sistema del 3DS»). Descifrarlos usa pyctr y el `boot9.bin` de tu 3DS (Luma deja uno en `luma/backups/`), en `~/.3ds/`.
También sirve la carpeta de usuario de Azahar tras «Set Up System Files». Quedan en `games/system_archives/` y cada compilación los
copia a `sdmc:/3ds-nx/games/<nombre>/system_archives/`.

## Forwarder NSP (ícono en el HOME menu)

```bash
python tools/switch/make_forwarder.py games/<nombre> --keys <prod.keys> --hbloader <checkout de nx-hbloader> --hacbrewpack <hacbrewpack.exe>
```

Genera `build_switch/nsp/<nombre> [01FF3D...].nsp`: nx-hbloader modificado para abrir `sdmc:/switch/3ds-nx/<nombre>.nro`, con el
nombre y el ícono del juego. Las `prod.keys` son las de tu consola (Lockpick_RCM); hacBrewPack solo las lee y nunca se copian
(`*.keys` está en `.gitignore`). Se instala con DBI o Tinfoil, y necesita Atmosphère con *sigpatches*. Al abrirse desde el HOME
menu, el juego tiene toda la memoria de una aplicación, sin tener que mantener R. El NRO sigue siendo el que se actualiza: un
build nuevo del juego no necesita otro NSP.

## Compartir pantallas con otra consola (toronja-link)

En el menú del juego (L3) → **Share screens**: `Off`, `Wi-Fi network` (la red en la que ya está la consola) o `Local wireless`
(esta consola crea una red local, LDN; mientras tanto se sale de su Wi-Fi, así que el FTP se corta). La otra consola abre
**toronja-link.nro**, el receptor de [Toronja](https://github.com/Olmectron/toronja): 3ds-nx habla su mismo protocolo (GameShare,
UDP 28300), así que no hace falta otro programa. El receptor elige qué ver (pantalla de abajo, de arriba o las dos), y sus
botones, palancas y toques llegan al juego como si fueran de esta consola; también puede pedir el sonido.

- La imagen va como JPEG, a 30 cuadros por segundo como máximo y al tamaño nativo del 3DS (320×240, 400×240 o 400×480). Solo
  cuesta algo mientras hay un receptor conectado. Si el enlace pierde paquetes, baja sola la calidad y los cuadros por segundo.
- En `Local wireless` las dos consolas tienen que correr **como el mismo título**: abre 3ds-nx y toronja-link con R sobre el
  mismo juego en las dos (el sistema solo deja unirse a redes del mismo título). Con el forwarder NSP el título es otro: usa el
  NRO para esto.
- Por qué video y no "mandar los gráficos": dibujar del otro lado pediría mandar cada textura, cada lista de vértices y cada
  cambio de la memoria que usa el GPU, sin perder ni un paquete, y un segundo renderer completo en el receptor. Se puede, pero es
  otro proyecto; el JPEG de 320×240 ya cabe en ~10 paquetes por cuadro.

## Switch 2 (opcional)

Con [ounce-devkit](https://github.com/ouncebrew/ounce-devkit) instalado junto a devkitPro (`sh install.sh` en la consola MSYS2 de
devkitPro, o el botón de la pestaña Requisitos), `--target switch2` compila las mismas fuentes con libounce en lugar de libnx y el
OpenGL de OunceVK en lugar de switch-mesa:

```bash
python tools/switch/build_switch.py games/<nombre> --target switch2 --sd out/sd
```

Sale `build_switch/switch2/<nombre>/<nombre>.nro`, y en la tarjeta `switch/3ds-nx/<nombre>-switch2.nro` al lado del de Switch; los
archivos del juego son los mismos. En la ventana: pestaña Juego → **Consola**: Switch, Switch 2 o Las dos. Compila y enlaza; en una
Switch 2 todavía no se ha probado.

## deko3d (experimental, rama `deko3d`)

`--backend deko3d` compila el mismo backend gráfico (`gl_backend.cpp`, con todo lo que sabe de los render targets del 3DS) sobre
`port/switch/dkgl.cpp`, que es el OpenGL que ese archivo usa, hecho con deko3d (la API gráfica nativa de la Switch) en lugar de Mesa:

```bash
python tools/switch/build_switch.py games/<nombre> --backend deko3d --sd out/sd
```

Sale `build_switch/dk/<nombre>/<nombre>.nro`, en la tarjeta `switch/3ds-nx/<nombre>-dk.nro` (al lado del de OpenGL, con los mismos
datos del juego) y `3ds-nx/dksh/` con los shaders base. En la ventana: pestaña Juego → **Gráficos (Switch)** → deko3d.

Con `--backend both` sale un solo `switch/3ds-nx/<nombre>.nro` con los dos renderizadores: la mitad de deko3d se enlaza
aparte (`ld -r`), sus funciones se renombran y un salto por función (`renderer_thunks.S`) elige cuál corre según lo que se
escogió en la pantalla de inicio. `THREEDS_NX_TWO_NROS=1` vuelve a los dos NRO separados. Los dos renderizadores comparten la
carpeta de caché del juego: OpenGL salta los textos de shader que dejó deko3d (`#version 450`) y compila los suyos.

Metadatos del NRO: nombre e ícono del juego (cambiables con `--title` e `--icon`, que acepta JPG, PNG, BMP o WebP y lo ajusta a
256×256), autor tal cual el del juego (sin opción para cambiarlo) y versión `v<versión del título>` de la actualización
(`v0` sin ella); un NRO de un solo renderizador añade " (deko3d)" u " (OpenGL)".

**Por qué:** con Mesa, cada shader se compila *en la consola* (~75 ms cada uno: los tirones) y cada draw pasa por la validación de
Mesa (50–100 µs). deko3d no compila nada en la consola y un draw son unas cuantas palabras en una lista de comandos.

**Los shaders se compilan en la PC:**

1. La consola busca cada shader por el hash de su texto en `sdmc:/3ds-nx/dksh/` (`v_<hash>.dksh`, `f_<hash>.dksh`).
2. El que no está lo escribe ahí mismo como `.glsl` y mientras tanto dibuja con el shader general («uber») si es de fragmentos, o
   sombrea los vértices en el CPU si es de vértices: más lento, pero nada se detiene ni tartamudea.
3. En la PC, `python tools/switch/dk_shaders.py sync --ftp <ip>:5000` (o `--sd I:`; en la ventana, pestaña Consola → «Compilar
   shaders nuevos») baja esos textos, los compila con `uam` y regresa los `.dksh`. Al abrir el juego otra vez ya los usa.

La carpeta `dksh` se puede compartir entre personas con el mismo juego y el mismo build: solo tiene shaders que escribió el generador
de este proyecto, compilados; nada del juego. Los 12 shaders que necesita cualquier juego vienen en `port/switch/dksh/`
(`python tools/switch/dk_shaders.py fixed` los rehace si cambian `shadergen.cpp` o `shader_text.h`).

**Estado:** compila y enlaza; **todavía no ha corrido en una consola**. Se enlaza con la versión de depuración de deko3d, que revisa
cada llamada y escribe en el log (`[dk] error …`) lo que encuentre mal. Dos convenciones se pueden voltear sin recompilar en
`sdmc:/3ds-nx/dkgl.txt` si algo sale al revés: `flip_winding = 1` (caras al revés) y `flip_present = 1` (imagen de cabeza). No
tiene: la revisión de vértices de `gpu_vs = 2`.

## Si el juego se congela o se cierra

- `sdmc:/3ds-nx/saves/<title id>/log.txt` (y `log.txt.prev`, la sesión anterior): cada 10 s los relojes del CPU y GPU, la
  temperatura, y los tiempos del GPU.
- `sdmc:/3ds-nx/hang.txt`: si el vigilante deja de dar vueltas 8 s, otro hilo que no toma ningún candado escribe aquí quién tiene
  el candado del kernel y qué hace cada hilo del juego.
- `sdmc:/atmosphere/crash_reports/`: el reporte de Atmosphère; con el `.elf` de ese mismo build (`build_switch/<nombre>/`) cada
  dirección se traduce a su función (`aarch64-none-elf-addr2line -f -C -e <nombre>.elf 0x...`).

## Lo que falta / siguientes pasos

1. **Backend con deko3d** en vez de OpenGL/Mesa. Es el camino que ya probaron otros ports pesados: el costo de cada draw en Mesa
   (6–10 µs) es el límite en escenas con muchos objetos. Los shaders GLSL de `shadergen.cpp` se compilan con `uam`.
2. Juntar draws con `glMultiDrawElementsIndirect` mientras siga OpenGL.
3. Integrarlo al Builder (`builder/pipeline.py`) como un segundo destino.

## Licencia

EUPL-1.2, la misma que 3Dii U y 3dsrecomp. Ver `LICENSE` y `THIRD_PARTY_LICENSES.md`.
