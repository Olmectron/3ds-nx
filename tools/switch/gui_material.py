#!/usr/bin/env python3
"""3ds-nx: the build window in Material Design 3 (Flet). The same work as the classic window (gui.py, Tkinter), which stays as the
fallback: the requirement checks with their fixes, building a port of your own 3DS game (its update, DLC and a mod too), sending it to
the console (the SD card in this PC, FTP, or Toronja Transfer), and sharing a game's compiled shaders between your consoles.

    python tools/switch/gui_material.py                      the window (3ds-nx.bat starts it)
    python tools/switch/gui_material.py --dry-run [opts]     print the build's command lines from the saved settings, build nothing
    python tools/switch/gui_material.py --screenshot <section> <out.png>
                                                             open at a section with example state, save the window as a PNG, exit
                                                             (sections: inicio juego consola shaders ajustes ayuda)

Settings are kept in ~/.3ds-nx/gui.json (shared with the classic window; this one's keys start with m_). Needs flet==0.28.3."""
import argparse
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gui_core as core  # noqa: E402

SEED = '#00796B'  # a deep teal: the seed every Material colour of the window is made from
SECTIONS = ('inicio', 'juego', 'consola', 'shaders', 'ajustes', 'ayuda')

# ---------------------------------------------------------------- every word the window shows (an 'en' table can go beside 'es')
STRINGS = {'es': {
    'app_title': '3ds-nx',
    'app_tagline': 'Tus juegos de 3DS, como homebrew para Switch y Switch 2',
    'nav_inicio': 'Inicio', 'nav_juego': 'Juego', 'nav_consola': 'Consola', 'nav_shaders': 'Shaders', 'nav_ajustes': 'Ajustes',
    'nav_ayuda': 'Ayuda',
    'theme_toggle': 'Cambiar tema (sistema, claro, oscuro)',
    # status panel
    'idle': 'Listo para empezar.',
    'idle_detail': 'Revisa los requisitos, elige tu juego y compílalo.',
    'cancel': 'Cancelar', 'cancelling': 'Cancelando…',
    'log_show': 'Ver registro', 'log_hide': 'Ocultar registro', 'log_clear': 'Limpiar el registro', 'log_copy': 'Copiar el registro',
    'log_copied': 'Registro copiado.',
    'done': 'Listo.', 'done_took': 'Tardó {took}.', 'failed': 'No se pudo terminar: {what}.', 'failed_detail': 'Mira el registro para ver qué pasó.',
    'cancelled': 'Cancelado.', 'cancelled_detail': 'Se detuvo «{what}».',
    'busy': 'Espera a que termine lo que está corriendo (o cancélalo).',
    'step_error': '*** {what}: terminó con error ({code})',
    # home / requirements
    'home_welcome': 'Bienvenido a 3ds-nx',
    'home_intro': ('Convierte tus propios dumps de 3DS en homebrew nativo para Switch (NRO) por recompilación estática. '
                   'Tres pasos: revisa lo que hace falta aquí, compila tu juego y envíalo a la consola.'),
    'home_go_game': 'Compilar un juego', 'home_go_console': 'Enviar a la consola',
    'req_title': 'Requisitos', 'req_sub': 'Lo opcional solo hace falta para lo que dice su fila.',
    'req_recheck': 'Volver a revisar', 'req_devkitpro': 'devkitPro en',
    'req_all_ok': 'Todo lo necesario para compilar está instalado.',
    'req_missing': 'Falta algo necesario: usa el botón de su fila y luego «Volver a revisar».',
    'req_for': 'para {use}', 'req_optional': 'Opcional',
    'req_dump_note': 'El dump puede estar cifrado si tienes boot9.bin y seeddb.bin de tu 3DS (Ajustes); si no, descífralo antes con GodMode9.',
    'req_decrypt_page': 'Descifrador de dumps',
    'req_ok_count': '{ok} de {n} listos',
    'ounce_confirm_title': 'Instalar ounce-devkit',
    'ounce_confirm': ('Se va a descargar y ejecutar el instalador de ounce-devkit (github.com/ouncebrew/ounce-devkit): agrega su '
                      'repositorio de paquetes y su llave de firma al pacman de devkitPro, e instala libounce, ouncevk y libkaihen.\n\n¿Continuar?'),
    'continue': 'Continuar', 'close': 'Cerrar', 'ok': 'Aceptar',
    'need_dkp_first': 'Primero instala devkitPro: su instalador trae la consola para los paquetes.',
    'sysarc_pick': 'La carpeta 0004009b que GodMode9 copió de tu 3DS (o la carpeta de usuario de Azahar)',
    # game
    'game_title': 'Compilar un juego', 'game_sub': 'Tu propio dump, o un juego ya extraído en games/<nombre>.',
    'game_card': 'Tu juego', 'game_card_sub': 'Su nombre e ícono salen del propio dump.',
    'game_pick_dump': 'Elegir dump…', 'game_pick_folder': 'Elegir carpeta extraída…',
    'game_none': 'Ningún juego elegido', 'game_none_hint': 'Un .3ds, .cci, .cia, .cxi o .app tuyo, o una carpeta games/<nombre>.',
    'game_reading': 'Leyendo el juego…',
    'game_short': 'Nombre corto', 'game_short_hint': 'minúsculas, números o _',
    'game_kind_dump': 'Dump', 'game_kind_folder': 'Carpeta extraída', 'game_encrypted': 'Cifrado', 'game_extracted': 'Ya extraído',
    'extras_title': 'Actualización, DLC y mod',
    'extras_folder_note': 'Para añadir actualización, DLC o un mod, elige el dump del juego (se extrae de nuevo con ellos).',
    'extra_update': 'Actualización', 'extra_dlc': 'DLC', 'extra_mod': 'Mod de RomFS (Luma)',
    'extra_found': 'Encontrada en la misma carpeta', 'extra_found_dlc': 'Encontrado en la misma carpeta',
    'extra_none_update': 'No hay una en la carpeta del juego', 'extra_none_dlc': 'No hay en la carpeta del juego',
    'extra_pick': 'Elegir…', 'extra_remove': 'Quitar',
    'mod_none': 'Sin mod: un .zip o una carpeta con luma/titles/<title id>/ (romfs, code.ips/.bps).',
    'mod_zip': '.zip…', 'mod_folder': 'Carpeta…',
    'target_title': 'Consola', 'target_switch': 'Switch (original)', 'target_switch2': 'Switch 2',
    'target_switch_desc': 'Switch, Switch Lite y OLED: OpenGL o deko3d.',
    'target_switch2_desc': 'Necesita ounce-devkit (Inicio). El NRO queda como <nombre>-switch2.nro; en Switch 2 se usa OpenGL.',
    'renderer_title': 'Renderizador',
    'renderer_both': 'Ambos (recomendado): elige al iniciar',
    'renderer_both_desc': 'Compila los dos. Antes del juego, una pantalla deja cambiar entre ellos.',
    'renderer_dk': 'Más rápido (deko3d)',
    'renderer_dk_desc': 'La mayor tasa de cuadros. Más nuevo: unos pocos juegos aún pueden mostrar pequeños fallos.',
    'renderer_gl': 'Más estable (OpenGL)',
    'renderer_gl_desc': 'Más lento, pero el más probado.',
    'renderer_s2_note': 'En Switch 2 el juego usa OpenGL: deko3d es solo para la Switch original.',
    'shaders_title': 'Shaders',
    'shaders_switch': 'Compilar shaders en esta PC (recomendado)',
    'shaders_desc': ('La primera vez para un juego tarda varios minutos; luego solo se compila lo que cambió. Aun así, la primera partida '
                     'puede compilar unos pocos en la consola (tirones cortos, una sola vez).'),
    'shaders_gl_note': 'Solo con deko3d: OpenGL compila sus shaders en la consola.',
    'adv_title': 'Avanzado', 'adv_sub': 'Hilos, código generado, optimización, título, ícono, versión y carpeta de trabajo',
    'adv_jobs': 'Hilos de compilación: {n}', 'adv_gen': 'Código C generado', 'adv_gen_auto': 'Automático (gen_mixed)',
    'adv_opt': 'Optimización', 'adv_title_f': 'Título en el Homebrew Menu', 'adv_title_hint': 'el del juego si lo dejas vacío',
    'adv_icon': 'Ícono (JPEG 256×256)', 'adv_icon_hint': 'el del juego si lo dejas vacío', 'adv_version': 'Versión',
    'adv_work': 'Carpeta de trabajo', 'adv_work_hint': 'build_switch/ (o THREEDS_NX_WORK) si la dejas vacía: una ruta corta',
    'adv_no_gen': 'No recompilar a C', 'adv_no_gen_desc': 'usa el C que ya hay aunque cambien las entradas (--no-gen)',
    'adv_entries': 'Buscar entradas otra vez', 'adv_entries_desc': 'find_entries.py y cro_entries.py antes de compilar',
    'adv_reextract': 'Extraer el dump otra vez', 'adv_reextract_desc': 'aunque games/<nombre> ya tenga code.bin',
    'build': 'Compilar', 'build_cmd': 'Ver comando', 'build_cmd_title': 'Lo que se va a ejecutar',
    'build_need_game': 'Elige tu juego primero.', 'build_bad_name': 'Pon un nombre corto: minúsculas, números o _ (por ejemplo mijuego).',
    'build_need_dkp': 'Falta devkitPro: revísalo en Inicio.',
    'build_what': 'Compilar {name}',
    'step_extract': 'Extraer', 'step_entries': 'Entradas', 'step_cro': 'Entradas CRO', 'step_build': 'Compilar', 'step_gl': 'OpenGL',
    'step_dk': 'deko3d', 'step_nsp': 'Forwarder NSP', 'step_send': 'Enviar', 'step_export': 'Exportar', 'step_import': 'Importar',
    'phase_gen': 'Recompilando el juego a C', 'phase_runtime': 'Compilando el runtime', 'phase_game': 'Compilando el código del juego',
    'phase_link': 'Creando el NRO', 'phase_shaders': 'Compilando los shaders', 'phase_ready': 'Preparando la carpeta para la SD',
    'phase_extract': 'Extrayendo el dump', 'phase_entries': 'Buscando entradas',
    'ready_title': 'Listo para la tarjeta', 'ready_desc': 'Pega las carpetas switch y 3ds-nx de aquí en la raíz de la SD, o envíalas desde aquí.',
    'ready_open': 'Abrir carpeta', 'ready_copy': 'Copiar a la SD…', 'ready_send': 'Enviar a la consola…', 'ready_nsp': 'Forwarder NSP',
    'ready_shaders': '{n} shaders del juego compilados',
    'nsp_missing': 'Para el NSP falta: {what}. Consíguelo en Inicio.',
    'copy_sd_title': 'Copiar a la tarjeta SD', 'copy_sd_drive': 'Tarjeta', 'copy_sd_none': 'No veo tarjetas SD: elige una carpeta.',
    'copy_sd_go': 'Copiar', 'pick_folder': 'Elegir carpeta…',
    # console
    'console_title': 'Enviar a la consola', 'console_sub': 'La tarjeta SD en esta PC, FTP o Toronja Transfer.',
    'conn_title': 'Conexión', 'conn_sd': 'Tarjeta SD', 'conn_ftp': 'FTP', 'conn_ttx': 'Toronja Transfer',
    'conn_sd_desc': 'La tarjeta de la consola en un lector de esta PC: lo más rápido.',
    'conn_ftp_desc': 'ftpd o sys-ftpd abierto en la consola (puerto 5000 por defecto).',
    'conn_ttx_desc': ('La app Toronja Transfer en la consola (o un juego con «transfer = 1» en switch.txt): lo más rápido por la red, '
                      'un solo flujo TCP con CRC.'),
    'conn_drive': 'Tarjeta SD', 'conn_refresh': 'Buscar tarjetas', 'conn_host': 'IP de la consola', 'conn_port': 'Puerto',
    'conn_test': 'Probar conexión', 'conn_testing': 'Probando la conexión', 'conn_ok': 'Conectado: {what}', 'conn_fail': 'Sin conexión: {why}',
    'conn_no_drives': 'No hay tarjetas SD conectadas',
    'conn_ftpd_page': 'ftpd (página)',
    'send_title': 'Enviar un port', 'send_folder': 'Carpeta lista para la tarjeta', 'send_folder_hint': '<trabajo>/<nombre>/sd, la que deja «Compilar»',
    'send_nsp': 'Incluir el forwarder NSP si existe', 'send_go': 'Enviar port', 'send_what': 'Enviar {name}',
    'send_need_folder': 'Elige la carpeta lista (la que deja «Compilar»).',
    'send_progress': '{file} · {done} de {total}', 'send_done': '{n} archivos, {size}: enviado a {where}.',
    'send_finish': 'En la consola: Homebrew Menu (abre un juego con R para entrar como aplicación) o el NSP instalado.',
    'gamelog_title': 'El juego en la consola', 'gamelog_tid': 'Title ID', 'gamelog_read': 'Leer el log del juego',
    'gamelog_desc': 'sdmc:/3ds-nx/saves/<title id>/log.txt, las últimas 200 líneas, al registro.',
    'gamelog_need_tid': 'Escribe el title ID (16 cifras hexadecimales).',
    # shaders
    'sh_title': 'Shaders', 'sh_sub': 'Compártelos entre tus consolas: lo que una compiló, la otra ya no lo tiene que compilar.',
    'sh_note': ('Solo entre tus propias consolas: los vertex shaders son traducciones del código del propio juego. '
                'Cada persona prepara los suyos con su copia del juego.'),
    'sh_export_title': 'Exportar de una consola', 'sh_export_desc': 'Los shaders de un juego (de su carpeta /3ds-nx/cache/<title id>) a un archivo .3dsnx-shaders.',
    'sh_game': 'Juego', 'sh_tid': 'Title ID', 'sh_scan': 'Buscar en la consola', 'sh_scan_found': '{n} juegos con shaders en la consola.',
    'sh_scan_none': 'La consola no tiene shaders de ningún juego todavía.',
    'sh_export': 'Exportar…', 'sh_import_title': 'Importar a una consola',
    'sh_import_desc': 'Un archivo .3dsnx-shaders, añadido a lo que el juego ya tenga (cierra el juego antes).',
    'sh_file': 'Archivo .3dsnx-shaders', 'sh_import': 'Importar', 'sh_need_file': 'Elige el archivo .3dsnx-shaders.',
    'sh_sync_title': 'Compilar los shaders nuevos (deko3d)',
    'sh_sync_desc': ('Los que el juego pidió en la consola y aún no tenía: se traen, se compilan aquí y se devuelven. '
                     'La próxima vez que abras el juego ya los usa. Por tarjeta SD o FTP.'),
    'sh_sync': 'Compilar los nuevos', 'sh_sync_ttx': 'Con Toronja Transfer no: elige Tarjeta SD o FTP.',
    'sh_unknown': 'Juego desconocido',
    # settings
    'set_title': 'Ajustes', 'set_sub': 'Rutas, apariencia y lo que se elige por defecto.',
    'set_paths': 'Rutas', 'set_dkp': 'devkitPro', 'set_games': 'Carpeta de juegos', 'set_keys': 'prod.keys de tu consola (para el NSP)',
    'set_3ds_keys': 'Llaves de tu 3DS (boot9.bin, seeddb.bin) para dumps cifrados', 'set_hbp': 'hacBrewPack', 'set_hbl': 'nx-hbloader',
    'set_work': 'Carpeta de trabajo', 'set_keys_note': 'Las llaves se quedan donde están: solo las leen hacBrewPack y el descifrador.',
    'set_look': 'Apariencia', 'set_theme': 'Tema', 'theme_system': 'Sistema', 'theme_light': 'Claro', 'theme_dark': 'Oscuro',
    'set_defaults': 'Por defecto', 'set_classic': 'Abrir la ventana clásica', 'set_classic_desc': 'La ventana de antes (Tkinter), con los mismos ajustes.',
    'set_saved': 'Los cambios se guardan solos en ~/.3ds-nx/gui.json.',
    # help
    'help_title': 'Ayuda', 'help_sub': 'Guía corta y acerca de.',
    'help_steps_title': 'Cómo se usa',
    'help_steps': [
        ('Requisitos', 'En Inicio, instala lo que tenga una ✕ (devkitPro y sus paquetes de Switch). Lo opcional solo hace falta para lo que dice.'),
        ('Tu juego', 'En Juego, elige tu dump (.3ds, .cci, .cia, .cxi, .app). Si su actualización o DLC están en la misma carpeta, se encuentran solos.'),
        ('Compilar', 'Elige consola y renderizador y pulsa «Compilar». La primera vez tarda: el juego se traduce a C y se compila entero.'),
        ('A la consola', 'Copia la carpeta lista a la SD, o envíala por FTP o Toronja Transfer desde Consola. Ábrelo en el Homebrew Menu.'),
    ],
    'help_faq_title': 'Preguntas',
    'help_faq': [
        ('¿Qué renderizador elijo?', 'Ambos: antes del juego eliges deko3d (más cuadros por segundo) u OpenGL (el más probado) y cambias si algo se ve mal.'),
        ('¿Por qué tironea la primera vez?', 'Un shader que los archivos del juego no muestran se compila en la consola la primera vez que aparece; queda guardado.'),
        ('¿El juego se detiene al empezar?', 'Puede que le falten los archivos de sistema del 3DS (fuente, Mii): impórtalos en Inicio.'),
        ('¿Se suben mis llaves o juegos a algún lado?', 'No. Todo se queda en esta PC y en tu consola.'),
    ],
    'help_about_title': 'Acerca de',
    'help_about': ('3ds-nx convierte tus propios juegos de 3DS en homebrew nativo para Switch por recompilación estática. No incluye juegos '
                   'ni llaves: todo lo que compila sale de tus dumps.'),
    'help_classic': 'Ventana clásica',
    # dialogs
    'pick_dump_title': 'Elige tu dump de 3DS', 'pick_folder_title': 'Elige la carpeta del juego extraído (games/<nombre>)',
    'save_shaders_title': 'Guardar los shaders', 'pick_shaders_title': 'Elige el archivo de shaders',
}}
LANG = 'es'


