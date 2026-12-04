# La herramienta, paso a paso

Ábrela con **`3ds-nx.bat`** (doble clic). La primera vez instala Flet, la librería de la ventana; si no se puede, abre
la ventana clásica, que hace lo mismo con menos detalle. A la izquierda están las secciones; abajo, siempre visible, el
avance de lo que esté corriendo, con **Cancelar** y **Ver registro**.

## 1. Inicio: los requisitos

![Inicio](images/gui-inicio.png)

La lista dice qué está listo y qué falta: Python, devkitPro (devkitA64), libnx y switch-tools, switch-mesa (OpenGL),
deko3d, y lo opcional (hacBrewPack y `prod.keys` para el NSP, las llaves de tu 3DS para dumps cifrados). Lo opcional
solo hace falta para lo que dice su fila. **Volver a revisar** repite la revisión después de instalar algo.

## 2. Juego: compilar

![Compilar un juego](images/gui-juego.png)

1. **Elegir dump…** (`.3ds`, `.cci`, `.cia`) o **Elegir carpeta extraída…** si ya está en `games/<nombre>`. El nombre,
   editor, ícono y title ID salen del propio dump.
2. **Nombre corto:** el del NRO y sus carpetas (minúsculas, números o `_`).
3. **Actualización, DLC y mod:** si están en la misma carpeta que el dump se encuentran solos; si no, **Elegir…**.
   Cada uno se puede apagar.
4. **Consola:** Switch (original) o Switch 2. **Renderizador** (Switch): *Ambos* (recomendado: los dos NRO de una
   vez, `<nombre>.nro` con OpenGL y `<nombre>-dk.nro` con deko3d; el código del juego se compila una sola vez), *deko3d* u *OpenGL*. En Switch 2 siempre es un NRO con GPU o CPU a elegir.
5. **Compilar.** Abajo se ven los pasos (extraer, entradas, compilar, shaders) y el porcentaje.

Al terminar queda una carpeta **lista para la tarjeta** (`<carpeta de trabajo>/<nombre>/sd`) con `switch/` y `3ds-nx/`:
se puede copiar tal cual a la raíz de la SD, o enviar desde la sección Consola.

Compilar de nuevo el mismo juego, u otro juego, es mucho más rápido: el runtime, el código del juego entre los dos
renderizadores, las herramientas y los shaders ya compilados se reutilizan.

![Tema oscuro](images/gui-juego-oscuro.png)

## 3. Consola: enviar el port

![Enviar a la consola](images/gui-consola.png)

Tres formas de llegar a la SD de la consola:

| | Cuándo |
|---|---|
| **Tarjeta SD** | La tarjeta en un lector de la PC. Lo más rápido. |
| **FTP** | ftpd o el FTP del Homebrew Menu corriendo en la consola: escribe su IP y puerto. |
| **Toronja Transfer** | La app Toronja Transfer abierta en la consola (puerto 28302). Más rápido que FTP y revisa cada archivo. |

**Probar conexión** confirma que se llega. **Enviar port** copia la carpeta lista, con el forwarder NSP si lo hay.
En la consola el juego aparece en el Homebrew Menu; ábrelo como aplicación (mantén R al abrir un juego) para tener toda
la memoria.

## 4. Shaders: compartirlos entre tus consolas

![Shaders](images/gui-shaders.png)

La PC ya prepara los shaders que encuentra en el juego, pero cada consola compila además los que va encontrando al
jugar. Para no repetir eso en otra consola tuya:

1. Conéctate a la consola donde ya jugaste y elige el juego (o **Buscar en la consola**).
2. **Exportar:** se guarda un solo archivo `.3dsnx-shaders`.
3. Conéctate a la otra consola e **Importar** ese archivo: se suma a lo que ya tenía.

Solo entre tus propias consolas: los vertex shaders son traducciones del código del juego.

## 5. Ajustes

![Ajustes](images/gui-ajustes.png)

Rutas (devkitPro, juegos, carpeta de trabajo, llaves de tu 3DS, `prod.keys`, hacBrewPack, nx-hbloader), tema (sistema,
claro, oscuro) y lo que se elige por defecto (consola, renderizador). Las llaves se quedan donde están: solo las leen
hacBrewPack y el descifrador; nunca se copian ni se suben.

## Registro y ayuda

![Registro](images/gui-registro.png)

**Ver registro** muestra todo lo que hizo el último paso; los botones de al lado lo copian o lo limpian. La sección
**Ayuda** resume esto mismo.

![Ayuda](images/gui-ayuda.png)

## Sin ventana

Todo lo de la ventana se puede hacer con `tools/switch/build_switch.py`; ver la
[referencia del port de Switch](../port/switch/README.md).
