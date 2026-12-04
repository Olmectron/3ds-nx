# 3ds-nx

3ds-nx convierte **tus propios** juegos de 3DS en homebrew nativo para Nintendo Switch (NRO) por recompilación
estática: el código ARM del juego se traduce a C y se compila para la Switch; la GPU, el audio y los servicios del 3DS
se reimplementan. No es un emulador: cada juego se vuelve su propio programa.

![La ventana de 3ds-nx](docs/images/gui-inicio.png)

> **Estado: pruebas privadas.** Funciona en Switch (original) con OpenGL y deko3d; la versión para Switch 2 compila pero
> aún no se ha probado en una consola.

## Lo que hace

- **Una ventana para todo** (Windows, diseño Material 3): revisa los requisitos, lee tu dump con su actualización, DLC y
  mods, compila el port y lo manda a la consola. [Guía de la herramienta](docs/guia-herramienta.md).
- **Dos renderizadores** (Switch): **deko3d** (`<juego>-dk.nro`), el rápido, que habla directo con la GPU; y **OpenGL**
  (`<juego>.nro`), el más estable y probado. Se compilan juntos; abres el que quieras. Una pantalla antes del juego
  dice cuál es y ajusta resolución y layout; se puede ocultar y volver a mostrar manteniendo B.
- **Shaders listos desde el primer arranque:** la PC genera y compila todos los que puede encontrar en el juego, así una
  consola recién configurada no tiene tirones por compilar.
- **Compartir shaders entre tus consolas** en un solo archivo `.3dsnx-shaders`.
- **Envío a la consola** por la tarjeta SD en la PC, FTP o Toronja Transfer.
- **amiibo** con el lector NFC del Joy-Con derecho o del Pro Controller, solo cuando el juego lo pide.
- **Puntero para la pantalla táctil** en dock: L3 lo activa, el stick izquierdo lo mueve y ZR toca.
- **Pantalla compartida** con otra consola (toronja-link), para la pantalla de abajo.
- **Texture packs y mods de RomFS** desde una carpeta de la SD, como en los emuladores de 3DS, sin recompilar.
- **Switch 2:** un NRO con GPU (OpenGL sobre Vulkan) o CPU.

## Lo que necesitas

3ds-nx **no trae juegos, llaves ni archivos de Nintendo**. Todo sale de tus consolas y tus juegos:

| Archivo | Para qué |
|---|---|
| Tus dumps (`.3ds`, `.cci`, `.cia`), con actualización y DLC si los tienes | El juego |
| `boot9.bin` y `seeddb.bin` de tu 3DS | Solo para dumps cifrados |
| Archivos de sistema de tu 3DS (fuente compartida, Mii) | Algunos juegos los cargan de la consola |
| `prod.keys` de tu Switch | Solo para el forwarder NSP (ícono en el HOME menu) |

Y en la PC: Windows, Python 3.10 o más nuevo y devkitPro (devkitA64, libnx, switch-mesa). La ventana revisa todo esto
y dice qué falta.

## Empezar

1. Haz doble clic en **`3ds-nx.bat`**. La primera vez instala la ventana (Flet).
2. En **Inicio**, completa lo que falte.
3. En **Juego**, elige tu dump y compila.
4. En **Consola**, envíalo a la tarjeta SD, por FTP o por Toronja Transfer.
5. En la Switch, abre el juego desde el Homebrew Menu (mejor como aplicación: mantén R al abrir un juego).

## Guías

- [La herramienta, paso a paso](docs/guia-herramienta.md)
- [En la consola: pantalla de inicio, controles, amiibo, shaders, texture packs](docs/guia-consola.md)
- [Referencia completa del port de Switch](port/switch/README.md): `switch.txt`, línea de comandos, forwarder, deko3d,
  Switch 2, qué hacer si el juego se congela
- [El port de Wii U](docs/wiiu.md), de donde viene este proyecto, y [ARCHITECTURE.md](ARCHITECTURE.md)

## Basado en

- **[3dsrecomp](https://github.com/nathsou/3dsrecomp)** de Nathan Soufflet (EUPL-1.2): el recompilador y el runtime.
- **[3Dii U](https://github.com/J-Glitch2502/3dii-u)**: el port de Wii U del que parte este.
- **[devkitPro](https://devkitpro.org/)**, libnx, switch-mesa, **[deko3d](https://github.com/devkitPro/deko3d)** y
  **[UAM](https://github.com/devkitPro/uam)**.

Los avisos completos están en [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

## Licencia y aviso legal

[EUPL-1.2](LICENSE). 3ds-nx es un proyecto independiente, **sin relación con Nintendo**. Es solo para juegos y archivos
de sistema que tú mismo sacaste de consolas y juegos tuyos. Los ports llevan código de tus dumps: son para tus consolas,
no los compartas.