def t(key, **kw):
    s = STRINGS[LANG].get(key, STRINGS['es'].get(key, key))
    return s.format(**kw) if kw and isinstance(s, str) else s


def open_classic_window():
    """the classic window (gui.py, Tkinter): what 3ds-nx.bat falls back on when this one can't start"""
    import subprocess
    exe = sys.executable
    if os.name == 'nt' and exe.lower().endswith('python.exe') and os.path.isfile(exe[:-10] + 'pythonw.exe'):
        exe = exe[:-10] + 'pythonw.exe'
    subprocess.Popen([exe, os.path.join(HERE, 'gui.py')], cwd=core.ROOT)


try:
    import flet as ft  # noqa: E402
except ImportError:  # no Flet (python -m pip install --user flet==0.28.3): the classic window instead
    if __name__ == '__main__' and not {'--dry-run', '--screenshot'} & set(sys.argv):
        open_classic_window()
        sys.exit(0)
    raise

MONO = 'Consolas' if core.WIN else 'monospace'
# Material 3's surface container tones (Flutter's ColorScheme names; flet 0.28's Colors enum lacks some of them)
SURF_LOW, SURF = 'surfacecontainerlow', 'surfacecontainer'


# ---------------------------------------------------------------- small building blocks
def heading(title, subtitle=None):
    col = [ft.Text(title, size=28, weight=ft.FontWeight.W_600)]
    if subtitle:
        col.append(ft.Text(subtitle, size=14, color=ft.Colors.ON_SURFACE_VARIANT))
    return ft.Container(ft.Column(col, spacing=4), padding=ft.padding.only(bottom=8))


def card(title=None, controls=(), icon=None, subtitle=None, trailing=None, padding=20):
    head = []
    if title:
        row = []
        if icon:
            row.append(ft.Container(ft.Icon(icon, size=20, color=ft.Colors.ON_SECONDARY_CONTAINER), width=36, height=36, border_radius=18,
                                    bgcolor=ft.Colors.SECONDARY_CONTAINER, alignment=ft.alignment.center))
        texts = [ft.Text(title, size=17, weight=ft.FontWeight.W_600)]
        if subtitle:
            texts.append(ft.Text(subtitle, size=13, color=ft.Colors.ON_SURFACE_VARIANT))
        row.append(ft.Column(texts, spacing=1, expand=True))
        if trailing:
            row.append(trailing)
        head.append(ft.Row(row, spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER))
    return ft.Container(ft.Column(head + list(controls), spacing=14), padding=padding, border_radius=16,
                        bgcolor=SURF_LOW,
                        border=ft.border.all(1, ft.Colors.with_opacity(0.6, ft.Colors.OUTLINE_VARIANT)))


def note(text, icon=ft.Icons.INFO_OUTLINE, color=None, expand=None):
    return ft.Row([ft.Icon(icon, size=16, color=color or ft.Colors.ON_SURFACE_VARIANT),
                   ft.Text(text, size=12.5, color=color or ft.Colors.ON_SURFACE_VARIANT, expand=True)],
                  spacing=8, vertical_alignment=ft.CrossAxisAlignment.START, expand=expand)


def soft(text, size=12.5, **kw):
    return ft.Text(text, size=size, color=ft.Colors.ON_SURFACE_VARIANT, **kw)


def chip(text, icon=None, color=None, bg=None):
    row = [ft.Icon(icon, size=14, color=color or ft.Colors.ON_SECONDARY_CONTAINER)] if icon else []
    row.append(ft.Text(text, size=12, weight=ft.FontWeight.W_500, color=color or ft.Colors.ON_SECONDARY_CONTAINER))
    return ft.Container(ft.Row(row, spacing=4, tight=True), padding=ft.padding.symmetric(3, 10), border_radius=8,
                        bgcolor=bg or ft.Colors.SECONDARY_CONTAINER)


def badge(text, bg, fg, size=72):
    return ft.Container(ft.Text(text, size=size * 0.3, weight=ft.FontWeight.W_800, color=fg), width=size, height=size, border_radius=size * 0.28,
                        bgcolor=bg, alignment=ft.alignment.center)


def short_path(p, n=64):
    p = p or ''
    return p if len(p) <= n else '…' + p[-(n - 1):]


# ---------------------------------------------------------------- the window
class App:
    def __init__(self, page: ft.Page, shot=None):
        self.page = page
        self.shot = shot  # (section, out.png) in --screenshot mode: example state, nothing real is touched
        self.s = core.load_settings()
        if shot:
            self.s.update(example_settings())
        self.lock = threading.RLock()
        self.dirty = False
        self.pending = []
        self.busy = False
        self.proc = None
        self.cancel_flag = False
        self.began = time.time()
        self.task_name = ''
        self.game = None
        self.extras = {}
        self.ready = self.s.get('m_ready') or ''
        self.picker_cb = None

        page.title = t('app_title')
        page.padding = 0
        page.spacing = 0
        page.theme = ft.Theme(color_scheme_seed=SEED, use_material3=True)
        page.dark_theme = ft.Theme(color_scheme_seed=SEED, use_material3=True)
        page.theme_mode = {'light': ft.ThemeMode.LIGHT, 'dark': ft.ThemeMode.DARK}.get(self.s.get('m_theme'), ft.ThemeMode.SYSTEM)
        page.window.width, page.window.height = 1240, 860
        page.window.min_width, page.window.min_height = 860, 600
        page.on_resized = self.on_resize

        self.picker = ft.FilePicker(on_result=self.on_picked)
        page.overlay.append(self.picker)

        self.build_status_panel()
        self.sections = {}
        self.section_builders = {'inicio': self.build_home, 'juego': self.build_game, 'consola': self.build_console,
                                 'shaders': self.build_shaders, 'ajustes': self.build_settings, 'ayuda': self.build_help}
        icons = {'inicio': (ft.Icons.HOME_OUTLINED, ft.Icons.HOME), 'juego': (ft.Icons.VIDEOGAME_ASSET_OUTLINED, ft.Icons.VIDEOGAME_ASSET),
                 'consola': (ft.Icons.SEND_TO_MOBILE_OUTLINED, ft.Icons.SEND_TO_MOBILE),
                 'shaders': (ft.Icons.AUTO_AWESOME_OUTLINED, ft.Icons.AUTO_AWESOME),
                 'ajustes': (ft.Icons.SETTINGS_OUTLINED, ft.Icons.SETTINGS), 'ayuda': (ft.Icons.HELP_OUTLINE, ft.Icons.HELP)}
        self.theme_btn = ft.IconButton(self.theme_icon(), tooltip=t('theme_toggle'), on_click=self.cycle_theme)
        self.rail = ft.NavigationRail(
            selected_index=0, label_type=ft.NavigationRailLabelType.ALL, min_width=92, min_extended_width=210, group_alignment=-0.9,
            leading=ft.Container(ft.Column([
                ft.Container(ft.Text('3DS', size=13, weight=ft.FontWeight.W_800, color=ft.Colors.ON_PRIMARY), width=48, height=48,
                             border_radius=14, bgcolor=ft.Colors.PRIMARY, alignment=ft.alignment.center),
                ft.Text('3ds-nx', size=12, weight=ft.FontWeight.W_600)], spacing=4, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                padding=ft.padding.only(top=16, bottom=12)),
            trailing=ft.Container(self.theme_btn, padding=ft.padding.only(top=16)),
            destinations=[ft.NavigationRailDestination(icon=icons[k][0], selected_icon=icons[k][1], label=t('nav_' + k)) for k in SECTIONS],
            on_change=lambda e: self.show(SECTIONS[e.control.selected_index]),
            bgcolor=SURF)
        self.view = ft.Container(padding=ft.padding.only(left=32, right=32, top=28, bottom=28))
        self.scroller = ft.Column([ft.Row([self.view], alignment=ft.MainAxisAlignment.CENTER, vertical_alignment=ft.CrossAxisAlignment.START)],
                                  scroll=ft.ScrollMode.AUTO, expand=True)
        page.add(ft.Row([self.rail, ft.VerticalDivider(width=1, thickness=1),
                         ft.Column([self.scroller, self.status], spacing=0, expand=True)], spacing=0, expand=True))
        self.current = None
        if self.s.get('m_source') and not shot:
            self.set_source(self.s['m_source'], quiet=True)
        if shot:
            apply_example_state(self, shot[0])
        self.show({'registro': 'juego'}.get(shot[0], shot[0].split('-')[0]) if shot else 'inicio')
        self.on_resize(None)
        threading.Thread(target=self.flusher, daemon=True).start()

    # -- plumbing: settings, updates from threads, file pickers, messages
    def set(self, key, value):
        self.s[key] = value
        if not self.shot:
            try:
                core.save_settings(self.s)
            except OSError:
                pass

    def flusher(self):
        while True:
            time.sleep(0.12)
            with self.lock:
                if self.pending:
                    lines, self.pending = self.pending, []
                    self.log_view.controls.extend(self.log_line(l) for l in lines)
                    if len(self.log_view.controls) > 1500:
                        del self.log_view.controls[:len(self.log_view.controls) - 1200]
                    self.dirty = True
                if self.dirty:
                    self.dirty = False
                    try:
                        self.page.update()
                    except Exception:
                        pass

    def update(self):
        with self.lock:
            self.dirty = False
            self.page.update()

    def later(self):
        self.dirty = True

    def toast(self, text, error=False):
        self.page.open(ft.SnackBar(ft.Text(text), bgcolor=ft.Colors.ERROR_CONTAINER if error else None,
                                   behavior=ft.SnackBarBehavior.FLOATING, width=560, show_close_icon=True))

    def pick_file(self, cb, title=None, exts=None, save_name=None):
        self.picker_cb = ('file', cb)
        if save_name is not None:
            self.picker_cb = ('save', cb)
            self.picker.save_file(dialog_title=title, file_name=save_name, allowed_extensions=exts)
        else:
            self.picker.pick_files(dialog_title=title, allowed_extensions=exts, file_type=ft.FilePickerFileType.CUSTOM if exts else
                                   ft.FilePickerFileType.ANY)

    def pick_dir(self, cb, title=None):
        self.picker_cb = ('dir', cb)
        self.picker.get_directory_path(dialog_title=title)

    def on_picked(self, e: ft.FilePickerResultEvent):
        kind, cb = self.picker_cb or (None, None)
        self.picker_cb = None
        if not cb:
            return
        if kind == 'file' and e.files:
            cb(e.files[0].path)
        elif kind in ('dir', 'save') and e.path:
            cb(e.path)

    def path_field(self, label, key, pick='file', exts=None, hint=None, on_set=None, expand=True):
        tf = ft.TextField(label=label, value=str(self.s.get(key) or ''), hint_text=hint, dense=True, expand=expand, border_radius=10,
                          text_size=13)

        def changed(e):
            self.set(key, tf.value.strip())
            if on_set:
                on_set(tf.value.strip())
        tf.on_blur = changed
        tf.on_submit = changed

        def got(p):
            tf.value = p
            changed(None)
            self.update()
        btn = ft.IconButton(ft.Icons.FOLDER_OPEN_OUTLINED, tooltip=t('pick_folder') if pick == 'dir' else t('extra_pick'),
                            on_click=lambda e: self.pick_dir(got, label) if pick == 'dir' else self.pick_file(got, label, exts))
        return ft.Row([tf, btn], spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER, expand=expand), tf

    # -- layout
    def on_resize(self, _e):
        w = self.page.window.width or 1240
        self.rail.extended = w >= 1320
        # (an extended rail shows its labels beside the icons: Flutter wants no label type then)
        self.rail.label_type = ft.NavigationRailLabelType.NONE if self.rail.extended else ft.NavigationRailLabelType.ALL
        self.view.width = max(560, min(1040, w - (210 if self.rail.extended else 92) - 40))
        try:
            self.page.update()
        except Exception:
            pass

    def show(self, key):
        if key not in self.sections:
            self.sections[key] = self.section_builders[key]()
        elif key == 'inicio':
            self.refresh_requirements()
        elif key in ('consola', 'shaders'):
            for c in self.conn_pickers:
                c.refresh()
        self.current = key
        self.rail.selected_index = SECTIONS.index(key)
        self.view.content = self.sections[key]
        try:
            self.page.update()
        except Exception:
            pass

    def theme_icon(self):
        return {'light': ft.Icons.LIGHT_MODE_OUTLINED, 'dark': ft.Icons.DARK_MODE_OUTLINED}.get(self.s.get('m_theme'), ft.Icons.BRIGHTNESS_AUTO_OUTLINED)

    def set_theme(self, mode):
        self.set('m_theme', mode)
        self.page.theme_mode = {'light': ft.ThemeMode.LIGHT, 'dark': ft.ThemeMode.DARK}.get(mode, ft.ThemeMode.SYSTEM)
        self.theme_btn.icon = self.theme_icon()
        if getattr(self, 'theme_seg', None):
            self.theme_seg.selected = {mode}
        self.update()

    def cycle_theme(self, _e):
        order = ['system', 'light', 'dark']
        self.set_theme(order[(order.index(self.s.get('m_theme', 'system')) + 1) % 3] if self.s.get('m_theme') in order else 'light')

    # ---------------------------------------------------------------- the status panel: the step, a bar, and the log
    def build_status_panel(self):
        self.st_icon = ft.Icon(ft.Icons.CHECK_CIRCLE_OUTLINE, size=22, color=ft.Colors.PRIMARY)
        self.st_head = ft.Text(t('idle'), size=15, weight=ft.FontWeight.W_600, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS)
        self.st_detail = soft(t('idle_detail'), no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS)
        self.st_pct = ft.Text('', size=15, weight=ft.FontWeight.W_600, color=ft.Colors.PRIMARY)
        self.st_bar = ft.ProgressBar(value=0, bar_height=6, border_radius=3, bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST)
        self.st_cancel = ft.OutlinedButton(t('cancel'), icon=ft.Icons.STOP_CIRCLE_OUTLINED, visible=False, on_click=self.cancel)
        self.st_steps = ft.Row([], spacing=6, wrap=True)
        self.log_open = bool(self.s.get('m_log_open'))
        self.st_toggle = ft.TextButton(t('log_hide') if self.log_open else t('log_show'),
                                       icon=ft.Icons.EXPAND_MORE if self.log_open else ft.Icons.TERMINAL, on_click=lambda e: self.toggle_log())
        self.log_view = ft.ListView(spacing=0, auto_scroll=True, expand=True, padding=ft.padding.symmetric(8, 12))
        self.log_box = ft.Container(self.log_view, height=180, border_radius=12, bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                                    visible=self.log_open)
        tools = ft.Row([ft.IconButton(ft.Icons.CONTENT_COPY, icon_size=18, tooltip=t('log_copy'), on_click=self.copy_log),
                        ft.IconButton(ft.Icons.DELETE_SWEEP_OUTLINED, icon_size=18, tooltip=t('log_clear'), on_click=self.clear_log),
                        self.st_toggle], spacing=0, tight=True)
        self.status = ft.Container(ft.Column([
            ft.Row([self.st_icon, ft.Column([self.st_head, self.st_detail], spacing=0, expand=True), self.st_pct, self.st_cancel, tools],
                   spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            self.st_bar, self.st_steps, self.log_box], spacing=10, tight=True),
            padding=ft.padding.only(left=24, right=16, top=14, bottom=14), bgcolor=SURF_LOW,
            border=ft.border.only(top=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)))
        self.st_steps.visible = False

    def log_line(self, text):
        mark = text.lstrip()
        color, weight = None, None
        if mark.startswith('***') or 'error' in mark.lower()[:60] or '¡TAMAÑO DISTINTO!' in mark:
            color, weight = ft.Colors.ERROR, ft.FontWeight.W_600
        elif mark.startswith('==='):
            color, weight = ft.Colors.PRIMARY, ft.FontWeight.W_700
        return ft.Text(text.rstrip('\n'), font_family=MONO, size=12, color=color, weight=weight, selectable=True, no_wrap=False)

    def out(self, text):
        with self.lock:
            for line in str(text).rstrip('\n').split('\n'):
                self.pending.append(line)

    def toggle_log(self, want=None):
        self.log_open = (not self.log_open) if want is None else want
        self.log_box.visible = self.log_open
        self.st_toggle.text = t('log_hide') if self.log_open else t('log_show')
        self.st_toggle.icon = ft.Icons.EXPAND_MORE if self.log_open else ft.Icons.TERMINAL
        self.set('m_log_open', self.log_open)
        self.later()

    def clear_log(self, _e):
        with self.lock:
            self.log_view.controls.clear()
            self.pending.clear()
        self.update()

    def copy_log(self, _e):
        with self.lock:
            text = '\n'.join(c.value for c in self.log_view.controls)
        self.page.set_clipboard(text)
        self.toast(t('log_copied'))

    def draw_steps(self, names, current, failed=False):
        self.st_steps.controls.clear()
        self.st_steps.visible = len(names) > 1
        for i, name in enumerate(names):
            if i < current:
                self.st_steps.controls.append(chip(name, ft.Icons.CHECK, ft.Colors.ON_PRIMARY_CONTAINER, ft.Colors.PRIMARY_CONTAINER))
            elif i == current:
                self.st_steps.controls.append(chip(name, ft.Icons.ERROR_OUTLINE if failed else ft.Icons.PLAY_ARROW_ROUNDED,
                                                   ft.Colors.ON_ERROR if failed else ft.Colors.ON_PRIMARY,
                                                   ft.Colors.ERROR if failed else ft.Colors.PRIMARY))
            else:
                self.st_steps.controls.append(chip(name, None, ft.Colors.ON_SURFACE_VARIANT, ft.Colors.SURFACE_CONTAINER_HIGHEST))
            if i < len(names) - 1:
                self.st_steps.controls.append(ft.Icon(ft.Icons.CHEVRON_RIGHT, size=16, color=ft.Colors.OUTLINE))

    def status_set(self, head=None, detail=None, fraction=False, pct=None):
        """fraction: None spins, a number fills the bar, False leaves it"""
        if head is not None:
            self.st_head.value = head
        if detail is not None:
            self.st_detail.value = detail
        if fraction is not False:
            self.st_bar.value = None if fraction is None else max(0.0, min(1.0, fraction))
            self.st_pct.value = '' if fraction is None else (pct if pct is not None else f'{fraction * 100:.0f} %')
        self.later()

    # ---------------------------------------------------------------- running things in the background
    def run_task(self, what, steps, on_done=None, on_fail=None):
        """steps: [(chip label, kind, payload)], kind 'proc' (payload: (argv, line callback or None, head)) or 'fn' (payload: fn(task)).
        Each runs in turn on a thread; the first failure stops them. on_done() runs after all went well."""
        if self.busy:
            self.toast(t('busy'))
            return False
        self.busy, self.cancel_flag, self.began, self.task_name = True, False, time.time(), what
        self.st_cancel.visible, self.st_cancel.disabled, self.st_cancel.text = True, False, t('cancel')
        self.st_icon.name, self.st_icon.color = ft.Icons.PENDING_OUTLINED, ft.Colors.PRIMARY
        self.st_bar.color = None
        names = [s[0] for s in steps]
        self.draw_steps(names, 0)
        self.status_set(what + '…', '', None)
        self.out(f'=== {what}')
        if not self.log_open:
            self.toggle_log(True)
        self.update()

        def run():
            ok, i = True, 0
            try:
                for i, (label, kind, payload) in enumerate(steps):
                    if self.cancel_flag:
                        break
                    self.draw_steps(names, i)
                    if kind == 'proc':
                        argv, on_line, head = payload
                        self.status_set(head or label, '', None)
                        self.out('> ' + ' '.join(quote(a) for a in argv))
                        self.proc = core.popen(argv, env=core.build_env(self.s))
                        for line in self.proc.stdout:
                            self.out(line)
                            if on_line:
                                on_line(line)
                        code = self.proc.wait()
                        self.proc = None
                        if self.cancel_flag:
                            break
                        if code:
                            self.out(t('step_error', what=label, code=code))
                            ok = False
                            break
                    else:
                        self.status_set(label, '', None)
                        payload(self)
                if self.cancel_flag:
                    ok = False
            except core.Cancelled:
                ok = False
            except Exception as e:  # shown, not raised: the window stays
                self.out(f'*** {e}')
                ok = False
            finally:
                self.proc = None
                self.finish(ok, names, i)
                try:
                    if ok and on_done:
                        on_done()
                    elif not ok and on_fail:
                        on_fail()
                except Exception as e:
                    self.out(f'*** {e}')
                self.later()
        threading.Thread(target=run, daemon=True).start()
        return True

    def finish(self, ok, names, i):
        self.busy = False
        self.st_cancel.visible = False
        took = core.clock(time.time() - self.began)
        if ok:
            self.draw_steps(names, len(names))
            self.st_icon.name, self.st_icon.color = ft.Icons.CHECK_CIRCLE, ft.Colors.PRIMARY
            self.st_bar.color = None
            self.status_set(t('done') if len(names) > 1 else f'{self.task_name}: {t("done").lower()}', t('done_took', took=took), 1.0, '')
        elif self.cancel_flag:
            self.draw_steps(names, i, failed=True)
            self.st_icon.name, self.st_icon.color = ft.Icons.CANCEL_OUTLINED, ft.Colors.ON_SURFACE_VARIANT
            self.status_set(t('cancelled'), t('cancelled_detail', what=self.task_name), 0, '')
        else:
            self.draw_steps(names, i, failed=True)
            self.st_icon.name, self.st_icon.color = ft.Icons.ERROR_OUTLINE, ft.Colors.ERROR
            self.st_bar.color = ft.Colors.ERROR
            self.status_set(t('failed', what=self.task_name), t('failed_detail'), 1.0, '')
            if not self.log_open:
                self.toggle_log(True)
        self.out(f'({took})')

    def cancel(self, _e=None):
        if not self.busy:
            return
        self.cancel_flag = True
        self.st_cancel.disabled, self.st_cancel.text = True, t('cancelling')
        self.update()
        core.kill_tree(self.proc)

    def cancelled(self):
        return self.cancel_flag

    # ---------------------------------------------------------------- 1. Inicio / requirements
    def build_home(self):
        self.req_list = ft.Column(spacing=0)
        self.req_summary = ft.Row([], spacing=8)
        self.req_count = chip('')
        dkp_row, self.dkp_field = self.path_field(t('req_devkitpro'), 'devkitpro', 'dir', on_set=lambda v: self.refresh_requirements())
        hero = ft.Container(ft.Row([
            ft.Column([
                ft.Text(t('home_welcome'), size=26, weight=ft.FontWeight.W_600, color=ft.Colors.ON_PRIMARY_CONTAINER),
                ft.Text(t('home_intro'), size=14, color=ft.Colors.ON_PRIMARY_CONTAINER),
                ft.Row([ft.FilledButton(t('home_go_game'), icon=ft.Icons.VIDEOGAME_ASSET, on_click=lambda e: self.show('juego')),
                        ft.OutlinedButton(t('home_go_console'), icon=ft.Icons.SEND_TO_MOBILE_OUTLINED, on_click=lambda e: self.show('consola'))],
                       spacing=10)], spacing=10, expand=True),
            ft.Container(ft.Row([badge('3DS', ft.Colors.PRIMARY, ft.Colors.ON_PRIMARY),
                                 ft.Icon(ft.Icons.ARROW_FORWARD_ROUNDED, size=28, color=ft.Colors.ON_PRIMARY_CONTAINER),
                                 badge('NX', ft.Colors.TERTIARY, ft.Colors.ON_TERTIARY)], spacing=10, tight=True),
                         padding=ft.padding.only(left=20))],
            vertical_alignment=ft.CrossAxisAlignment.CENTER), padding=28, border_radius=24, bgcolor=ft.Colors.PRIMARY_CONTAINER)
        reqs = card(t('req_title'), [
            dkp_row,
            self.req_list,
            self.req_summary,
            ft.Row([note(t('req_dump_note'), expand=True), ft.TextButton(t('req_decrypt_page'), icon=ft.Icons.OPEN_IN_NEW,
                                                            on_click=lambda e: self.page.launch_url(core.LINKS['decrypt']))],
                   vertical_alignment=ft.CrossAxisAlignment.CENTER)],
            icon=ft.Icons.CHECKLIST, subtitle=t('req_sub'),
            trailing=ft.Row([self.req_count, ft.FilledTonalButton(t('req_recheck'), icon=ft.Icons.REFRESH,
                                                                  on_click=lambda e: self.refresh_requirements())], spacing=10, tight=True))
        self.refresh_requirements(update=False)
        return ft.Column([hero, reqs], spacing=20)

    def requirement_items(self):
        return example_requirements() if self.shot else core.check_items(self.s)

    def refresh_requirements(self, update=True):
        if not hasattr(self, 'req_list'):
            return
        items = self.requirement_items()
        self.req_list.controls.clear()
        all_ok = True
        for n, (name, use, ok, detail, fixes) in enumerate(items):
            required = '(opcional)' not in name
            all_ok &= ok or not required
            label = name.replace(' (opcional)', '')
            if ok:
                icon = ft.Icon(ft.Icons.CHECK_CIRCLE, color=ft.Colors.PRIMARY, size=22)
            elif required:
                icon = ft.Icon(ft.Icons.CANCEL, color=ft.Colors.ERROR, size=22)
            else:
                icon = ft.Icon(ft.Icons.REMOVE_CIRCLE_OUTLINE, color=ft.Colors.OUTLINE, size=22)
            title = ft.Row([ft.Text(label, size=14, weight=ft.FontWeight.W_500)] +
                           ([chip(t('req_optional'), None, ft.Colors.ON_SURFACE_VARIANT, ft.Colors.SURFACE_CONTAINER_HIGHEST)] if not required else []),
                           spacing=8, wrap=True)
            text = ft.Column([title, soft(f'{t("req_for", use=use)} · {short_path(detail, 70)}', size=12, no_wrap=True,
                                          overflow=ft.TextOverflow.ELLIPSIS, tooltip=detail)], spacing=2, expand=True)
            row = [icon, text]
            if not ok:
                btns = []
                for i, (blabel, action) in enumerate(fixes):
                    cb = (lambda a: lambda e: self.fix(a))(action)
                    if i == 0 and action[0] != 'url':
                        btns.append(ft.FilledTonalButton(blabel, on_click=cb))
                    else:
                        btns.append(ft.TextButton(blabel, on_click=cb, icon=ft.Icons.OPEN_IN_NEW if action[0] == 'url' else None))
                row.append(ft.Row(btns, spacing=4, tight=True, wrap=True))
            if n:
                self.req_list.controls.append(ft.Divider(height=1, color=ft.Colors.with_opacity(0.5, ft.Colors.OUTLINE_VARIANT)))
            self.req_list.controls.append(ft.Container(ft.Row(row, spacing=14, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                                                       padding=ft.padding.symmetric(10, 4)))
        okc = sum(1 for it in items if it[2])
        self.req_count.content.controls[-1].value = t('req_ok_count', ok=okc, n=len(items))
        self.req_summary.controls = [ft.Icon(ft.Icons.VERIFIED if all_ok else ft.Icons.WARNING_AMBER_ROUNDED,
                                             color=ft.Colors.PRIMARY if all_ok else ft.Colors.ERROR, size=20),
                                     ft.Text(t('req_all_ok') if all_ok else t('req_missing'), weight=ft.FontWeight.W_600,
                                             color=ft.Colors.PRIMARY if all_ok else ft.Colors.ERROR)]
        if update:
            self.update()

    def fix(self, action):
        kind = action[0]
        if kind == 'url':
            self.page.launch_url(action[1])
        elif kind in ('pick_file', 'pick_dir'):
            def got(p, key=action[1]):
                self.set(key, p)
                self.refresh_requirements()
            (self.pick_file if kind == 'pick_file' else self.pick_dir)(got)
        elif kind == 'pip':
            self.run_task('Instalando ' + action[1], [('pip', 'proc', ([sys.executable, '-m', 'pip', 'install', '--user', action[1]], None,
                                                                   'Instalando ' + action[1]))], on_done=self.refresh_requirements)
        elif kind == 'devkitpro':
            self.run_task('devkitPro', [('devkitPro', 'fn', lambda task: core.get_devkitpro(self.out, self.download_status))])
        elif kind == 'pacman':
            msg = core.open_dkp_console(self.s, core.pacman_command())
            self.out(msg) if msg else self.toast(t('need_dkp_first'))
            self.later()
        elif kind == 'ounce':
            self.confirm(t('ounce_confirm_title'), t('ounce_confirm'), self.install_ounce)
        elif kind == 'hacbrewpack':
            def get(task):
                dest = core.get_hacbrewpack(self.out, self.download_status)
                if dest:
                    self.set('hacbrewpack', dest)
            self.run_task('hacBrewPack', [('hacBrewPack', 'fn', get)], on_done=self.refresh_requirements)
        elif kind == 'hbloader':
            self.run_task('nx-hbloader', [('nx-hbloader', 'fn', lambda task: self.set('hbloader', core.get_hbloader(self.out, self.download_status)))],
                          on_done=self.refresh_requirements)
        elif kind == 'keys_ftp':
            self.run_task('prod.keys', [('prod.keys', 'fn', lambda task: core.get_keys(self.s, self.out))], on_done=self.refresh_requirements)
        elif kind == 'sysarc':
            self.pick_dir(lambda src: self.run_task('Archivos de sistema', [('Importar', 'fn', lambda task: core.import_archives(src, self.out))],
                                                    on_done=self.refresh_requirements), t('sysarc_pick'))

    def install_ounce(self):
        msg = core.open_dkp_console(self.s, core.ounce_command())
        self.out(msg) if msg else self.toast(t('need_dkp_first'))
        self.later()

    def download_status(self, text):
        import re
        m = re.search(r'(\d+)%$', text or '')
        self.status_set(None, text, int(m.group(1)) / 100 if m else None)

    def confirm(self, title, text, then):
        dlg = ft.AlertDialog(modal=True, title=ft.Text(title), content=ft.Container(ft.Text(text), width=480))

        def close(go):
            self.page.close(dlg)
            if go:
                then()
        dlg.actions = [ft.TextButton(t('close'), on_click=lambda e: close(False)), ft.FilledButton(t('continue'), on_click=lambda e: close(True))]
        self.page.open(dlg)

    # ---------------------------------------------------------------- 2. Juego
    def build_game(self):
        s = self.s
        # the game itself
        self.g_icon = ft.Container(ft.Icon(ft.Icons.VIDEOGAME_ASSET_OUTLINED, size=40, color=ft.Colors.ON_SURFACE_VARIANT), width=96, height=96,
                                   border_radius=18, bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST, alignment=ft.alignment.center,
                                   clip_behavior=ft.ClipBehavior.ANTI_ALIAS)
        self.g_name = ft.Text(t('game_none'), size=20, weight=ft.FontWeight.W_600, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS)
        self.g_sub = soft(t('game_none_hint'), size=13)
        self.g_chips = ft.Row([], spacing=6, wrap=True)
        self.g_path = soft('', size=12, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS)
        self.g_short = ft.TextField(label=t('game_short'), value=s.get('m_name', ''), helper_text=t('game_short_hint'), dense=True, width=240,
                                    border_radius=10, text_size=13, on_blur=lambda e: self.set('m_name', core.slug(self.g_short.value)),
                                    on_change=lambda e: self.set('m_name', core.slug(self.g_short.value)))
        game_card = card(t('game_card'), [
            ft.Row([self.g_icon, ft.Column([self.g_name, self.g_sub, self.g_chips, self.g_path], spacing=5, expand=True)], spacing=18,
                   vertical_alignment=ft.CrossAxisAlignment.START),
            ft.Row([ft.FilledTonalButton(t('game_pick_dump'), icon=ft.Icons.INSERT_DRIVE_FILE_OUTLINED,
                                         on_click=lambda e: self.pick_file(self.set_source, t('pick_dump_title'), ['3ds', 'cci', 'cia', 'cxi', 'app'])),
                    ft.OutlinedButton(t('game_pick_folder'), icon=ft.Icons.FOLDER_OPEN_OUTLINED,
                                      on_click=lambda e: self.pick_dir(self.set_source, t('pick_folder_title'))),
                    ft.Container(expand=True), self.g_short], spacing=10, vertical_alignment=ft.CrossAxisAlignment.START)],
            icon=ft.Icons.VIDEOGAME_ASSET_OUTLINED, subtitle=t('game_card_sub'))

        # its update, DLC and a mod
        self.ex_rows = {}
        rows = []
        for kind in ('update', 'dlc'):
            sw = ft.Switch(value=False, on_change=lambda e, k=kind: self.extra_switched(k))
            name = ft.Text('', size=13, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS)
            sub = soft('', size=12)
            btn = ft.TextButton(t('extra_pick'), icon=ft.Icons.FOLDER_OPEN_OUTLINED,
                                on_click=lambda e, k=kind: self.pick_file(lambda p, k=k: self.set_extra(k, p), t('extra_' + k),
                                                                          ['cia', '3ds', 'cci', 'cxi', 'app']))
            self.ex_rows[kind] = (sw, name, sub, btn)
            rows.append(ft.Row([ft.Icon(ft.Icons.SYSTEM_UPDATE_ALT if kind == 'update' else ft.Icons.EXTENSION_OUTLINED, size=20,
                                        color=ft.Colors.ON_SURFACE_VARIANT),
                                ft.Column([ft.Text(t('extra_' + kind), size=14, weight=ft.FontWeight.W_500), sub], spacing=1, width=230),
                                ft.Container(name, expand=True), btn, sw], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER))
        self.mod_name = ft.Text('', size=13, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS)
        self.mod_sub = soft(t('mod_none'), size=12)
        self.mod_clear = ft.IconButton(ft.Icons.CLOSE, tooltip=t('extra_remove'), icon_size=18, on_click=lambda e: self.set_mod(''))
        rows.append(ft.Row([ft.Icon(ft.Icons.BRUSH_OUTLINED, size=20, color=ft.Colors.ON_SURFACE_VARIANT),
                            ft.Column([ft.Text(t('extra_mod'), size=14, weight=ft.FontWeight.W_500), self.mod_sub], spacing=1, expand=True),
                            ft.Container(self.mod_name, width=180),
                            ft.TextButton(t('mod_zip'), icon=ft.Icons.FOLDER_ZIP_OUTLINED,
                                          on_click=lambda e: self.pick_file(self.set_mod, t('extra_mod'), ['zip'])),
                            ft.TextButton(t('mod_folder'), icon=ft.Icons.FOLDER_OPEN_OUTLINED,
                                          on_click=lambda e: self.pick_dir(self.set_mod, t('extra_mod'))),
                            self.mod_clear], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER))
        self.ex_note = note(t('extras_folder_note'))
        self.ex_body = ft.Column([rows[0], ft.Divider(height=1, color=ft.Colors.with_opacity(0.5, ft.Colors.OUTLINE_VARIANT)), rows[1],
                                  ft.Divider(height=1, color=ft.Colors.with_opacity(0.5, ft.Colors.OUTLINE_VARIANT)), rows[2]], spacing=8)
        extras_card = card(t('extras_title'), [self.ex_note, self.ex_body], icon=ft.Icons.LIBRARY_ADD_OUTLINED)

        # the console and the renderer
        self.tg_seg = ft.SegmentedButton(selected={s.get('m_target', 'switch')}, allow_empty_selection=False, show_selected_icon=True,
                                         segments=[ft.Segment('switch', label=ft.Text(t('target_switch')), icon=ft.Icon(ft.Icons.GAMEPAD_OUTLINED)),
                                                   ft.Segment('switch2', label=ft.Text(t('target_switch2')), icon=ft.Icon(ft.Icons.GAMEPAD))],
                                         on_change=lambda e: self.target_changed(next(iter(e.control.selected))))
        self.tg_desc = note('')
        self.rd_tiles = {}
        tiles = []
        for key, icon in (('both', ft.Icons.TUNE), ('deko3d', ft.Icons.SPEED), ('gl', ft.Icons.SHIELD_OUTLINED)):
            title = {'both': 'renderer_both', 'deko3d': 'renderer_dk', 'gl': 'renderer_gl'}[key]
            radio = ft.Icon(ft.Icons.RADIO_BUTTON_UNCHECKED, size=20)
            tile = ft.Container(ft.Row([radio, ft.Column([ft.Row([ft.Icon(icon, size=18, color=ft.Colors.PRIMARY),
                                                                   ft.Text(t(title), size=14, weight=ft.FontWeight.W_600, expand=True)],
                                                                  spacing=6, vertical_alignment=ft.CrossAxisAlignment.START),
                                                           soft(t(title + '_desc'), size=12.5)], spacing=3, expand=True)],
                                       spacing=12, vertical_alignment=ft.CrossAxisAlignment.START),
                                padding=14, border_radius=12, ink=True, on_click=lambda e, k=key: self.backend_changed(k), col={'sm': 12, 'md': 4})
            self.rd_tiles[key] = (tile, radio)
            tiles.append(tile)
        self.rd_grid = ft.ResponsiveRow(tiles, spacing=10, run_spacing=10)
        self.rd_s2 = note(t('renderer_s2_note'), ft.Icons.INFO_OUTLINE)
        self.sh_switch = ft.Switch(label=t('shaders_switch'), value=bool(s.get('m_shaders', True)),
                                   on_change=lambda e: self.set('m_shaders', e.control.value))
        self.sh_desc = note(t('shaders_desc'), ft.Icons.SCHEDULE)
        self.sh_gl = note(t('shaders_gl_note'))
        target_card = card(t('target_title'), [self.tg_seg, self.tg_desc], icon=ft.Icons.DEVICES_OTHER_OUTLINED)
        self.renderer_card = card(t('renderer_title'), [self.rd_grid, self.rd_s2], icon=ft.Icons.PALETTE_OUTLINED)
        self.shaders_card = card(t('shaders_title'), [self.sh_switch, self.sh_desc, self.sh_gl], icon=ft.Icons.AUTO_AWESOME_OUTLINED)

        # advanced
        cpu = os.cpu_count() or 4
        jobs = int(s.get('m_jobs') or cpu)
        self.jobs_text = ft.Text(t('adv_jobs', n=jobs), size=13)
        jobs_slider = ft.Slider(min=1, max=max(2, cpu), divisions=max(1, cpu - 1), value=min(jobs, max(2, cpu)), label='{value}',
                                on_change=lambda e: self.jobs_changed(int(e.control.value)), expand=True)
        gen = ft.Dropdown(label=t('adv_gen'), value=s.get('m_gen') or 'auto', dense=True, width=230, text_size=13,
                          options=[ft.dropdown.Option('auto', t('adv_gen_auto'))] + [ft.dropdown.Option(g, g) for g in core.GENS],
                          on_change=lambda e: self.set('m_gen', '' if e.control.value == 'auto' else e.control.value))
        opt = ft.Dropdown(label=t('adv_opt'), value=s.get('m_opt') or '-O2', dense=True, width=150, text_size=13,
                          options=[ft.dropdown.Option(o, o) for o in core.OPTS], on_change=lambda e: self.set('m_opt', e.control.value))
        title_f = ft.TextField(label=t('adv_title_f'), hint_text=t('adv_title_hint'), value=s.get('m_title', ''), dense=True, expand=True,
                               border_radius=10, text_size=13, on_blur=lambda e: self.set('m_title', e.control.value.strip()))
        version_f = ft.TextField(label=t('adv_version'), value=s.get('m_version') or '0.1.0', dense=True, width=130, border_radius=10,
                                 text_size=13, on_blur=lambda e: self.set('m_version', e.control.value.strip() or '0.1.0'))
        icon_row, _ = self.path_field(t('adv_icon'), 'm_icon', 'file', ['jpg', 'jpeg'], t('adv_icon_hint'))
        work_row, _ = self.path_field(t('adv_work'), 'm_work', 'dir', hint=t('adv_work_hint'))

        def flag(key, label, desc):
            return ft.Row([ft.Switch(value=bool(s.get(key)), on_change=lambda e: self.set(key, e.control.value)),
                           ft.Column([ft.Text(label, size=13.5, weight=ft.FontWeight.W_500), soft(desc, size=12)], spacing=0, expand=True)],
                          spacing=10, col={'sm': 12, 'md': 4})
        adv = ft.ExpansionTile(
            title=ft.Text(t('adv_title'), size=17, weight=ft.FontWeight.W_600), subtitle=soft(t('adv_sub'), size=13),
            leading=ft.Container(ft.Icon(ft.Icons.TUNE, size=20, color=ft.Colors.ON_SECONDARY_CONTAINER), width=36, height=36, border_radius=18,
                                 bgcolor=ft.Colors.SECONDARY_CONTAINER, alignment=ft.alignment.center),
            initially_expanded=bool(self.shot and self.shot[0] == 'juego-avanzado'), maintain_state=True,
            tile_padding=ft.padding.symmetric(6, 20), controls_padding=ft.padding.only(left=20, right=20, bottom=20),
            shape=ft.RoundedRectangleBorder(radius=16), collapsed_shape=ft.RoundedRectangleBorder(radius=16),
            bgcolor=SURF_LOW, collapsed_bgcolor=SURF_LOW,
            controls=[ft.Column([
                ft.Row([ft.Icon(ft.Icons.MEMORY, size=18, color=ft.Colors.ON_SURFACE_VARIANT), self.jobs_text, jobs_slider], spacing=10,
                       vertical_alignment=ft.CrossAxisAlignment.CENTER),
                ft.Row([gen, opt, version_f], spacing=12, wrap=True),
                ft.Row([title_f], spacing=12), icon_row, work_row,
                ft.ResponsiveRow([flag('m_no_gen', t('adv_no_gen'), t('adv_no_gen_desc')),
                                  flag('m_entries', t('adv_entries'), t('adv_entries_desc')),
                                  flag('m_reextract', t('adv_reextract'), t('adv_reextract_desc'))], spacing=10, run_spacing=10)],
                spacing=16)])
        adv_box = ft.Container(adv, border_radius=16, border=ft.border.all(1, ft.Colors.with_opacity(0.6, ft.Colors.OUTLINE_VARIANT)),
                               clip_behavior=ft.ClipBehavior.ANTI_ALIAS)

        # go, and what came out
        self.build_btn = ft.FilledButton(t('build'), icon=ft.Icons.BUILD_ROUNDED, on_click=lambda e: self.start_build(),
                                         style=ft.ButtonStyle(padding=ft.padding.symmetric(18, 28), text_style=ft.TextStyle(size=15)))
        actions = ft.Row([ft.OutlinedButton(t('build_cmd'), icon=ft.Icons.CODE, on_click=lambda e: self.show_command()), self.build_btn],
                         alignment=ft.MainAxisAlignment.END, spacing=12)
        self.ready_path = ft.Text('', size=13, font_family=MONO, selectable=True, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS)
        self.ready_extra = soft('', size=12.5)
        self.ready_card = ft.Container(ft.Column([
            ft.Row([ft.Container(ft.Icon(ft.Icons.SD_CARD, color=ft.Colors.ON_TERTIARY_CONTAINER), width=40, height=40, border_radius=20,
                                 bgcolor=ft.Colors.TERTIARY_CONTAINER, alignment=ft.alignment.center),
                    ft.Column([ft.Text(t('ready_title'), size=17, weight=ft.FontWeight.W_600), soft(t('ready_desc'), size=13)], spacing=1,
                              expand=True)], spacing=12),
            ft.Container(ft.Row([ft.Icon(ft.Icons.FOLDER_OUTLINED, size=18, color=ft.Colors.ON_SURFACE_VARIANT), ft.Container(self.ready_path, expand=True)],
                                spacing=8), padding=ft.padding.symmetric(10, 14), border_radius=10, bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST),
            self.ready_extra,
            ft.Row([ft.FilledTonalButton(t('ready_open'), icon=ft.Icons.FOLDER_OPEN, on_click=lambda e: core.open_folder(self.ready)),
                    ft.FilledTonalButton(t('ready_copy'), icon=ft.Icons.SD_CARD_OUTLINED, on_click=lambda e: self.copy_to_sd_dialog()),
                    ft.FilledButton(t('ready_send'), icon=ft.Icons.SEND, on_click=lambda e: self.send_from_game()),
                    ft.TextButton(t('ready_nsp'), icon=ft.Icons.APPS, on_click=lambda e: self.make_nsp())], spacing=10, wrap=True)],
            spacing=12), padding=20, border_radius=16, bgcolor=ft.Colors.with_opacity(0.35, ft.Colors.TERTIARY_CONTAINER),
            border=ft.border.all(1, ft.Colors.with_opacity(0.6, ft.Colors.TERTIARY)))
        self.refresh_game(update=False)
        self.target_changed(s.get('m_target', 'switch'), update=False)
        return ft.Column([heading(t('game_title'), t('game_sub')), game_card, extras_card, target_card, self.renderer_card, self.shaders_card,
                          adv_box, actions, self.ready_card], spacing=18)

    def jobs_changed(self, n):
        self.set('m_jobs', n)
        self.jobs_text.value = t('adv_jobs', n=n)
        self.later()

    def target_changed(self, target, update=True):
        self.set('m_target', target)
        self.tg_seg.selected = {target}
        self.tg_desc.controls[1].value = t('target_switch2_desc' if target == 'switch2' else 'target_switch_desc')
        s2 = target == 'switch2'
        self.rd_grid.visible = not s2
        self.rd_s2.visible = s2
        self.backend_changed(self.s.get('m_backend', 'both'), update=False)
        if update:
            self.update()

    def backend_changed(self, key, update=True):
        self.set('m_backend', key)
        for k, (tile, radio) in self.rd_tiles.items():
            on = k == key
            radio.name = ft.Icons.RADIO_BUTTON_CHECKED if on else ft.Icons.RADIO_BUTTON_UNCHECKED
            radio.color = ft.Colors.PRIMARY if on else ft.Colors.ON_SURFACE_VARIANT
            tile.bgcolor = ft.Colors.SECONDARY_CONTAINER if on else ft.Colors.SURFACE
            tile.border = ft.border.all(1.5 if on else 1, ft.Colors.PRIMARY if on else ft.Colors.OUTLINE_VARIANT)
        gl_only = self.s.get('m_target') == 'switch2' or key == 'gl'
        self.sh_switch.disabled = gl_only
        self.sh_desc.visible = not gl_only
        self.sh_gl.visible = gl_only
        if update:
            self.update()

    # -- the chosen game
    def set_source(self, path, quiet=False):
        self.set('m_source', path)
        self.game = None
        self.extras = {}
        if not quiet:
            self.set('m_update', '')
            self.set('m_dlc', '')
            self.set('m_mod', '')
        if hasattr(self, 'g_name'):
            self.g_name.value = t('game_reading')
            self.later()

        def read():
            info = core.game_info(path, self.s.get('m_3ds_keys'))
            found = core.nearby_extras(path) if info['kind'] == 'dump' and not info['error'] else {}
            self.game, self.extras = info, found
            if not quiet:
                if info.get('short'):
                    self.set('m_name', info['short'] if info['kind'] == 'dump' else core.slug(os.path.basename(os.path.normpath(path))))
                for k in ('update', 'dlc'):
                    if k in found:
                        self.set('m_' + k, found[k])
            if hasattr(self, 'g_name'):
                self.refresh_game()
        threading.Thread(target=read, daemon=True).start()

    def refresh_game(self, update=True):
        g = self.game
        if not g:
            self.g_icon.content = ft.Icon(ft.Icons.VIDEOGAME_ASSET_OUTLINED, size=40, color=ft.Colors.ON_SURFACE_VARIANT)
            if self.g_name.value != t('game_reading'):
                self.g_name.value = t('game_none')
            self.g_sub.value = t('game_none_hint')
            self.g_chips.controls = []
            self.g_path.value = ''
        else:
            self.g_icon.content = (ft.Image(src_base64=g['icon'], width=96, height=96, filter_quality=ft.FilterQuality.NONE, fit=ft.ImageFit.COVER)
                                   if g['icon'] else ft.Icon(ft.Icons.VIDEOGAME_ASSET_OUTLINED, size=40, color=ft.Colors.ON_SURFACE_VARIANT))
            self.g_name.value = g['name'] or os.path.basename(os.path.normpath(g['path']))
            self.g_sub.value = (g['publisher'] or '') if not g['error'] else g['error']
            self.g_sub.color = ft.Colors.ERROR if g['error'] else ft.Colors.ON_SURFACE_VARIANT
            chips = [chip(t('game_kind_dump') if g['kind'] == 'dump' else t('game_kind_folder'),
                          ft.Icons.INSERT_DRIVE_FILE_OUTLINED if g['kind'] == 'dump' else ft.Icons.FOLDER_OUTLINED)]
            if g['title_id']:
                chips.append(chip(g['title_id'], ft.Icons.TAG))
            if g['encrypted']:
                chips.append(chip(t('game_encrypted'), ft.Icons.LOCK_OUTLINE, ft.Colors.ON_TERTIARY_CONTAINER, ft.Colors.TERTIARY_CONTAINER))
            if g['kind'] == 'dump' and os.path.isfile(os.path.join(self.game_dir(), 'code.bin')):
                chips.append(chip(t('game_extracted'), ft.Icons.CHECK, ft.Colors.ON_PRIMARY_CONTAINER, ft.Colors.PRIMARY_CONTAINER))
            self.g_chips.controls = chips
            self.g_path.value = g['path'] if not self.shot else self.s.get('m_source', '')
            self.g_short.value = self.s.get('m_name', '')
        dump = bool(g and g['kind'] == 'dump')
        self.ex_note.visible = not dump
        self.ex_body.disabled = not dump
        self.ex_body.opacity = 1 if dump else 0.45
        for kind, (sw, name, sub, _btn) in self.ex_rows.items():
            path = self.s.get('m_' + kind) or ''
            sw.value = bool(path)
            sw.disabled = not path
            name.value = os.path.basename(path) if path else ''
            found = self.extras.get(kind)
            if path and found and os.path.normcase(found) == os.path.normcase(path):
                sub.value = t('extra_found' if kind == 'update' else 'extra_found_dlc')
            elif path:
                sub.value = ''
            else:
                sub.value = t('extra_none_' + kind)
        mod = self.s.get('m_mod') or ''
        self.mod_name.value = os.path.basename(mod.rstrip('/\\'))
        self.mod_clear.visible = bool(mod)
        self.refresh_ready(update=False)
        if update:
            self.later()

    def extra_switched(self, kind):
        sw = self.ex_rows[kind][0]
        if not sw.value:
            self.set('m_' + kind, '')
        elif self.extras.get(kind):
            self.set('m_' + kind, self.extras[kind])
        self.refresh_game()

    def set_extra(self, kind, path):
        self.set('m_' + kind, path)
        self.refresh_game()

    def set_mod(self, path):
        self.set('m_mod', path)
        self.refresh_game()

    def game_dir(self):
        g = self.game
        src = self.s.get('m_source') or ''
        if (g and g['kind'] == 'folder') or (not g and os.path.isdir(src)):
            return os.path.abspath(src)
        return os.path.join(self.s.get('m_games') or os.path.join(core.ROOT, 'games'), self.s.get('m_name') or 'game')

    def game_name(self):
        return os.path.basename(os.path.normpath(self.game_dir()))

    def refresh_ready(self, update=True):
        if not hasattr(self, 'ready_card'):
            return
        ready = self.ready
        self.ready_card.visible = bool(ready and (self.shot or os.path.isdir(ready)))
        self.ready_path.value = ready
        nsp = core.nsp_for(self.work_dir(), os.path.basename(os.path.dirname(ready.rstrip('/\\')))) if ready else None
        extra = []
        if getattr(self, 'last_shaders', None):
            extra.append(t('ready_shaders', n=self.last_shaders[0]))
        if nsp:
            extra.append(os.path.basename(nsp))
        self.ready_extra.value = ' · '.join(extra)
        self.ready_extra.visible = bool(extra)
        if update:
            self.later()

    def work_dir(self):
        return self.s.get('m_work') or core.default_work()

    # -- the build's steps
    def plan(self):
        """[(chip label, 'proc', (argv, line callback, head))] for the chosen game and options"""
        s = self.s
        src = s.get('m_source') or ''
        name = s.get('m_name') or ''
        g = self.game or {}
        folder = g.get('kind') == 'folder' or os.path.isdir(src)
        if not src:
            raise ValueError(t('build_need_game'))
        game_dir = self.game_dir()
        if not folder and not core.re.fullmatch(r'[a-z0-9_]+', name):
            raise ValueError(t('build_bad_name'))
        steps = []
        update, dlc, mod = (s.get('m_update') or '', s.get('m_dlc') or '', s.get('m_mod') or '') if not folder else ('', '', '')
        extract = False
        if not folder:
            have = os.path.isfile(os.path.join(game_dir, 'code.bin'))
            extract = (not have or s.get('m_reextract') or bool(mod) or (update and not os.path.isfile(os.path.join(game_dir, 'update_title.bin')))
                       or (dlc and not os.path.isfile(os.path.join(game_dir, 'dlc_contents.bin'))))
            if extract:
                steps.append((t('step_extract'), 'proc', (core.extract_argv(src, game_dir, update, dlc, [mod] if mod else [], s.get('m_3ds_keys')),
                                                          None, t('phase_extract'))))
        if extract or s.get('m_entries') or not os.path.isfile(os.path.join(game_dir, 'functions.txt')):
            a, b = core.entries_argvs(game_dir)
            steps.append((t('step_entries'), 'proc', (a, None, t('phase_entries'))))
            steps.append((t('step_cro'), 'proc', (b, None, t('phase_entries'))))
        target = s.get('m_target') or 'switch'
        backend = 'gl' if target == 'switch2' else (s.get('m_backend') or 'both')
        argv = core.build_argv(game_dir, target, backend, bool(s.get('m_shaders', True)), s.get('m_jobs'), s.get('m_work') or None,
                               s.get('m_gen') or None, s.get('m_opt') or None, s.get('m_title') or None, s.get('m_icon') or None,
                               s.get('m_version') or None, bool(s.get('m_no_gen')))
        steps.append((t('step_build'), 'proc', (argv, None, t('phase_runtime'))))
        return steps

    def show_command(self):
        try:
            steps = self.plan()
        except ValueError as e:
            self.toast(str(e), error=True)
            return
        text = '\n\n'.join(' '.join(quote(a) for a in p[0]) for _l, _k, p in steps)
        dlg = ft.AlertDialog(title=ft.Text(t('build_cmd_title')),
                             content=ft.Container(ft.Text(text, font_family=MONO, size=12, selectable=True), width=720,
                                                  padding=14, border_radius=10, bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST))
        dlg.actions = [ft.TextButton(t('close'), on_click=lambda e: self.page.close(dlg))]
        self.page.open(dlg)

    def start_build(self):
        try:
            steps = self.plan()
        except ValueError as e:
            self.toast(str(e), error=True)
            return
        if not os.path.isfile(core.dkp_path(self.s, 'devkitA64', 'bin', 'aarch64-none-elf-gcc' + ('.exe' if core.WIN else ''))):
            self.toast(t('build_need_dkp'), error=True)
            return
        prog = core.BuildProgress()
        labels = {k: t('phase_' + k) for k in core.BuildProgress.PHASES}
        self.last_shaders = None

        def on_line(line):
            got = prog.feed(line)
            if not got:
                return
            if 'phase' not in got:
                return
            head = labels[got['phase']] + ({'gl': ' (OpenGL)', 'deko3d': ' (deko3d)'}.get(got.get('pass'), ''))
            self.status_set(head, '', got['fraction'])
            if prog.shaders_done:
                self.last_shaders = prog.shaders_done
            if got.get('ready'):
                self.ready = got['ready'].replace('\\', '/')

        argv, _cb, head = steps[-1][2]
        steps[-1] = (steps[-1][0], 'proc', (argv, on_line, head))
        self.ready_card.visible = False

        def done():
            if not prog.ready:
                self.ready = core.ready_folder(self.s.get('m_work'), self.game_name(), self.s.get('m_target') or 'switch')
            self.set('m_ready', self.ready)
            self.refresh_ready()
            if getattr(self, 'send_field', None):
                self.send_field.value = self.ready
        self.run_task(t('build_what', name=self.game_name()), steps, on_done=done, on_fail=lambda: self.refresh_ready())

    def make_nsp(self):
        miss = [n for n, k in (('hacBrewPack', 'hacbrewpack'), ('prod.keys', 'keys')) if not os.path.isfile(self.s[k])]
        if not os.path.isfile(os.path.join(self.s['hbloader'], 'source', 'main.c')):
            miss.append('nx-hbloader')
        if miss:
            self.toast(t('nsp_missing', what=', '.join(miss)), error=True)
            return
        work = self.work_dir()
        game_dir = self.game_dir()
        self.run_task(t('step_nsp'), [(t('step_nsp'), 'proc', (core.nsp_argv(self.s, game_dir, os.path.join(work, 'nsp'), work), None,
                                                               t('step_nsp')))], on_done=lambda: self.refresh_ready())

    def send_from_game(self):
        self.show('consola')
        if getattr(self, 'send_field', None):
            self.send_field.value = self.ready
            self.update()

    def copy_to_sd_dialog(self):
        drives = example_drives() if self.shot else core.removable_drives()
        opts = [ft.dropdown.Option(root, f'{root}  {label}'.strip()) for root, label in drives]
        target = {'path': drives[0][0] if drives else ''}
        dd = ft.Dropdown(label=t('copy_sd_drive'), options=opts, value=target['path'] or None, width=300, dense=True,
                         on_change=lambda e: target.update(path=e.control.value))
        where = soft('' if drives else t('copy_sd_none'))

        def picked(p):
            target['path'] = p
            where.value = p
            self.update()
        dlg = ft.AlertDialog(title=ft.Text(t('copy_sd_title')), content=ft.Container(ft.Column([
            soft(self.ready, size=12), ft.Row([dd, ft.TextButton(t('pick_folder'), icon=ft.Icons.FOLDER_OPEN_OUTLINED,
                                                                 on_click=lambda e: self.pick_dir(picked))]), where], tight=True, spacing=12), width=520))

        def go(_e):
            self.page.close(dlg)
            if target['path']:
                self.send(self.ready, 'sd', sd=target['path'])
        dlg.actions = [ft.TextButton(t('close'), on_click=lambda e: self.page.close(dlg)), ft.FilledButton(t('copy_sd_go'), on_click=go)]
        self.page.open(dlg)

    # ---------------------------------------------------------------- 3. Consola
    def build_console(self):
        if not hasattr(self, 'conn_pickers'):
            self.conn_pickers = []
        conn = ConnectionPicker(self)
        self.conn_pickers.append(conn)
        self.send_field = ft.TextField(label=t('send_folder'), value=self.ready, hint_text=t('send_folder_hint'), dense=True, expand=True,
                                       border_radius=10, text_size=13)

        def picked(p):
            self.send_field.value = p
            self.update()
        nsp_sw = ft.Switch(label=t('send_nsp'), value=bool(self.s.get('m_nsp', True)), on_change=lambda e: self.set('m_nsp', e.control.value))
        send_card = card(t('send_title'), [
            ft.Row([self.send_field, ft.IconButton(ft.Icons.FOLDER_OPEN_OUTLINED, tooltip=t('pick_folder'),
                                                   on_click=lambda e: self.pick_dir(picked, t('send_folder')))], spacing=4),
            ft.Row([nsp_sw, ft.Container(expand=True),
                    ft.FilledButton(t('send_go'), icon=ft.Icons.SEND, on_click=lambda e: self.send(self.send_field.value.strip(), conn.kind()),
                                    style=ft.ButtonStyle(padding=ft.padding.symmetric(16, 24)))], vertical_alignment=ft.CrossAxisAlignment.CENTER)],
            icon=ft.Icons.UPLOAD_OUTLINED, subtitle=t('send_finish'))
        tid = (self.game or {}).get('title_id', '') or ''
        self.log_tid = ft.TextField(label=t('gamelog_tid'), value=tid.lower(), dense=True, width=240, border_radius=10, text_size=13,
                                    text_style=ft.TextStyle(font_family=MONO))
        log_card = card(t('gamelog_title'), [
            ft.Row([self.log_tid, ft.FilledTonalButton(t('gamelog_read'), icon=ft.Icons.ARTICLE_OUTLINED, on_click=lambda e: self.read_game_log(conn)),
                    ft.Container(soft(t('gamelog_desc'), size=12), expand=True)], spacing=12,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER)],
            icon=ft.Icons.BUG_REPORT_OUTLINED)
        return ft.Column([heading(t('console_title'), t('console_sub')), conn.control, send_card, log_card], spacing=18)

    def send(self, folder, kind, sd=None):
        if not folder or not os.path.isdir(folder):
            self.toast(t('send_need_folder'), error=True)
            return
        s = dict(self.s)
        if sd:
            s['m_sd'] = sd
        name = os.path.basename(os.path.dirname(folder.rstrip('/\\'))) or 'port'
        extra = []
        nsp = core.nsp_for(self.work_dir(), name)
        if nsp and self.s.get('m_nsp', True):
            extra.append((nsp, f'/3ds-nx/nsp/{name}.nsp'))

        def go(task):
            link = core.open_link(kind, s)
            try:
                def prog(f, done, total):
                    self.status_set(None, t('send_progress', file=f or name, done=core.size_text(done), total=core.size_text(total)),
                                    done / max(1, total))
                n, total = core.send_folder(link, folder, prog, self.cancelled, extra)
                self.out(t('send_done', n=n, size=core.size_text(total), where=link.name))
                self.out(t('send_finish'))
            finally:
                link.close()
        self.run_task(t('send_what', name=name), [(t('step_send'), 'fn', go)])

    def read_game_log(self, conn):
        tid = self.log_tid.value.strip().lower().removeprefix('0x')
        if not core.re.fullmatch(r'[0-9a-f]{16}', tid):
            self.toast(t('gamelog_need_tid'), error=True)
            return
        kind = conn.kind()

        def go(task):
            link = core.open_link(kind, self.s)
            try:
                self.out('\n'.join(core.read_game_log(link, tid)))
            finally:
                link.close()
        self.run_task(t('gamelog_read'), [(t('gamelog_read'), 'fn', go)])

    # ---------------------------------------------------------------- 4. Shaders
    def build_shaders(self):
        if not hasattr(self, 'conn_pickers'):
            self.conn_pickers = []
        conn = ConnectionPicker(self)
        self.conn_pickers.append(conn)
        self.sh_games = ft.Dropdown(label=t('sh_game'), dense=True, expand=True, text_size=13, options=[],
                                    on_change=lambda e: self.sh_pick_game(e.control.value))
        self.sh_tid = ft.TextField(label=t('sh_tid'), dense=True, width=220, border_radius=10, text_size=13,
                                   text_style=ft.TextStyle(font_family=MONO))
        self.sh_fill_games()
        export_card = card(t('sh_export_title'), [
            ft.Row([self.sh_games, self.sh_tid], spacing=12),
            ft.Row([ft.OutlinedButton(t('sh_scan'), icon=ft.Icons.TRAVEL_EXPLORE, on_click=lambda e: self.sh_scan(conn)), ft.Container(expand=True),
                    ft.FilledButton(t('sh_export'), icon=ft.Icons.DOWNLOAD, on_click=lambda e: self.sh_export(conn))])],
            icon=ft.Icons.DOWNLOAD_OUTLINED, subtitle=t('sh_export_desc'))
        file_row, self.sh_file = self.path_field(t('sh_file'), 'm_sh_file', 'file', ['3dsnx-shaders'])
        import_card = card(t('sh_import_title'), [
            file_row,
            ft.Row([ft.Container(expand=True), ft.FilledButton(t('sh_import'), icon=ft.Icons.UPLOAD, on_click=lambda e: self.sh_import(conn))])],
            icon=ft.Icons.UPLOAD_OUTLINED, subtitle=t('sh_import_desc'))
        sync_card = card(t('sh_sync_title'), [
            ft.Row([soft(t('sh_sync_desc'), size=13, expand=True),
                    ft.FilledTonalButton(t('sh_sync'), icon=ft.Icons.SYNC, on_click=lambda e: self.sh_sync(conn))], spacing=16,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER)], icon=ft.Icons.SYNC_ALT)
        warn = ft.Container(note(t('sh_note'), ft.Icons.SHIELD_OUTLINED, ft.Colors.ON_TERTIARY_CONTAINER), padding=14, border_radius=12,
                            bgcolor=ft.Colors.TERTIARY_CONTAINER)
        return ft.Column([heading(t('sh_title'), t('sh_sub')), warn, conn.control,
                          export_card, import_card,
                          sync_card], spacing=18)

    def sh_fill_games(self, on_console=None):
        known = example_known() if self.shot else core.known_games(self.s.get('m_games') or os.path.join(core.ROOT, 'games'))
        tids = list(on_console) if on_console is not None else list(known)
        opts = []
        for tid in tids:
            name = known.get(tid, (t('sh_unknown'), ''))[0]
            opts.append(ft.dropdown.Option(tid, name))
        self.sh_games.options = opts
        if opts and not self.sh_tid.value:
            self.sh_games.value = opts[0].key
            self.sh_tid.value = opts[0].key

    def sh_pick_game(self, tid):
        self.sh_tid.value = tid or ''
        self.update()

    def sh_scan(self, conn):
        kind = conn.kind()

        def go(task):
            link = core.open_link(kind, self.s)
            try:
                tids = core.cache_titles(link)
            finally:
                link.close()
            self.sh_tid.value = ''
            self.sh_fill_games(tids)
            self.out(t('sh_scan_found', n=len(tids)) if tids else t('sh_scan_none'))
        self.run_task(t('sh_scan'), [(t('sh_scan'), 'fn', go)])

    def sh_export(self, conn):
        tid = self.sh_tid.value.strip().lower().removeprefix('0x')
        if not core.re.fullmatch(r'[0-9a-f]{16}', tid):
            self.toast(t('gamelog_need_tid'), error=True)
            return
        kind = conn.kind()

        def save(out):
            if not out.endswith(core.SHARE_EXT):
                out += core.SHARE_EXT

            def go(task):
                import dk_shaders
                link = core.open_link(kind, self.s)
                try:
                    dk_shaders.export_shaders(link, tid, out, log=self.out)
                finally:
                    link.close()
            self.run_task(t('step_export'), [(t('step_export'), 'fn', go)])
        self.pick_file(save, t('save_shaders_title'), ['3dsnx-shaders'], save_name=tid + core.SHARE_EXT)

    def sh_import(self, conn):
        f = (self.s.get('m_sh_file') or '').strip()
        if not f or not os.path.isfile(f):
            self.toast(t('sh_need_file'), error=True)
            return
        kind = conn.kind()

        def go(task):
            import dk_shaders
            link = core.open_link(kind, self.s)
            try:
                dk_shaders.import_shaders(link, f, log=self.out)
            finally:
                link.close()
        self.run_task(t('step_import'), [(t('step_import'), 'fn', go)])

    def sh_sync(self, conn):
        kind = conn.kind()
        if kind == 'ttx':
            self.toast(t('sh_sync_ttx'), error=True)
            return
        try:
            where = ['--sd', core.link_target('sd', self.s)] if kind == 'sd' else ['--ftp', f"{self.s['ftp_host']}:{self.s['ftp_port']}"]
        except RuntimeError as e:
            self.toast(str(e), error=True)
            return
        argv = [sys.executable, '-u', os.path.join(HERE, 'dk_shaders.py'), 'sync'] + where
        self.run_task(t('sh_sync_title'), [(t('sh_sync'), 'proc', (argv, None, t('sh_sync_title')))])

    # ---------------------------------------------------------------- 5. Ajustes
    def build_settings(self):
        rows = []
        for key, label, kind, exts in (('devkitpro', 'set_dkp', 'dir', None), ('m_games', 'set_games', 'dir', None),
                                       ('m_work', 'set_work', 'dir', None), ('m_3ds_keys', 'set_3ds_keys', 'dir', None),
                                       ('keys', 'set_keys', 'file', ['keys']), ('hacbrewpack', 'set_hbp', 'file', None),
                                       ('hbloader', 'set_hbl', 'dir', None)):
            row, _tf = self.path_field(t(label), key, kind, exts, hint=t('adv_work_hint') if key == 'm_work' else None)
            row.col = {'sm': 12, 'md': 6}
            rows.append(row)
        paths = card(t('set_paths'), [ft.ResponsiveRow(rows, spacing=14, run_spacing=14), note(t('set_keys_note'), ft.Icons.KEY_OUTLINED)],
                     icon=ft.Icons.FOLDER_SPECIAL_OUTLINED)
        self.theme_seg = ft.SegmentedButton(selected={self.s.get('m_theme', 'system')}, allow_empty_selection=False,
                                            segments=[ft.Segment('system', label=ft.Text(t('theme_system')), icon=ft.Icon(ft.Icons.BRIGHTNESS_AUTO_OUTLINED)),
                                                      ft.Segment('light', label=ft.Text(t('theme_light')), icon=ft.Icon(ft.Icons.LIGHT_MODE_OUTLINED)),
                                                      ft.Segment('dark', label=ft.Text(t('theme_dark')), icon=ft.Icon(ft.Icons.DARK_MODE_OUTLINED))],
                                            on_change=lambda e: self.set_theme(next(iter(e.control.selected))))
        look = card(t('set_look'), [ft.Text(t('set_theme'), size=14), self.theme_seg], icon=ft.Icons.PALETTE_OUTLINED)

        def seg(key, choices):
            return ft.SegmentedButton(selected={self.s.get(key)}, allow_empty_selection=False, show_selected_icon=False,
                                      segments=[ft.Segment(v, label=ft.Text(l)) for v, l in choices],
                                      on_change=lambda e: self.default_changed(key, next(iter(e.control.selected))))
        defaults = card(t('set_defaults'), [
            ft.Row([ft.Text(t('target_title'), size=14, width=120), seg('m_target', [('switch', t('target_switch')), ('switch2', t('target_switch2'))])],
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Row([ft.Text(t('renderer_title'), size=14, width=120),
                    seg('m_backend', [('both', 'Ambos'), ('deko3d', 'deko3d'), ('gl', 'OpenGL')])], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Row([ft.Text(t('shaders_title'), size=14, width=120),
                    ft.Switch(label=t('shaders_switch'), value=bool(self.s.get('m_shaders', True)),
                              on_change=lambda e: self.default_changed('m_shaders', e.control.value))], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            note(t('set_saved'), ft.Icons.SAVE_OUTLINED)], icon=ft.Icons.TUNE)
        classic = card(t('set_classic'), [ft.Row([soft(t('set_classic_desc'), size=13, expand=True),
                                                  ft.OutlinedButton(t('set_classic'), icon=ft.Icons.OPEN_IN_NEW, on_click=lambda e: self.open_classic())])],
                       icon=ft.Icons.WEB_ASSET)
        return ft.Column([heading(t('set_title'), t('set_sub')), paths, ft.ResponsiveRow([ft.Container(look, col={'sm': 12, 'lg': 5}),
                                                                                       ft.Container(defaults, col={'sm': 12, 'lg': 7})],
                                                                                      spacing=18, run_spacing=18), classic], spacing=18)

    def default_changed(self, key, value):
        self.set(key, value)
        if key == 'm_target' and hasattr(self, 'tg_seg'):
            self.target_changed(value, update=False)
        elif key == 'm_backend' and hasattr(self, 'rd_tiles'):
            self.backend_changed(value, update=False)
        elif key == 'm_shaders' and hasattr(self, 'sh_switch'):
            self.sh_switch.value = value
        self.update()

    def open_classic(self):
        open_classic_window()

    # ---------------------------------------------------------------- 6. Ayuda
    def build_help(self):
        steps = []
        for i, (title, text) in enumerate(t('help_steps'), 1):
            steps.append(ft.Container(ft.Column([
                ft.Container(ft.Text(str(i), size=15, weight=ft.FontWeight.W_700, color=ft.Colors.ON_PRIMARY), width=32, height=32,
                             border_radius=16, bgcolor=ft.Colors.PRIMARY, alignment=ft.alignment.center),
                ft.Text(title, size=15, weight=ft.FontWeight.W_600), soft(text, size=13)], spacing=8),
                padding=18, border_radius=16, bgcolor=SURF_LOW, col={'sm': 12, 'md': 6, 'xl': 3},
                border=ft.border.all(1, ft.Colors.with_opacity(0.6, ft.Colors.OUTLINE_VARIANT))))
        faq = []
        for i, (q, a) in enumerate(t('help_faq')):
            if i:
                faq.append(ft.Divider(height=1, color=ft.Colors.with_opacity(0.5, ft.Colors.OUTLINE_VARIANT)))
            faq.append(ft.Column([ft.Text(q, size=14, weight=ft.FontWeight.W_600), soft(a, size=13)], spacing=3))
        about = card(t('help_about_title'), [soft(t('help_about'), size=13),
                                             ft.Row([ft.TextButton('devkitPro', icon=ft.Icons.OPEN_IN_NEW, on_click=lambda e: self.page.launch_url(core.LINKS['devkitpro'])),
                                                     ft.TextButton('ounce-devkit', icon=ft.Icons.OPEN_IN_NEW, on_click=lambda e: self.page.launch_url(core.LINKS['ounce'])),
                                                     ft.TextButton('ftpd', icon=ft.Icons.OPEN_IN_NEW, on_click=lambda e: self.page.launch_url(core.LINKS['ftpd'])),
                                                     ft.OutlinedButton(t('help_classic'), icon=ft.Icons.WEB_ASSET, on_click=lambda e: self.open_classic())],
                                                    wrap=True)], icon=ft.Icons.INFO_OUTLINE)
        return ft.Column([heading(t('help_title'), t('help_sub')), ft.Text(t('help_steps_title'), size=18, weight=ft.FontWeight.W_600),
                          ft.ResponsiveRow(steps, spacing=14, run_spacing=14), card(t('help_faq_title'), faq, icon=ft.Icons.QUESTION_ANSWER_OUTLINED),
                          about], spacing=18)


class ConnectionPicker:
    """the way to the console's card: an SD card in this PC, FTP or Toronja Transfer; the same settings wherever it's shown"""

    def __init__(self, app: App):
        self.app = app
        s = app.s
        self.seg = ft.SegmentedButton(selected={s.get('m_link', 'sd')}, allow_empty_selection=False, show_selected_icon=False,
                                      segments=[ft.Segment('sd', label=ft.Text(t('conn_sd')), icon=ft.Icon(ft.Icons.SD_CARD_OUTLINED)),
                                                ft.Segment('ftp', label=ft.Text(t('conn_ftp')), icon=ft.Icon(ft.Icons.LAN_OUTLINED)),
                                                ft.Segment('ttx', label=ft.Text(t('conn_ttx')), icon=ft.Icon(ft.Icons.BOLT))],
                                      on_change=lambda e: self.kind_changed(next(iter(e.control.selected))))
        self.desc = note('')
        self.drives = ft.Dropdown(label=t('conn_drive'), dense=True, width=300, text_size=13, options=[],
                                  on_change=lambda e: self.app.set('m_sd', e.control.value))
        self.sd_folder = soft('', size=12)
        self.sd_row = ft.Row([self.drives, ft.IconButton(ft.Icons.REFRESH, tooltip=t('conn_refresh'), on_click=lambda e: self.refresh(True)),
                              ft.TextButton(t('pick_folder'), icon=ft.Icons.FOLDER_OPEN_OUTLINED, on_click=lambda e: app.pick_dir(self.picked)),
                              self.sd_folder], spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER, wrap=True)
        self.ftp_host = ft.TextField(label=t('conn_host'), value=s.get('ftp_host', ''), dense=True, width=220, border_radius=10, text_size=13,
                                     on_blur=lambda e: self.app.set('ftp_host', e.control.value.strip()))
        self.ftp_port = ft.TextField(label=t('conn_port'), value=str(s.get('ftp_port', '5000')), dense=True, width=110, border_radius=10,
                                     text_size=13, on_blur=lambda e: self.app.set('ftp_port', e.control.value.strip() or '5000'))
        self.ftp_row = ft.Row([self.ftp_host, self.ftp_port, ft.TextButton(t('conn_ftpd_page'), icon=ft.Icons.OPEN_IN_NEW,
                                                                           on_click=lambda e: app.page.launch_url(core.LINKS['ftpd']))],
                              spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self.ttx_host = ft.TextField(label=t('conn_host'), value=s.get('m_ttx_host', ''), dense=True, width=220, border_radius=10, text_size=13,
                                     on_blur=lambda e: self.app.set('m_ttx_host', e.control.value.strip()))
        self.ttx_port = ft.TextField(label=t('conn_port'), value=str(s.get('m_ttx_port', core.TTX_PORT)), dense=True, width=110,
                                     border_radius=10, text_size=13, on_blur=lambda e: self.app.set('m_ttx_port', e.control.value.strip() or str(core.TTX_PORT)))
        self.ttx_row = ft.Row([self.ttx_host, self.ttx_port], spacing=10)
        self.result = ft.Row([], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self.control = card(t('conn_title'), [self.seg, self.desc, self.sd_row, self.ftp_row, self.ttx_row,
                                              ft.Row([ft.FilledTonalButton(t('conn_test'), icon=ft.Icons.WIFI_TETHERING, on_click=lambda e: self.test()),
                                                      self.result], spacing=14, vertical_alignment=ft.CrossAxisAlignment.CENTER)],
                            icon=ft.Icons.CABLE)
        self.refresh(scan=True, update=False)

    def kind(self):
        return self.app.s.get('m_link', 'sd')

    def kind_changed(self, kind):
        self.app.set('m_link', kind)
        for c in self.app.conn_pickers:
            c.refresh(update=False)
        self.app.update()

    def picked(self, p):
        self.app.set('m_sd', p)
        self.refresh(True)

    def refresh(self, scan=False, update=True):
        s = self.app.s
        kind = self.kind()
        self.seg.selected = {kind}
        self.desc.controls[1].value = t('conn_' + kind + '_desc')
        self.sd_row.visible, self.ftp_row.visible, self.ttx_row.visible = kind == 'sd', kind == 'ftp', kind == 'ttx'
        self.ftp_host.value, self.ftp_port.value = s.get('ftp_host', ''), str(s.get('ftp_port', '5000'))
        self.ttx_host.value, self.ttx_port.value = s.get('m_ttx_host', ''), str(s.get('m_ttx_port', core.TTX_PORT))
        if kind == 'sd' and (scan or not self.drives.options):
            drives = example_drives() if self.app.shot else core.removable_drives()
            sd = s.get('m_sd') or ''
            opts = [ft.dropdown.Option(root.rstrip('\\'), f'{root.rstrip(chr(92))}  {label}'.strip()) for root, label in drives]
            if sd and not any(o.key.lower() == sd.lower() for o in opts):
                opts.append(ft.dropdown.Option(sd, short_path(sd, 40)))
            self.drives.options = opts
            if not sd and opts:
                sd = opts[0].key
                self.app.set('m_sd', sd)
            self.drives.value = sd or None
            self.drives.hint_text = None if opts else t('conn_no_drives')
        if update:
            self.app.update()

    def test(self):
        kind = self.kind()
        self.result.controls = [ft.ProgressRing(width=16, height=16, stroke_width=2), soft(t('conn_testing'))]
        self.app.update()

        def go():
            try:
                link = core.open_link(kind, self.app.s)
                try:
                    what = core.test_link(link)
                finally:
                    link.close()
                self.result.controls = [ft.Icon(ft.Icons.CHECK_CIRCLE, color=ft.Colors.PRIMARY, size=18),
                                        ft.Text(t('conn_ok', what=what), size=13, color=ft.Colors.PRIMARY)]
            except Exception as e:
                self.result.controls = [ft.Icon(ft.Icons.ERROR_OUTLINE, color=ft.Colors.ERROR, size=18),
                                        ft.Text(t('conn_fail', why=e), size=13, color=ft.Colors.ERROR)]
            self.app.later()
        threading.Thread(target=go, daemon=True).start()


def quote(a):
    a = str(a)
    return f'"{a}"' if (' ' in a or not a) else a


# ---------------------------------------------------------------- --screenshot: example state, nothing real touched
EXAMPLE_NAME, EXAMPLE_SHORT, EXAMPLE_TID, EXAMPLE_DUMP = 'Mi juego de 3DS', 'mijuego', '000400000F800100', 'D:/3DS/mi-juego.3ds'


def example_settings():
    return {
        'devkitpro': 'C:/devkitPro', 'm_games': 'C:/3ds-nx/games', 'm_work': '', 'm_3ds_keys': 'C:/Users/tu/.3ds',
        'keys': 'C:/Users/tu/.3ds-nx/prod.keys', 'hacbrewpack': 'C:/3ds-nx/third_party/nxtools/hacbrewpack.exe',
        'hbloader': 'C:/3ds-nx/third_party/nxtools/nx-hbloader', 'm_source': EXAMPLE_DUMP, 'm_name': EXAMPLE_SHORT,
        'm_update': 'D:/3DS/mi-juego (update).cia', 'm_dlc': '', 'm_mod': '',
        'm_target': 'switch', 'm_backend': 'both', 'm_shaders': True, 'm_jobs': os.cpu_count() or 8, 'm_link': 'sd', 'm_sd': 'I:',
        'ftp_host': '192.168.1.20', 'ftp_port': '5000', 'm_ttx_host': '192.168.1.20', 'm_ttx_port': '28302',
        'm_ready': f'C:/3ds-nx/build_switch/{EXAMPLE_SHORT}/sd', 'm_log_open': True, 'm_theme': 'system', 'm_sh_file': '',
    }


def example_requirements():
    ok = lambda n, use, d: (n, use, True, d, [])  # noqa: E731
    return [ok('Python 3.10 o más nuevo', 'todo', sys.version.split()[0]),
            ok('devkitPro (devkitA64)', 'compilar', 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-gcc.exe'),
            ok('libnx y switch-tools', 'compilar', 'ok'), ok('switch-mesa, libdrm_nouveau, glad (OpenGL)', 'compilar', 'ok'),
            ok('ounce-devkit (opcional)', 'el NRO de Switch 2', 'ok'), ok('Pillow (opcional)', 'el ícono del juego', 'ok'),
            ('hacBrewPack (opcional)', 'el NSP', False, 'C:/3ds-nx/third_party/nxtools/hacbrewpack.exe',
             [('Descargar', ('none',)), ('Elegir archivo…', ('none',)), ('Página', ('url', ''))]),
            ok('nx-hbloader (opcional)', 'el NSP', 'C:/3ds-nx/third_party/nxtools/nx-hbloader'),
            ('prod.keys de tu consola (opcional)', 'el NSP', False, 'C:/Users/tu/.3ds-nx/prod.keys',
             [('Traer de la consola por FTP', ('none',)), ('Elegir archivo…', ('none',)), ('Lockpick_RCM', ('url', ''))]),
            ok('Archivos de sistema del 3DS (opcional)', 'los juegos que usan la fuente o los Mii', '7 importados')]


def example_drives():
    return [('I:\\', 'SWITCH SD')]


def example_known():
    return {EXAMPLE_TID.lower(): (EXAMPLE_NAME, ''), '000400000f800200': ('Otro juego de 3DS', ''), '000400000f800300': ('Un tercer juego', '')}


def example_icon():
    """a 48x48 icon drawn here (a cartridge with a gamepad on its label, in the window's teal), so no real game's art is shown"""
    bg, body, dark, label, ink = (224, 242, 239), (0, 121, 107), (0, 77, 64), (178, 223, 219), (0, 77, 64)
    px = [[bg] * 48 for _ in range(48)]

    def box(x0, y0, x1, y1, c):
        for y in range(y0, y1):
            for x in range(x0, x1):
                px[y][x] = c
    box(9, 5, 39, 44, dark)          # the cartridge's outline
    box(10, 6, 38, 43, body)
    box(30, 6, 38, 12, bg)           # its cut corner
    box(30, 6, 31, 12, dark)
    box(31, 12, 38, 13, dark)
    for i in range(7):               # the grip lines at the bottom
        box(13 + i * 3, 38, 14 + i * 3, 42, dark)
    box(13, 14, 35, 34, label)       # the label
    box(16, 20, 32, 29, ink)         # a gamepad on it
    box(18, 19, 22, 30, ink)
    box(26, 19, 30, 30, ink)
    box(18, 23, 21, 24, label)       # its cross
    box(19, 22, 20, 25, label)
    box(27, 22, 28, 23, label)       # its buttons
    box(29, 24, 30, 25, label)
    import base64
    return base64.b64encode(core.png_bytes(px)).decode()


def example_game():
    """a made-up game for --screenshot: no real game's name, title id or art"""
    return {'kind': 'dump', 'path': EXAMPLE_DUMP, 'name': EXAMPLE_NAME, 'publisher': 'Tu editor', 'title_id': EXAMPLE_TID,
            'icon': example_icon(), 'encrypted': False, 'error': '', 'short': EXAMPLE_SHORT, 'extracted': False}, EXAMPLE_SHORT


def apply_example_state(app, section):
    g, short = example_game()
    app.game = g
    app.s['m_name'] = short
    app.s['m_source'] = EXAMPLE_DUMP
    app.extras = {'update': app.s['m_update']}
    app.ready = app.s['m_ready']
    app.last_shaders = (1843, 1843)
    for line in ['=== Compilar ' + short, '> python -u tools/switch/build_switch.py games/' + short + ' --backend both --target switch',
                 '==== gl', 'runtime: 268 files', 'game code: 2311 files', '  200/2311', '  400/2311', '  600/2311', '  800/2311',
                 '  1000/2311', '  1200/2311', '  1400/2311']:
        app.pending.append(line)
    app.out('')
    log = section == 'registro'  # (an extra picture: the build's log open)
    app.log_open = log
    app.log_box.visible = log
    app.st_toggle.text, app.st_toggle.icon = (t('log_hide'), ft.Icons.EXPAND_MORE) if log else (t('log_show'), ft.Icons.TERMINAL)
    if section in ('juego', 'juego-avanzado', 'registro'):
        app.busy = True
        app.st_cancel.visible = True
        app.st_icon.name = ft.Icons.PENDING_OUTLINED
        app.draw_steps([t('step_extract'), t('step_entries'), t('step_cro'), t('step_build')], 3)
        app.status_set(t('phase_game') + ' (OpenGL)', '1400/2311', 1400 / 2311)
    elif section == 'consola':
        app.busy = True
        app.st_cancel.visible = True
        app.st_icon.name = ft.Icons.PENDING_OUTLINED
        app.pending.clear()
        app.status_set(t('send_what', name=short) + '…', t('send_progress', file=f'3ds-nx/games/{short}/romfs.bin', done='412.6 MB', total='689.3 MB'),
                       412.6 / 689.3)
    else:
        app.pending.clear()
        app.st_icon.name = ft.Icons.CHECK_CIRCLE
        app.status_set(t('done'), t('done_took', took='6 min 41 s'), 1.0, '')


def fit_screen(page):
    """--screenshot: the window inside the main screen's work area (a window past its edge comes out black), at most 1240x860"""
    if not core.WIN:
        return
    import ctypes
    from ctypes import wintypes
    r = wintypes.RECT()
    ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)  # SPI_GETWORKAREA, in pixels
    scale = ctypes.windll.user32.GetDpiForSystem() / 96 if hasattr(ctypes.windll.user32, 'GetDpiForSystem') else 1
    w, h = (r.right - r.left) / scale, (r.bottom - r.top) / scale
    page.window.width = min(page.window.width or 1240, w - 16)
    page.window.height = min(page.window.height or 860, h - 8)
    page.window.left, page.window.top = r.left / scale + 8, r.top / scale + 4


def grab_window(title, out):
    """the window's client area to a PNG (PrintWindow, so another window on top doesn't matter)"""
    import ctypes
    from ctypes import wintypes
    from PIL import Image
    user32, gdi = ctypes.windll.user32, ctypes.windll.gdi32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _l):
        n = user32.GetWindowTextLengthW(h)
        b = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(h, b, n + 1)
        if b.value == title and user32.IsWindowVisible(h):
            found.append(h)
        return True
    user32.EnumWindows(each, 0)
    if not found:
        raise RuntimeError(f'no window called {title!r}')
    h = found[0]
    r = wintypes.RECT()
    user32.GetClientRect(h, ctypes.byref(r))
    w, hgt = r.right, r.bottom
    if w < 200 or hgt < 200:
        raise RuntimeError(f'the window is {w}x{hgt}')
    hdc = user32.GetDC(h)
    mdc = gdi.CreateCompatibleDC(hdc)
    bmp = gdi.CreateCompatibleBitmap(hdc, w, hgt)
    gdi.SelectObject(mdc, bmp)
    user32.PrintWindow(h, mdc, 3)  # PW_CLIENTONLY | PW_RENDERFULLCONTENT

    class BIH(ctypes.Structure):
        _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG), ('biHeight', wintypes.LONG), ('biPlanes', wintypes.WORD),
                    ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD), ('biSizeImage', wintypes.DWORD),
                    ('biXPelsPerMeter', wintypes.LONG), ('biYPelsPerMeter', wintypes.LONG), ('biClrUsed', wintypes.DWORD),
                    ('biClrImportant', wintypes.DWORD)]
    bi = BIH(biSize=ctypes.sizeof(BIH), biWidth=w, biHeight=-hgt, biPlanes=1, biBitCount=32)
    buf = ctypes.create_string_buffer(w * hgt * 4)
    gdi.GetDIBits(mdc, bmp, 0, hgt, buf, ctypes.byref(bi), 0)
    gdi.DeleteObject(bmp)
    gdi.DeleteDC(mdc)
    user32.ReleaseDC(h, hdc)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    Image.frombuffer('RGBA', (w, hgt), buf, 'raw', 'BGRA', 0, 1).convert('RGB').save(out)


# ---------------------------------------------------------------- start
def dry_run(args):
    s = core.load_settings()
    for k, v in (('m_source', args.source), ('m_name', args.name), ('m_target', args.target), ('m_backend', args.backend),
                 ('m_jobs', args.jobs), ('m_work', args.work)):
        if v is not None:
            s[k] = v
    if args.no_shaders:
        s['m_shaders'] = False

    class Fake(App):  # the plan alone, without a window
        def __init__(self):
            self.s, self.shot = s, None
            self.game = core.game_info(s['m_source'], s.get('m_3ds_keys')) if s.get('m_source') and os.path.exists(s['m_source']) else None
            if self.game and not s.get('m_name'):
                s['m_name'] = self.game.get('short', '')
    try:
        steps = Fake().plan()
    except ValueError as e:
        print(f'error: {e}')
        return 1
    for label, _kind, (argv, _cb, _head) in steps:
        print(f'[{label}]  ' + ' '.join(quote(a) for a in argv))
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--screenshot', nargs=2, metavar=('SECTION', 'OUT'), help='open at a section with example state, save a PNG, exit')
    ap.add_argument('--dry-run', action='store_true', help="print the build's command lines and exit")
    ap.add_argument('--source', help='(--dry-run) the dump or game folder')
    ap.add_argument('--name', help='(--dry-run) the short name')
    ap.add_argument('--target', choices=('switch', 'switch2'))
    ap.add_argument('--backend', choices=('both', 'deko3d', 'gl'))
    ap.add_argument('--no-shaders', action='store_true')
    ap.add_argument('--jobs', type=int)
    ap.add_argument('--work')
    ap.add_argument('--theme', choices=('light', 'dark'), help='(--screenshot) the theme')
    ap.add_argument('--size', help='(--screenshot) WxH of the window, 1240x860 by default')
    ap.add_argument('--scroll', type=int, default=0, help='(--screenshot) scroll the section down this many pixels first')
    args = ap.parse_args()
    if args.dry_run:
        return dry_run(args)
    shot = None
    if args.screenshot:
        section, out = args.screenshot
        if section.split('-')[0] not in SECTIONS + ('registro',):
            ap.error(f'section: one of {", ".join(SECTIONS)}')
        shot = (section, os.path.abspath(out))
        if core.WIN:
            import ctypes
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(2)
            except Exception:
                pass

    def start(page: ft.Page):
        app = App(page, shot)
        page.update()
        if shot:
            if args.theme:
                page.theme_mode = ft.ThemeMode.DARK if args.theme == 'dark' else ft.ThemeMode.LIGHT
            if args.size:
                w, h = (int(x) for x in args.size.lower().split('x'))
                page.window.width, page.window.height = w, h
            page.title = f'3ds-nx screenshot {os.getpid()}'
            fit_screen(page)
            app.on_resize(None)
            page.update()

            def capture():
                time.sleep(2.5)
                if args.scroll:
                    app.scroller.scroll_to(offset=args.scroll, duration=0)
                time.sleep(2.0)
                code = 0
                for attempt in range(6):
                    try:
                        grab_window(page.title, shot[1])
                        print(f'saved {shot[1]}', flush=True)
                        code = 0
                        break
                    except Exception as e:  # (the window not shown yet: an empty picture)
                        print(f'screenshot failed: {e}', flush=True)
                        code = 1
                        time.sleep(1.5)
                try:
                    page.window.destroy()
                except Exception:
                    pass
                time.sleep(0.5)
                os._exit(code)
            threading.Thread(target=capture, daemon=True).start()
    started = []

    def guarded(page):
        started.append(page)
        start(page)
    try:
        ft.app(target=guarded)
    except Exception as e:  # Flet's window couldn't open (its desktop client missing or failing): the classic window instead
        if shot or started:
            raise
        print(f'flet: {e}; opening the classic window', file=sys.stderr)
        open_classic_window()
    return 0


if __name__ == '__main__':
    sys.exit(main())
