#!/usr/bin/env python3
"""3ds-nx: the build window in Material Design 3 (Flet). The same work as the classic window (gui.py, Tkinter), which stays as the
fallback: the requirement checks with their fixes, building a port of your own 3DS game (its update, DLC and a mod too), sending it to
the console (the SD card in this PC, FTP, or Toronja Transfer), and sharing a game's compiled shaders between your consoles.

    python tools/switch/gui_material.py                      the window (3ds-nx.bat starts it)
    python tools/switch/gui_material.py --dry-run [opts]     print the build's command lines from the saved settings, build nothing
    python tools/switch/gui_material.py --screenshot <section> <out.png> [--lang en|es]
                                                             open at a section with example state, save the window as a PNG, exit
                                                             (sections: inicio juego consola texturas shaders ajustes ayuda)

English by default; Spanish is chosen in Settings (Language / Idioma), and the window changes language right away.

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
SECTIONS = ('inicio', 'juego', 'consola', 'layouts', 'texturas', 'shaders', 'ajustes', 'ayuda')
LY_K = 0.625  # the Layouts editor's picture: 1280x720 at this scale
LY_W, LY_H = 800, 450
LY_TOP, LY_BOTTOM = '#3B82F6', '#F59E0B'

# ---------------------------------------------------------------- every word the window shows, in English and in Spanish
STRINGS = {'en': {
    'app_title': '3ds-nx',
    'app_tagline': 'Your 3DS games, as homebrew for Switch and Switch 2',
    'nav_inicio': 'Home', 'nav_juego': 'Game', 'nav_consola': 'Console', 'nav_shaders': 'Shaders', 'nav_ajustes': 'Settings',
    'nav_ayuda': 'Help',
    'theme_toggle': 'Change theme (system, light, dark)',
    # status panel
    'idle': 'Ready to start.',
    'idle_detail': 'Check the requirements, choose your game and build it.',
    'cancel': 'Cancel', 'cancelling': 'Cancelling…',
    'log_show': 'Show log', 'log_hide': 'Hide log', 'log_clear': 'Clear the log', 'log_copy': 'Copy the log',
    'log_copied': 'Log copied.',
    'done': 'Done.', 'done_took': 'Took {took}.', 'failed': 'Could not finish: {what}.', 'failed_detail': 'See the log for what happened.',
    'cancelled': 'Cancelled.', 'cancelled_detail': '"{what}" was stopped.',
    'busy': 'Wait for the running task to finish (or cancel it).',
    'step_error': '*** {what}: ended with an error ({code})',
    # home / requirements
    'home_welcome': 'Welcome to 3ds-nx',
    'home_intro': ('Turns your own 3DS dumps into native Switch homebrew (NRO) by static recompilation. '
                   'Three steps: check what is needed here, build your game and send it to the console.'),
    'home_go_game': 'Build a game', 'home_go_console': 'Send to the console',
    'req_title': 'Requirements', 'req_sub': 'Optional items are only needed for what their row says.',
    'req_recheck': 'Check again', 'req_devkitpro': 'devkitPro in',
    'req_all_ok': 'Everything needed to build is installed.',
    'req_missing': 'Something required is missing: use the button on its row, then "Check again".',
    'req_for': 'for {use}', 'req_optional': 'Optional',
    'req_dump_note': 'The dump can be encrypted if you have boot9.bin and seeddb.bin from your 3DS (Settings); if not, decrypt it first with GodMode9.',
    'req_decrypt_page': 'Dump decryptor',
    'req_ok_count': '{ok} of {n} ready',
    'ounce_confirm_title': 'Install ounce-devkit',
    'ounce_confirm': ('This downloads and runs the ounce-devkit installer (github.com/ouncebrew/ounce-devkit): it adds its package '
                      'repository and signing key to devkitPro\'s pacman, and installs libounce, ouncevk and libkaihen.\n\nContinue?'),
    'continue': 'Continue', 'close': 'Close', 'ok': 'OK',
    'need_dkp_first': 'Install devkitPro first: its installer brings the console for the packages.',
    'sysarc_pick': 'The 0004009b folder GodMode9 copied from your 3DS (or Azahar\'s user folder)',
    'sysarc_task': 'System files', 'installing': 'Installing {what}',
    # game
    'game_title': 'Build a game', 'game_sub': 'Your own dump, or a game already extracted in games/<name>.',
    'game_card': 'Your game', 'game_card_sub': 'Its name and icon come from the dump itself.',
    'game_pick_dump': 'Choose dump…', 'game_pick_folder': 'Choose extracted folder…',
    'game_none': 'No game chosen', 'game_none_hint': 'A .3ds, .cci, .cia, .cxi or .app of your own, or a games/<name> folder.',
    'game_reading': 'Reading the game…',
    'game_short': 'Short name', 'game_short_hint': 'lowercase, digits or _',
    'game_kind_dump': 'Dump', 'game_kind_folder': 'Extracted folder', 'game_encrypted': 'Encrypted', 'game_extracted': 'Already extracted',
    'extras_title': 'Update, DLC and mods',
    'extras_folder_note': ('To add an update, DLC or mods that are built in, choose the game\'s dump (it is extracted again with '
                           'them). With an extracted folder only what goes to the card (texture packs) can be added.'),
    'extra_update': 'Update', 'extra_dlc': 'DLC', 'extra_mod': 'Mods',
    'extra_found': 'Found in the same folder', 'extra_found_dlc': 'Found in the same folder',
    'extra_none_update': 'None in the game\'s folder', 'extra_none_dlc': 'None in the game\'s folder',
    'extra_pick': 'Choose…', 'extra_remove': 'Remove',
    'mod_none': ('No mods. A folder, .zip, .7z or .rar: a Luma one (luma/titles/<title id>/: romfs, code.ips/.bps, exheader), which is '
                 'built into the port, or a texture pack (load/textures/<title id>/), which is copied to the card at the end.'),
    'mod_some': '{n} mod(s), in list order (each one on top of the one before)',
    'mod_zip': 'Archive…', 'mod_folder': 'Folder…',
    'mod_built': 'Built in: {what}', 'mod_card': 'Copied to the card at the end: {what}',
    'mod_built_needs_dump': 'Built in ({what}): needs the game\'s dump, skipped with an extracted folder',
    'mod_reading': 'Reading the mod…', 'mod_bad': 'Can\'t be used: {why}', 'mod_need_game': 'Choose the game first',
    'step_cardmods': 'Prepare the mods for the card',
    'target_title': 'Console', 'target_switch': 'Switch (original)', 'target_switch2': 'Switch 2',
    'target_switch_desc': 'Switch, Switch Lite and OLED: OpenGL or deko3d.',
    'target_switch2_desc': 'Needs ounce-devkit (Home). The NRO is named <name>-switch2.nro; the Switch 2 uses OpenGL.',
    'renderer_title': 'Renderer',
    'renderer_both': 'Both (recommended): choose at start',
    'renderer_both_desc': 'Builds both. Before the game, a screen lets you switch between them.',
    'renderer_both_short': 'Both',
    'renderer_dk': 'deko3d (the best choice)',
    'renderer_dk_desc': 'The fastest, and the best choice for every game.',
    'renderer_gl': 'OpenGL',
    'renderer_gl_desc': "Slower: for a game that has problems or won't start with deko3d.",
    'start_title': 'Start screen',
    'start_banner': 'The 3D banner',
    'start_icon': "The game's icon",
    'start_desc': ("What the screen before the game shows, as a 3DS's HOME Menu: the game's 3D banner, moving, or its icon on a plate of "
                   "glass. The banner's jingle plays with either. Both are on the card: the game's menu (Advanced) changes it later."),
    'renderer_s2_note': 'On Switch 2 the game uses OpenGL: deko3d is for the original Switch only.',
    'shaders_title': 'Shaders',
    'shaders_switch': 'Compile shaders on this PC (recommended)',
    'shaders_desc': ('The first time for a game takes several minutes; after that only what changed is compiled. Even so, the first play '
                     'may compile a few on the console (short stutters, once).'),
    'shaders_gl_note': 'deko3d only: OpenGL compiles its shaders on the console.',
    'adv_title': 'Advanced', 'adv_sub': 'Threads, generated code, optimization, title, icon and work folder',
    'adv_jobs': 'Build threads: {n}', 'adv_gen': 'Generated C code', 'adv_gen_auto': 'Automatic (gen_mixed)',
    'adv_opt': 'Optimization', 'adv_title_f': 'Title in the Homebrew Menu', 'adv_title_hint': 'the game\'s own if left empty',
    'adv_icon': 'Icon (JPEG or PNG, fitted to 256×256)', 'adv_icon_hint': 'the game\'s own if left empty',
    'adv_work': 'Work folder', 'adv_work_hint': 'build_switch/ (or THREEDS_NX_WORK) if left empty: a short path',
    'adv_no_gen': 'Don\'t recompile to C', 'adv_no_gen_desc': 'uses the existing C even if the entries change (--no-gen)',
    'adv_entries': 'Find entries again', 'adv_entries_desc': 'find_entries.py and cro_entries.py before building',
    'adv_reextract': 'Extract the dump again', 'adv_reextract_desc': 'even if games/<name> already has code.bin',
    'build': 'Build', 'build_cmd': 'Show command', 'build_cmd_title': 'What will run',
    'build_need_game': 'Choose your game first.', 'build_bad_name': 'Enter a short name: lowercase, digits or _ (for example mygame).',
    'build_need_dkp': 'devkitPro is missing: check it in Home.',
    'build_what': 'Build {name}',
    'learn_btn': 'Crashed on the console?',
    'learn_task': 'Missing code from the console',
    'learn_step': 'Reading the console\'s notes',
    'learn_title': 'When a game closes by itself',
    'learn_text': ('A game can reach code the translation did not find. It then closes, and writes that address to the SD card '
                   '(3ds-nx/saves/<title ID>/missing_functions.txt).\n\nThis button reads that list through the connection chosen '
                   'in Console (the card in this PC, FTP or Toronja Transfer) and adds it to the game. Then press Build: only what '
                   'changed is compiled, so it takes a few minutes, and send the port again. Your save is kept.\n\n'
                   'With the card in this PC, Build reads the list by itself.'),
    'learn_go': 'Read from the console',
    'learn_new': '{n} new addresses added. Press Build, then send the port again.',
    'learn_known': 'Nothing new: every address the console noted is already in the game. If it still closes, build with Advanced > Log on Detailed in the in-game menu and report it with the log.',
    'learn_none': 'The console has noted no missing code for this game. If it closed, the cause is another: see its log (3ds-nx/saves/<title ID>/log.txt).',
    'learn_auto': 'the console noted missing code: {n} new addresses added to this build',
    'q_add': 'Add to queue', 'q_added': '{name} added to the queue', 'q_title': 'Build queue',
    'q_sub': 'Games built one after another, each with the options it had when it was added.',
    'q_start': 'Start queue', 'q_clear': 'Clear finished', 'q_empty': 'Nothing in the queue.',
    'q_parallel': 'At the same time', 'q_parallel_warn': 'More than one at a time is faster on a strong PC; on a modest one it can '
                  'slow everything down, make the PC hard to use meanwhile, or run out of memory. The two builds also share the '
                  'compile threads (Advanced).',
    'q_wait': 'Waiting', 'q_run': 'Building', 'q_ok': 'Done', 'q_fail': 'Failed', 'q_cancel': 'Cancelled',
    'q_status': 'Queue: {done} of {n} finished', 'q_running': 'Building: {names}', 'q_what': 'Build queue ({n})',
    'q_same': '{name} is already in the queue, waiting: replaced with the options it has now',
    'step_extract': 'Extract', 'step_entries': 'Entries', 'step_cro': 'CRO entries', 'step_build': 'Build', 'step_gl': 'OpenGL',
    'step_dk': 'deko3d', 'step_nsp': 'NSP forwarder', 'step_send': 'Send', 'step_export': 'Export', 'step_import': 'Import',
    'q_first': 'first build (the longest)', 'q_again': 'built before (quicker)',
    'build_first': 'First build of this game: everything is made, so it takes the longest (often 20 minutes to over an hour). '
                   'Building it again later is much quicker.',
    'build_missing': 'Missing before building: {what}. Install it in Home, press "Check again", then build.',
    'build_step': 'Step {n} of {total}: {what}', 'build_elapsed': '{t} so far', 'build_eta': 'about {t} left in this step',
    'build_gen_wait': 'no percentage for this step, but it is working',
    'build_again': 'Built before: only what changed is compiled again, so it takes less than the first time.',
    'build_again_tool': 'Built before, but the tool changed since: its part is compiled again (still less than the first time).',
    'phase_gen': 'Recompiling the game to C', 'phase_runtime': 'Building the runtime', 'phase_game': 'Building the game code',
    'phase_link': 'Making the NRO', 'phase_shaders': 'Compiling the shaders', 'phase_ready': 'Preparing the folder for the SD',
    'phase_extract': 'Extracting the dump', 'phase_entries': 'Finding entries',
    'ready_title': 'Ready for the card', 'ready_desc': 'Paste the switch and 3ds-nx folders from here onto the root of the SD, or send them from here.',
    'ready_open': 'Open folder', 'ready_copy': 'Copy to the SD…', 'ready_send': 'Send to the console…', 'ready_nsp': 'NSP forwarder',
    'ready_shaders': '{n} game shaders compiled',
    'nsp_missing': 'The NSP needs: {what}. Get it in Home.',
    'nsp_video_title': 'Video recording', 'nsp_video_text': "Let the console's capture button record video in this game? (Holding it records the last 30 seconds; screenshots work either way.)",
    'nsp_video_yes': 'Allow recording', 'nsp_video_no': "Don't allow",
    'copy_sd_title': 'Copy to the SD card', 'copy_sd_drive': 'Card', 'copy_sd_none': 'No SD cards found: choose a folder.',
    'copy_sd_go': 'Copy', 'pick_folder': 'Choose folder…',
    # console
    'console_title': 'Send to the console', 'console_sub': 'The SD card in this PC, FTP, Toronja Transfer or a local folder.',
    'conn_title': 'Connection', 'conn_sd': 'SD card', 'conn_ftp': 'FTP', 'conn_ttx': 'Toronja Transfer', 'conn_folder': 'Local folder',
    'conn_folder_desc': ('Any folder on this PC: the port goes there with the card\'s folders (switch/3ds-nx/ with the NRO, '
                         '3ds-nx/games/, 3ds-nx/textures/, 3ds-nx/nsp/...), ready to copy onto the card\'s root whenever you like.'),
    'conn_folder_pick': 'Choose folder…', 'conn_folder_none': 'No folder chosen',
    'conn_sd_desc': 'The console\'s card in a reader on this PC: the fastest.',
    'conn_ftp_desc': 'ftpd or sys-ftpd open on the console (port 5000 by default).',
    'conn_ttx_desc': ('The Toronja Transfer app on the console (or a game with "transfer = 1" in switch.txt): the fastest over the network, '
                      'a single TCP stream with CRC.'),
    'conn_drive': 'SD card', 'conn_refresh': 'Look for cards', 'conn_host': 'Console IP', 'conn_port': 'Port',
    'conn_test': 'Test connection', 'conn_testing': 'Testing the connection', 'conn_ok': 'Connected: {what}', 'conn_fail': 'No connection: {why}',
    'conn_no_drives': 'No SD cards connected',
    'conn_ftpd_page': 'ftpd (page)',
    'send_title': 'Send a port', 'send_folder': 'Folder ready for the card', 'send_folder_hint': '<work>/<name>/sd, the one "Build" leaves',
    'send_nsp': 'Include the NSP forwarder if there is one', 'send_go': 'Send port', 'send_what': 'Send {name}',
    'send_need_folder': 'Choose the ready folder (the one "Build" leaves).',
    'send_progress': '{file} · {done} of {total}', 'send_done': '{n} files, {size}: sent to {where}.',
    'send_finish': 'On the console: Homebrew Menu (open a game holding R to run it as an application) or the installed NSP.',
    'gamelog_title': 'The game on the console', 'gamelog_tid': 'Title ID', 'gamelog_read': 'Read the game\'s log',
    'gamelog_desc': 'sdmc:/3ds-nx/saves/<title id>/log.txt, the last 200 lines, into the log.',
    'gamelog_need_tid': 'Enter the title ID (16 hex digits).',
    'sv_title': 'Saves on the console', 'sv_sub': 'Each game has 9 save slots, chosen on the screen before it starts. Back them up, '
    'bring them back, copy one slot into another or delete one.',
    'sv_read': 'Read the saves', 'sv_reading': 'Reading the saves', 'sv_none': 'No game with saves there yet (read them first).',
    'sv_backups': 'Backups on this PC', 'sv_open': 'Open the backups folder', 'sv_pick': 'Choose the backups folder',
    'sv_has': 'Slot {n}: has a save', 'sv_empty': 'Slot {n}: empty', 'sv_choose': 'Choose a slot of a game above.',
    'sv_chosen': '{name}, slot {n}: {state}.', 'sv_state_has': 'has a save', 'sv_state_empty': 'empty',
    'sv_backup': 'Back up', 'sv_restore': 'Restore…', 'sv_copy_to': 'Copy to slot', 'sv_copy': 'Copy', 'sv_delete': 'Delete',
    'sv_backed': 'Backed up in {path}', 'sv_nothing': 'That slot has no save.',
    'sv_restore_pick': 'Choose a backup folder (one with savedata/ or extdata/)', 'sv_no_save_in': 'That folder holds no save.',
    'sv_other_game': 'This backup is of another game ({game}, {tid}). Restore it anyway?',
    'sv_replace_title': 'Replace slot {n}?', 'sv_replace_text': '{name}\'s slot {n} has a save. It is backed up on this PC first ({folder}), '
    'then replaced.', 'sv_delete_title': 'Delete slot {n}?',
    'sv_delete_text': '{name}\'s slot {n} is deleted on the console. It is backed up on this PC first ({folder}).',
    'sv_restored': 'Restored into slot {n}.', 'sv_copied': 'Slot {a} copied into slot {b}.', 'sv_deleted': 'Slot {n} deleted.',
    'sv_kept': 'The slot\'s old save is in {path}', 'sv_same': 'Choose another slot to copy into.',
    'sv_closed': 'Close the game on the console first: a game that is running writes its save again.',
    # shaders
    'sh_title': 'Shaders', 'sh_sub': 'Share them between your consoles: what one compiled, the other doesn\'t have to compile.',
    'sh_note': ('Only between your own consoles: the vertex shaders are translations of the game\'s own code. '
                'Everyone makes their own with their copy of the game.'),
    'sh_export_title': 'Export from a console', 'sh_export_desc': 'A game\'s shaders (from its /3ds-nx/cache/<title id> folder) into a .3dsnx-shaders file.',
    'sh_game': 'Game', 'sh_tid': 'Title ID', 'sh_scan': 'Look on the console', 'sh_scan_found': '{n} games with shaders on the console.',
    'sh_scan_none': 'The console has no shaders for any game yet.',
    'sh_export': 'Export…', 'sh_import_title': 'Import to a console',
    'sh_import_desc': 'A .3dsnx-shaders file, added to what the game already has (close the game first).',
    'sh_file': '.3dsnx-shaders file', 'sh_import': 'Import', 'sh_need_file': 'Choose the .3dsnx-shaders file.',
    'sh_sync_title': 'Compile the new shaders (deko3d)',
    'sh_sync_desc': ('The ones the game asked for on the console and didn\'t have yet: they are fetched, compiled here and sent back. '
                     'The next time you open the game it uses them. By SD card or FTP.'),
    'sh_sync': 'Compile the new ones', 'sh_sync_ttx': 'Not with Toronja Transfer: choose SD card or FTP.',
    'sh_unknown': 'Unknown game',
    'sh_deko_only': ('deko3d only, and only between Switch 1 consoles: Switch 2 ports have no deko3d renderer, and these shaders are '
                     'compiled for the Switch 1\'s GPU. OpenGL keeps its own cache, which is not shared.'),
    'sh_count': '{n} shaders', 'sh_file_info': 'For {game} ({tid}): {n} shaders.',
    'sh_file_bad': 'This is not a shader file from 3ds-nx: {err}', 'sh_target': 'Add them to',
    'sh_target_note': 'Another region of the same game can take them too: pick it here.',
    # your own screen layouts
    'nav_layouts': 'Layouts',
    'ly_title': 'Screen layouts', 'ly_sub': 'Where the two screens go on the console: make your own, beside the five every game has.',
    'ly_mine': 'Your layouts', 'ly_mine_desc': 'The ticked ones go with the games you build and send.',
    'ly_none': 'None yet. Make one: it starts with both screens side by side.',
    'ly_new': 'New layout', 'ly_copy': 'Copy this one', 'ly_delete': 'Delete this layout',
    'ly_send_tip': 'Goes with the games', 'ly_counts': '{top} top, {bottom} bottom',
    'ly_base': 'Always there, before yours: {names}.',
    'ly_full': 'A game takes {n} of your layouts at most: the first {n} ticked go.',
    'ly_edit': 'Editor', 'ly_edit_desc': 'Drag a screen to move it; drag its corner to change its size. Edges catch on each other and on the middle.',
    'ly_name': 'Name (shown in the game\'s menu)', 'ly_top': 'Top screen', 'ly_bottom': 'Bottom screen',
    'ly_canvas_note': 'The picture is 1280×720, the same on a Switch and a Switch 2.',
    'ly_add_top': 'Add top screen', 'ly_add_bottom': 'Add bottom screen', 'ly_remove': 'Remove screen', 'ly_front': 'Bring to front',
    'ly_row': 'In a row', 'ly_column': 'In a column', 'ly_grid': 'In a grid', 'ly_center_h': 'Centre across', 'ly_center_v': 'Centre down',
    'ly_largest': 'As large as fits', 'ly_keep': 'Keep proportion', 'ly_w': 'Width', 'ly_h': 'Height', 'ly_resize': 'Drag to change the size',
    'ly_pick': 'Click a screen', 'ly_no_screens': 'No screens: add one above.',
    'ly_opacity': 'Opacity', 'ly_opacity_tip': 'Less than 100%: the screens behind this one show through it. Bring it to the front to put it over another.',
    'ly_many': ('Three screens or more: fine with the GPU renderer. The software renderer draws each one on the CPU, '
                'so a game that is already slow there can lose a little speed. Touch works on every bottom screen shown.'),
    'ly_max_screens': 'A layout takes {n} screens at most.',
    'ly_send_title': 'Games already on the console',
    'ly_send_desc': 'Your ticked layouts into every game the console has, with no build: they are there at the game\'s next start.',
    'ly_send': 'Send layouts', 'ly_send_task': 'Sending layouts', 'ly_send_none': 'None of your games are on that console or card.',
    'ly_send_done': '{m} layouts sent to {n} games.',
    'ly_game_title': 'Your screen layouts', 'ly_game_desc': 'The ones that go with this build, after the five every game has.',
    'ly_game_edit': 'Edit layouts', 'ly_game_none': 'You have made none: the game has its five. Make your own in Layouts.',
    # texture packs
    'nav_texturas': 'Textures',
    'tx_title': 'Texture mods', 'tx_sub': 'Citra or Azahar texture packs: sent once, then turned on or off without building again.',
    'tx_note': ('The packs you send are kept in the card\'s 3ds-nx-mods folder. Turning one on moves it to '
                '3ds-nx/textures/<title id>, where the game reads it; one active pack per game (turning on another sends the previous one back '
                'to 3ds-nx-mods). They show with the OpenGL (GPU) renderer. Close the game before changing them.'),
    'tx_add_title': 'Add a pack', 'tx_add_desc': 'A .zip, .7z or .rar, or its already unpacked folder.',
    'tx_pick_file': 'Archive…', 'tx_pick_dir': 'Folder…', 'tx_pick_title': 'Choose the texture pack',
    'tx_none': 'No pack chosen.', 'tx_reading': 'Checking the mod…',
    'tx_found': 'It is for: {name}', 'tx_found_many': 'It has textures for several games: choose the one you want.',
    'tx_ask_game': 'It doesn\'t say which game it is for: choose the game you want it on.',
    'tx_game': 'Game', 'tx_tid': 'Title ID', 'tx_name': 'Pack name', 'tx_count': '{n} textures',
    'tx_no_textures': 'This mod has no textures.',
    'tx_code_title': 'This mod changes the game\'s code or data',
    'tx_code': ('That part (code.bin/.ips/.bps, exheader or romfs) can\'t be applied from here: it has to go in when the port is made, because '
                'the game\'s code is already recompiled. Add it to the build and build the game again.'),
    'tx_code_also': 'Its textures can still be sent from here.',
    'tx_add_build': 'Add to the build', 'tx_added_build': 'Added to the mods in "Build a game".',
    'tx_added_other': 'Added to the mods in "Build a game"; choose the game {tid} there before building.',
    'tx_activate_after': 'Turn it on when done',
    'tx_send': 'Send to the console', 'tx_need_pack': 'Choose a pack with textures first.', 'tx_need_tid': 'Choose the game (or enter its title ID).',
    'tx_console_title': 'On the console', 'tx_console_desc': 'The stored packs and the active one for each game.',
    'tx_read': 'Read the console', 'tx_empty': 'No packs on the console yet.', 'tx_not_read': 'Press "Read the console" to see its packs.',
    'tx_active': 'Active', 'tx_by_hand': 'put there by hand', 'tx_on': 'Turn on', 'tx_off': 'Turn off', 'tx_delete': 'Delete',
    'tx_delete_title': 'Delete the pack', 'tx_delete_q': 'Delete "{name}" from the console? This can\'t be undone.',
    'tx_ttx_slow': 'With Toronja Transfer, turning a pack on or off copies it through this PC (slower than with SD or FTP).',
    'step_tx_send': 'Send the pack', 'step_tx_on': 'Turn the pack on', 'step_tx_off': 'Turn the pack off', 'step_tx_read': 'Read the console',
    'step_tx_delete': 'Delete the pack',
    # settings
    'set_title': 'Settings', 'set_sub': 'Paths, appearance, language and the default choices.',
    'set_paths': 'Paths', 'set_dkp': 'devkitPro', 'set_games': 'Games folder', 'set_keys': 'Your console\'s prod.keys (for the NSP)',
    'set_3ds_keys': 'Your 3DS\'s keys (boot9.bin, seeddb.bin) for encrypted dumps', 'set_hbp': 'hacBrewPack', 'set_hbl': 'nx-hbloader',
    'set_work': 'Work folder', 'set_keys_note': 'The keys stay where they are: only hacBrewPack and the decryptor read them.',
    'set_look': 'Appearance', 'set_theme': 'Theme', 'theme_system': 'System', 'theme_light': 'Light', 'theme_dark': 'Dark',
    'set_lang': 'Language / Idioma', 'set_lang_desc': 'The window\'s language. It changes right away.',
    'set_defaults': 'Defaults', 'set_classic': 'Open the classic window', 'set_classic_desc': 'The previous window (Tkinter), with the same settings.',
    'set_saved': 'Changes are saved by themselves in ~/.3ds-nx/gui.json.',
    # help
    'help_title': 'Help', 'help_sub': 'A short guide and about.',
    'help_steps_title': 'How to use it',
    'help_steps': [
        ('Requirements', 'In Home, install whatever has a ✕ (devkitPro and its Switch packages). Optional items are only needed for what they say.'),
        ('Your game', 'In Game, choose your dump (.3ds, .cci, .cia, .cxi, .app). If its update or DLC are in the same folder, they are found by themselves.'),
        ('Build', 'Choose the console and renderer and press "Build". The first time takes a while: the game is translated to C and built in full.'),
        ('To the console', 'Copy the ready folder to the SD, or send it by FTP or Toronja Transfer from Console. Open it in the Homebrew Menu.'),
    ],
    'help_faq_title': 'Questions',
    'help_faq': [
        ('Which renderer should I choose?', 'Both: the game starts with deko3d, the fastest and the best choice; OpenGL is there for a game that has problems or does not start with deko3d.'),
        ('Why does it stutter the first time?', 'A shader the game\'s files don\'t show is compiled on the console the first time it appears; then it is kept.'),
        ('Does the game stop at the start?', 'It may be missing the 3DS system files (font, Mii): import them in Home.'),
        ('Does the game close by itself later on?', 'It may have reached code the translation did not find. In Game, press "Crashed on the console?", then Build and send it again.'),
        ('Are my keys or games uploaded anywhere?', 'No. Everything stays on this PC and your console.'),
    ],
    'help_about_title': 'About',
    'help_about': ('3ds-nx turns your own 3DS games into native Switch homebrew by static recompilation. It includes no games '
                   'and no keys: everything it builds comes from your dumps.'),
    'help_classic': 'Classic window',
    # dialogs
    'pick_dump_title': 'Choose your 3DS dump', 'pick_folder_title': 'Choose the extracted game\'s folder (games/<name>)',
    'save_shaders_title': 'Save the shaders', 'pick_shaders_title': 'Choose the shaders file',
}, 'es': {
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
    'sysarc_task': 'Archivos de sistema', 'installing': 'Instalando {what}',
    # game
    'game_title': 'Compilar un juego', 'game_sub': 'Tu propio dump, o un juego ya extraído en games/<nombre>.',
    'game_card': 'Tu juego', 'game_card_sub': 'Su nombre e ícono salen del propio dump.',
    'game_pick_dump': 'Elegir dump…', 'game_pick_folder': 'Elegir carpeta extraída…',
    'game_none': 'Ningún juego elegido', 'game_none_hint': 'Un .3ds, .cci, .cia, .cxi o .app tuyo, o una carpeta games/<nombre>.',
    'game_reading': 'Leyendo el juego…',
    'game_short': 'Nombre corto', 'game_short_hint': 'minúsculas, números o _',
    'game_kind_dump': 'Dump', 'game_kind_folder': 'Carpeta extraída', 'game_encrypted': 'Cifrado', 'game_extracted': 'Ya extraído',
    'extras_title': 'Actualización, DLC y mods',
    'extras_folder_note': ('Para añadir actualización, DLC o mods que se compilan dentro, elige el dump del juego (se extrae de nuevo con '
                           'ellos). Con una carpeta ya extraída solo se añaden los que van a la tarjeta (texture packs).'),
    'extra_update': 'Actualización', 'extra_dlc': 'DLC', 'extra_mod': 'Mods',
    'extra_found': 'Encontrada en la misma carpeta', 'extra_found_dlc': 'Encontrado en la misma carpeta',
    'extra_none_update': 'No hay una en la carpeta del juego', 'extra_none_dlc': 'No hay en la carpeta del juego',
    'extra_pick': 'Elegir…', 'extra_remove': 'Quitar',
    'mod_none': ('Sin mods. Una carpeta, .zip, .7z o .rar: de Luma (luma/titles/<title id>/: romfs, code.ips/.bps, exheader), que se '
                 'compila dentro del port, o un texture pack (load/textures/<title id>/), que se copia a la tarjeta al final.'),
    'mod_some': '{n} mod(s), en el orden de la lista (cada uno sobre el anterior)',
    'mod_zip': 'Archivo…', 'mod_folder': 'Carpeta…',
    'mod_built': 'Se compila dentro: {what}', 'mod_card': 'Se copia al final a la tarjeta: {what}',
    'mod_built_needs_dump': 'Se compila dentro ({what}): necesita el dump del juego, se omite con una carpeta extraída',
    'mod_reading': 'Leyendo el mod…', 'mod_bad': 'No se puede usar: {why}', 'mod_need_game': 'Elige primero el juego',
    'step_cardmods': 'Preparar los mods para la tarjeta',
    'target_title': 'Consola', 'target_switch': 'Switch (original)', 'target_switch2': 'Switch 2',
    'target_switch_desc': 'Switch, Switch Lite y OLED: OpenGL o deko3d.',
    'target_switch2_desc': 'Necesita ounce-devkit (Inicio). El NRO queda como <nombre>-switch2.nro; en Switch 2 se usa OpenGL.',
    'renderer_title': 'Renderizador',
    'renderer_both': 'Ambos (recomendado): elige al iniciar',
    'renderer_both_desc': 'Compila los dos. Antes del juego, una pantalla deja cambiar entre ellos.',
    'renderer_both_short': 'Ambos',
    'renderer_dk': 'deko3d (la mejor opción)',
    'renderer_dk_desc': 'El más rápido, y la mejor opción para todos los juegos.',
    'renderer_gl': 'OpenGL',
    'renderer_gl_desc': 'Más lento: para un juego que tenga problemas o no arranque con deko3d.',
    'start_title': 'Pantalla de inicio',
    'start_banner': 'El banner 3D',
    'start_icon': 'El ícono del juego',
    'start_desc': ('Lo que muestra la pantalla antes del juego, como el menú HOME de un 3DS: el banner 3D del juego, en movimiento, o su '
                   'ícono sobre una placa de vidrio. El audio del banner suena con cualquiera. Ambos van en la tarjeta: el menú del juego '
                   '(Avanzado) lo cambia después.'),
    'renderer_s2_note': 'En Switch 2 el juego usa OpenGL: deko3d es solo para la Switch original.',
    'shaders_title': 'Shaders',
    'shaders_switch': 'Compilar shaders en esta PC (recomendado)',
    'shaders_desc': ('La primera vez para un juego tarda varios minutos; luego solo se compila lo que cambió. Aun así, la primera partida '
                     'puede compilar unos pocos en la consola (tirones cortos, una sola vez).'),
    'shaders_gl_note': 'Solo con deko3d: OpenGL compila sus shaders en la consola.',
    'adv_title': 'Avanzado', 'adv_sub': 'Hilos, código generado, optimización, título, ícono y carpeta de trabajo',
    'adv_jobs': 'Hilos de compilación: {n}', 'adv_gen': 'Código C generado', 'adv_gen_auto': 'Automático (gen_mixed)',
    'adv_opt': 'Optimización', 'adv_title_f': 'Título en el Homebrew Menu', 'adv_title_hint': 'el del juego si lo dejas vacío',
    'adv_icon': 'Ícono (JPEG o PNG, se ajusta a 256×256)', 'adv_icon_hint': 'el del juego si lo dejas vacío',
    'adv_work': 'Carpeta de trabajo', 'adv_work_hint': 'build_switch/ (o THREEDS_NX_WORK) si la dejas vacía: una ruta corta',
    'adv_no_gen': 'No recompilar a C', 'adv_no_gen_desc': 'usa el C que ya hay aunque cambien las entradas (--no-gen)',
    'adv_entries': 'Buscar entradas otra vez', 'adv_entries_desc': 'find_entries.py y cro_entries.py antes de compilar',
    'adv_reextract': 'Extraer el dump otra vez', 'adv_reextract_desc': 'aunque games/<nombre> ya tenga code.bin',
    'build': 'Compilar', 'build_cmd': 'Ver comando', 'build_cmd_title': 'Lo que se va a ejecutar',
    'build_need_game': 'Elige tu juego primero.', 'build_bad_name': 'Pon un nombre corto: minúsculas, números o _ (por ejemplo mijuego).',
    'build_need_dkp': 'Falta devkitPro: revísalo en Inicio.',
    'build_what': 'Compilar {name}',
    'learn_btn': '¿Se cerró en la consola?',
    'learn_task': 'Código faltante de la consola',
    'learn_step': 'Leyendo lo que anotó la consola',
    'learn_title': 'Cuando un juego se cierra solo',
    'learn_text': ('Un juego puede llegar a código que la traducción no encontró. Entonces se cierra y anota esa dirección en la SD '
                   '(3ds-nx/saves/<title ID>/missing_functions.txt).\n\nEste botón lee esa lista por la conexión elegida en Consola '
                   '(la tarjeta en esta PC, FTP o Toronja Transfer) y la agrega al juego. Luego pulsa Compilar: solo se compila lo que '
                   'cambió, así que tarda unos minutos, y envía el port de nuevo. Tu partida se conserva.\n\n'
                   'Con la tarjeta en esta PC, Compilar lee la lista por sí solo.'),
    'learn_go': 'Leer de la consola',
    'learn_new': 'Se agregaron {n} direcciones nuevas. Pulsa Compilar y envía el port de nuevo.',
    'learn_known': 'Nada nuevo: todo lo que anotó la consola ya está en el juego. Si se sigue cerrando, pon Avanzadas > Log en Detallado en el menú del juego y repórtalo con el log.',
    'learn_none': 'La consola no ha anotado código faltante para este juego. Si se cerró, la causa es otra: revisa su log (3ds-nx/saves/<title ID>/log.txt).',
    'learn_auto': 'la consola anotó código faltante: {n} direcciones nuevas agregadas a esta compilación',
    'q_add': 'Agregar a la cola', 'q_added': '{name} se agregó a la cola', 'q_title': 'Cola de compilación',
    'q_sub': 'Juegos compilados uno tras otro, cada uno con las opciones que tenía al agregarlo.',
    'q_start': 'Iniciar cola', 'q_clear': 'Quitar terminados', 'q_empty': 'No hay nada en la cola.',
    'q_parallel': 'Al mismo tiempo', 'q_parallel_warn': 'Más de uno a la vez es más rápido en una PC potente; en una modesta puede '
                  'hacer todo más lento, dejar la PC difícil de usar mientras tanto o quedarse sin memoria. Las compilaciones además '
                  'se reparten los hilos de compilación (Avanzado).',
    'q_wait': 'En espera', 'q_run': 'Compilando', 'q_ok': 'Listo', 'q_fail': 'Falló', 'q_cancel': 'Cancelado',
    'q_status': 'Cola: {done} de {n} terminados', 'q_running': 'Compilando: {names}', 'q_what': 'Cola de compilación ({n})',
    'q_same': '{name} ya estaba en la cola esperando: se reemplazó con sus opciones actuales',
    'step_extract': 'Extraer', 'step_entries': 'Entradas', 'step_cro': 'Entradas CRO', 'step_build': 'Compilar', 'step_gl': 'OpenGL',
    'step_dk': 'deko3d', 'step_nsp': 'Forwarder NSP', 'step_send': 'Enviar', 'step_export': 'Exportar', 'step_import': 'Importar',
    'q_first': 'primera compilación (la más larga)', 'q_again': 'ya compilado antes (más rápido)',
    'build_first': 'Primera compilación de este juego: se hace todo, así que es la que más tarda (a menudo de 20 minutos a más de una hora). '
                   'Volver a compilarlo después es mucho más rápido.',
    'build_missing': 'Falta antes de compilar: {what}. Instálalo en Inicio, pulsa «Volver a revisar» y compila.',
    'build_step': 'Paso {n} de {total}: {what}', 'build_elapsed': 'llevas {t}', 'build_eta': 'faltan unos {t} en este paso',
    'build_gen_wait': 'este paso no muestra porcentaje, pero está trabajando',
    'build_again': 'Ya se había compilado: solo se vuelve a compilar lo que cambió, así que tarda menos que la primera vez.',
    'build_again_tool': 'Ya se había compilado, pero la herramienta cambió desde entonces: su parte se compila de nuevo (aun así, menos que la primera vez).',
    'phase_gen': 'Recompilando el juego a C', 'phase_runtime': 'Compilando el runtime', 'phase_game': 'Compilando el código del juego',
    'phase_link': 'Creando el NRO', 'phase_shaders': 'Compilando los shaders', 'phase_ready': 'Preparando la carpeta para la SD',
    'phase_extract': 'Extrayendo el dump', 'phase_entries': 'Buscando entradas',
    'ready_title': 'Listo para la tarjeta', 'ready_desc': 'Pega las carpetas switch y 3ds-nx de aquí en la raíz de la SD, o envíalas desde aquí.',
    'ready_open': 'Abrir carpeta', 'ready_copy': 'Copiar a la SD…', 'ready_send': 'Enviar a la consola…', 'ready_nsp': 'Forwarder NSP',
    'ready_shaders': '{n} shaders del juego compilados',
    'nsp_missing': 'Para el NSP falta: {what}. Consíguelo en Inicio.',
    'nsp_video_title': 'Grabación de video', 'nsp_video_text': '¿Permitir que el botón de captura de la consola grabe video en este juego? (Mantenerlo presionado graba los últimos 30 segundos; las capturas de pantalla funcionan de todos modos.)',
    'nsp_video_yes': 'Permitir grabar', 'nsp_video_no': 'No permitir',
    'copy_sd_title': 'Copiar a la tarjeta SD', 'copy_sd_drive': 'Tarjeta', 'copy_sd_none': 'No veo tarjetas SD: elige una carpeta.',
    'copy_sd_go': 'Copiar', 'pick_folder': 'Elegir carpeta…',
    # console
    'console_title': 'Enviar a la consola', 'console_sub': 'La tarjeta SD en esta PC, FTP, Toronja Transfer o una carpeta local.',
    'conn_title': 'Conexión', 'conn_sd': 'Tarjeta SD', 'conn_ftp': 'FTP', 'conn_ttx': 'Toronja Transfer', 'conn_folder': 'Carpeta local',
    'conn_folder_desc': ('Una carpeta cualquiera de esta PC: el port queda ahí con las carpetas de la tarjeta (switch/3ds-nx/ con el NRO, '
                         '3ds-nx/games/, 3ds-nx/textures/, 3ds-nx/nsp/...), listo para copiar a la raíz de la tarjeta cuando quieras.'),
    'conn_folder_pick': 'Elegir carpeta…', 'conn_folder_none': 'Ninguna carpeta elegida',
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
    'sv_title': 'Partidas en la consola', 'sv_sub': 'Cada juego tiene 9 slots de guardado, que se eligen en la pantalla previa al juego. '
    'Respáldalos, regrésalos, copia un slot a otro o borra uno.',
    'sv_read': 'Leer las partidas', 'sv_reading': 'Leyendo las partidas', 'sv_none': 'Ningún juego con partidas ahí todavía (léelas primero).',
    'sv_backups': 'Respaldos en esta PC', 'sv_open': 'Abrir la carpeta de respaldos', 'sv_pick': 'Elige la carpeta de respaldos',
    'sv_has': 'Slot {n}: tiene partida', 'sv_empty': 'Slot {n}: vacío', 'sv_choose': 'Elige un slot de un juego de arriba.',
    'sv_chosen': '{name}, slot {n}: {state}.', 'sv_state_has': 'tiene partida', 'sv_state_empty': 'vacío',
    'sv_backup': 'Respaldar', 'sv_restore': 'Restaurar…', 'sv_copy_to': 'Copiar al slot', 'sv_copy': 'Copiar', 'sv_delete': 'Borrar',
    'sv_backed': 'Respaldado en {path}', 'sv_nothing': 'Ese slot no tiene partida.',
    'sv_restore_pick': 'Elige una carpeta de respaldo (con savedata/ o extdata/)', 'sv_no_save_in': 'Esa carpeta no tiene partida.',
    'sv_other_game': 'Este respaldo es de otro juego ({game}, {tid}). ¿Restaurarlo de todos modos?',
    'sv_replace_title': '¿Reemplazar el slot {n}?', 'sv_replace_text': 'El slot {n} de {name} tiene partida. Primero se respalda en esta PC '
    '({folder}) y luego se reemplaza.', 'sv_delete_title': '¿Borrar el slot {n}?',
    'sv_delete_text': 'Se borra el slot {n} de {name} en la consola. Primero se respalda en esta PC ({folder}).',
    'sv_restored': 'Restaurado en el slot {n}.', 'sv_copied': 'Slot {a} copiado al slot {b}.', 'sv_deleted': 'Slot {n} borrado.',
    'sv_kept': 'La partida que tenía el slot está en {path}', 'sv_same': 'Elige otro slot para copiar.',
    'sv_closed': 'Cierra el juego en la consola antes: un juego abierto vuelve a escribir su partida.',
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
    'sh_deko_only': ('Solo deko3d, y solo entre consolas Switch 1: los ports de Switch 2 no tienen el renderizador deko3d, y estos shaders '
                     'están compilados para la GPU del Switch 1. OpenGL tiene su propia caché, que no se comparte.'),
    'sh_count': '{n} shaders', 'sh_file_info': 'Para {game} ({tid}): {n} shaders.',
    'sh_file_bad': 'No es un archivo de shaders de 3ds-nx: {err}', 'sh_target': 'Añadirlos a',
    'sh_target_note': 'Otra región del mismo juego también puede usarlos: elígela aquí.',
    # your own screen layouts
    'nav_layouts': 'Layouts',
    'ly_title': 'Layouts de pantallas', 'ly_sub': 'Dónde van las dos pantallas en la consola: crea los tuyos, además de los cinco que trae cada juego.',
    'ly_mine': 'Tus layouts', 'ly_mine_desc': 'Los marcados van con los juegos que generas y envías.',
    'ly_none': 'Aún no hay. Crea uno: empieza con las dos pantallas lado a lado.',
    'ly_new': 'Nuevo layout', 'ly_copy': 'Copiar este', 'ly_delete': 'Borrar este layout',
    'ly_send_tip': 'Va con los juegos', 'ly_counts': '{top} superior, {bottom} inferior',
    'ly_base': 'Siempre están, antes de los tuyos: {names}.',
    'ly_full': 'Un juego admite {n} layouts tuyos como máximo: van los primeros {n} marcados.',
    'ly_edit': 'Editor', 'ly_edit_desc': 'Arrastra una pantalla para moverla; arrastra su esquina para cambiarle el tamaño. Los bordes se pegan entre sí y al centro.',
    'ly_name': 'Nombre (se ve en el menú del juego)', 'ly_top': 'Pantalla superior', 'ly_bottom': 'Pantalla inferior',
    'ly_canvas_note': 'La imagen es de 1280×720, igual en Switch y Switch 2.',
    'ly_add_top': 'Añadir superior', 'ly_add_bottom': 'Añadir inferior', 'ly_remove': 'Quitar pantalla', 'ly_front': 'Traer al frente',
    'ly_row': 'En fila', 'ly_column': 'En columna', 'ly_grid': 'En cuadrícula', 'ly_center_h': 'Centrar a lo ancho', 'ly_center_v': 'Centrar a lo alto',
    'ly_largest': 'Lo más grande que quepa', 'ly_keep': 'Mantener proporción', 'ly_w': 'Ancho', 'ly_h': 'Alto', 'ly_resize': 'Arrastra para cambiar el tamaño',
    'ly_pick': 'Haz clic en una pantalla', 'ly_no_screens': 'Sin pantallas: añade una arriba.',
    'ly_opacity': 'Opacidad', 'ly_opacity_tip': 'Menos de 100%: las pantallas de atrás se ven a través de esta. Tráela al frente para ponerla sobre otra.',
    'ly_many': ('Tres pantallas o más: sin problema con el renderizador por GPU. El de software dibuja cada una con la CPU, '
                'así que un juego que ya va lento ahí puede perder un poco de velocidad. El táctil funciona en cada pantalla inferior mostrada.'),
    'ly_max_screens': 'Un layout admite {n} pantallas como máximo.',
    'ly_send_title': 'Juegos que ya están en la consola',
    'ly_send_desc': 'Tus layouts marcados a cada juego que tenga la consola, sin compilar: aparecen la próxima vez que abras el juego.',
    'ly_send': 'Enviar layouts', 'ly_send_task': 'Enviando layouts', 'ly_send_none': 'Ninguno de tus juegos está en esa consola o tarjeta.',
    'ly_send_done': '{m} layouts enviados a {n} juegos.',
    'ly_game_title': 'Tus layouts de pantallas', 'ly_game_desc': 'Los que van con esta generación, después de los cinco que trae cada juego.',
    'ly_game_edit': 'Editar layouts', 'ly_game_none': 'No has creado ninguno: el juego trae sus cinco. Crea los tuyos en Layouts.',
    # texture packs
    'nav_texturas': 'Texturas',
    'tx_title': 'Mods de texturas', 'tx_sub': 'Packs de texturas de Citra o Azahar: se envían una vez y se activan o desactivan sin volver a compilar.',
    'tx_note': ('Los packs que envías quedan guardados en la carpeta 3ds-nx-mods de la tarjeta. Al activar uno se mueve a '
                '3ds-nx/textures/<title id>, de donde lo lee el juego; un pack activo por juego (al activar otro, el anterior regresa a '
                '3ds-nx-mods). Se ven con el renderizado OpenGL (GPU). Cierra el juego antes de cambiarlos.'),
    'tx_add_title': 'Agregar un pack', 'tx_add_desc': 'Un .zip, .7z o .rar, o su carpeta ya descomprimida.',
    'tx_pick_file': 'Archivo…', 'tx_pick_dir': 'Carpeta…', 'tx_pick_title': 'Elige el pack de texturas',
    'tx_none': 'Ningún pack elegido.', 'tx_reading': 'Revisando el mod…',
    'tx_found': 'Es para: {name}', 'tx_found_many': 'Trae texturas para varios juegos: elige cuál quieres.',
    'tx_ask_game': 'No dice de qué juego es: elige el juego al que se lo quieres poner.',
    'tx_game': 'Juego', 'tx_tid': 'Title ID', 'tx_name': 'Nombre del pack', 'tx_count': '{n} texturas',
    'tx_no_textures': 'Este mod no trae texturas.',
    'tx_code_title': 'Este mod cambia el código o los datos del juego',
    'tx_code': ('Esa parte (code.bin/.ips/.bps, exheader o romfs) no se puede poner desde aquí: tiene que ir al generar el port, porque el '
                'código del juego ya está recompilado. Agrégalo a la compilación y vuelve a compilar el juego.'),
    'tx_code_also': 'Sus texturas sí se pueden enviar desde aquí.',
    'tx_add_build': 'Agregar a la compilación', 'tx_added_build': 'Agregado a los mods de «Compilar un juego».',
    'tx_added_other': 'Agregado a los mods de «Compilar un juego»; elige ahí el juego {tid} antes de compilar.',
    'tx_activate_after': 'Activarlo al terminar',
    'tx_send': 'Enviar a la consola', 'tx_need_pack': 'Elige primero un pack con texturas.', 'tx_need_tid': 'Elige el juego (o escribe su title ID).',
    'tx_console_title': 'En la consola', 'tx_console_desc': 'Los packs guardados y el activo de cada juego.',
    'tx_read': 'Leer la consola', 'tx_empty': 'No hay packs en la consola todavía.', 'tx_not_read': 'Pulsa «Leer la consola» para ver sus packs.',
    'tx_active': 'Activo', 'tx_by_hand': 'puesto a mano', 'tx_on': 'Activar', 'tx_off': 'Desactivar', 'tx_delete': 'Borrar',
    'tx_delete_title': 'Borrar el pack', 'tx_delete_q': '¿Borrar «{name}» de la consola? No se puede deshacer.',
    'tx_ttx_slow': 'Con Toronja Transfer, activar o desactivar copia el pack a través de esta PC (más lento que con SD o FTP).',
    'step_tx_send': 'Enviar el pack', 'step_tx_on': 'Activar el pack', 'step_tx_off': 'Desactivar el pack', 'step_tx_read': 'Leer la consola',
    'step_tx_delete': 'Borrar el pack',
    # settings
    'set_title': 'Ajustes', 'set_sub': 'Rutas, apariencia, idioma y lo que se elige por defecto.',
    'set_paths': 'Rutas', 'set_dkp': 'devkitPro', 'set_games': 'Carpeta de juegos', 'set_keys': 'prod.keys de tu consola (para el NSP)',
    'set_3ds_keys': 'Llaves de tu 3DS (boot9.bin, seeddb.bin) para dumps cifrados', 'set_hbp': 'hacBrewPack', 'set_hbl': 'nx-hbloader',
    'set_work': 'Carpeta de trabajo', 'set_keys_note': 'Las llaves se quedan donde están: solo las leen hacBrewPack y el descifrador.',
    'set_look': 'Apariencia', 'set_theme': 'Tema', 'theme_system': 'Sistema', 'theme_light': 'Claro', 'theme_dark': 'Oscuro',
    'set_lang': 'Language / Idioma', 'set_lang_desc': 'El idioma de la ventana. Cambia en el momento.',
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
        ('¿Qué renderizador elijo?', 'Ambos: el juego arranca con deko3d, el más rápido y la mejor opción; OpenGL queda para un juego que tenga problemas o no arranque con deko3d.'),
        ('¿Por qué tironea la primera vez?', 'Un shader que los archivos del juego no muestran se compila en la consola la primera vez que aparece; queda guardado.'),
        ('¿El juego se detiene al empezar?', 'Puede que le falten los archivos de sistema del 3DS (fuente, Mii): impórtalos en Inicio.'),
        ('¿El juego se cierra solo más adelante?', 'Puede haber llegado a código que la traducción no encontró. En Juego pulsa «¿Se cerró en la consola?», luego Compilar y envíalo de nuevo.'),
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
LANGS = (('en', 'English'), ('es', 'Español'))
LANG = 'en'


def set_language(lang):
    """the window's language ('en' or 'es'), for t() and for gui_core's (and texmods') messages"""
    global LANG
    LANG = lang if lang in STRINGS else 'en'
    core.LANG = LANG


def t(key, **kw):
    s = STRINGS.get(LANG, STRINGS['en']).get(key, STRINGS['en'].get(key, key))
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
    def __init__(self, page: ft.Page, shot=None, lang=None):
        self.page = page
        self.shot = shot  # (section, out.png) in --screenshot mode: example state, nothing real is touched
        self.s = core.load_settings()
        set_language(lang or self.s.get('m_lang') or 'en')  # (before any word is shown)
        if shot:
            self.s.update(example_settings())
        self.lock = threading.RLock()
        self.dirty = False
        self.pending = []
        self.busy = False
        self.proc = None
        self.queue = []  # the build queue (build_queue_card)
        self.cancel_flag = False
        self.began = time.time()
        self.task_name = ''
        self.game = None
        self.extras = {}
        self.ready = self.s.get('m_ready') or ''
        self.picker_cb = None

        page.title = f"{t('app_title')} {core.VERSION}"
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
        self.mod_info = {}  # (a mod's path, the game's title id) -> core.mod_summary
        self.section_builders = {'inicio': self.build_home, 'juego': self.build_game, 'consola': self.build_console, 'layouts': self.build_layouts, 'texturas': self.build_textures,
                                 'shaders': self.build_shaders, 'ajustes': self.build_settings, 'ayuda': self.build_help}
        icons = {'inicio': (ft.Icons.HOME_OUTLINED, ft.Icons.HOME), 'juego': (ft.Icons.VIDEOGAME_ASSET_OUTLINED, ft.Icons.VIDEOGAME_ASSET),
                 'consola': (ft.Icons.SEND_TO_MOBILE_OUTLINED, ft.Icons.SEND_TO_MOBILE),
                 'layouts': (ft.Icons.DASHBOARD_OUTLINED, ft.Icons.DASHBOARD),
                 'texturas': (ft.Icons.WALLPAPER_OUTLINED, ft.Icons.WALLPAPER),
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
        elif key in ('consola', 'layouts', 'texturas', 'shaders'):
            for c in self.conn_pickers:
                c.refresh()
        elif key == 'juego':
            self.ly_game_refresh()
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

    def set_lang(self, lang):
        """the window in another language, at once: every section is built again (what they show comes back from the settings)"""
        if lang == LANG:
            return
        self.set('m_lang', lang)
        self.set('m_lang_picked', True)
        set_language(lang)
        self.theme_btn.tooltip = t('theme_toggle')
        for d, k in zip(self.rail.destinations, SECTIONS):
            d.label = t('nav_' + k)
        self.st_copy.tooltip, self.st_clear.tooltip = t('log_copy'), t('log_clear')
        self.st_toggle.text = t('log_hide') if self.log_open else t('log_show')
        self.st_cancel.text = t('cancelling') if self.st_cancel.disabled else t('cancel')
        if self.st_words and not self.busy:
            self.status_set(*self.st_words())
        self.sections.clear()
        self.conn_pickers = []
        self.show(self.current or 'ajustes')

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
        self.st_copy = ft.IconButton(ft.Icons.CONTENT_COPY, icon_size=18, tooltip=t('log_copy'), on_click=self.copy_log)
        self.st_clear = ft.IconButton(ft.Icons.DELETE_SWEEP_OUTLINED, icon_size=18, tooltip=t('log_clear'), on_click=self.clear_log)
        tools = ft.Row([self.st_copy, self.st_clear, self.st_toggle], spacing=0, tight=True)
        self.status = ft.Container(ft.Column([
            ft.Row([self.st_icon, ft.Column([self.st_head, self.st_detail], spacing=0, expand=True), self.st_pct, self.st_cancel, tools],
                   spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            self.st_bar, self.st_steps, self.log_box], spacing=10, tight=True),
            padding=ft.padding.only(left=24, right=16, top=14, bottom=14), bgcolor=SURF_LOW,
            border=ft.border.only(top=ft.BorderSide(1, ft.Colors.OUTLINE_VARIANT)))
        self.st_steps.visible = False
        self.st_words = lambda: (t('idle'), t('idle_detail'))  # what the status says, in words made again when the language changes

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
        self.st_words = None
        self.st_cancel.visible, self.st_cancel.disabled, self.st_cancel.text = True, False, t('cancel')
        self.st_icon.name, self.st_icon.color = ft.Icons.PENDING_OUTLINED, ft.Colors.PRIMARY
        self.st_bar.color = None
        names = [s[0] for s in steps]
        self.draw_steps(names, 0)
        self.status_set(what + '…', '', None)
        self.out(f'=== {what}')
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
            multi, what = len(names) > 1, self.task_name
            self.st_words = lambda: (t('done') if multi else f'{what}: {t("done").lower()}', t('done_took', took=took))
        elif self.cancel_flag:
            self.draw_steps(names, i, failed=True)
            self.st_icon.name, self.st_icon.color = ft.Icons.CANCEL_OUTLINED, ft.Colors.ON_SURFACE_VARIANT
            self.st_words = lambda what=self.task_name: (t('cancelled'), t('cancelled_detail', what=what))
        else:
            self.draw_steps(names, i, failed=True)
            self.st_icon.name, self.st_icon.color = ft.Icons.ERROR_OUTLINE, ft.Colors.ERROR
            self.st_bar.color = ft.Colors.ERROR
            self.st_words = lambda what=self.task_name: (t('failed', what=what), t('failed_detail'))
            if not self.log_open:
                self.toggle_log(True)
        self.status_set(*self.st_words(), 1.0 if ok or not self.cancel_flag else 0, '')
        self.out(f'({took})')
        self.queue_refresh()  # (its start button waits while another task runs)

    def cancel(self, _e=None):
        if not self.busy:
            return
        self.cancel_flag = True
        self.st_cancel.disabled, self.st_cancel.text = True, t('cancelling')
        self.update()
        core.kill_tree(self.proc)
        for p in list(getattr(self, 'queue_procs', [])):  # (the build queue's, several at once)
            core.kill_tree(p)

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
            required = not core.is_optional(name)
            all_ok &= ok or not required
            label = core.requirement_label(name)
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
            self.run_task(t('installing', what=action[1]), [('pip', 'proc', ([sys.executable, '-m', 'pip', 'install', '--user', action[1]], None,
                                                                             t('installing', what=action[1])))], on_done=self.refresh_requirements)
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
            self.pick_dir(lambda src: self.run_task(t('sysarc_task'), [(t('step_import'), 'fn', lambda task: core.import_archives(src, self.out))],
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
        self.mod_sub = soft(t('mod_none'), size=12)
        self.mod_list = ft.Column([], spacing=6)
        rows.append(ft.Column([
            ft.Row([ft.Icon(ft.Icons.BRUSH_OUTLINED, size=20, color=ft.Colors.ON_SURFACE_VARIANT),
                    ft.Column([ft.Text(t('extra_mod'), size=14, weight=ft.FontWeight.W_500), self.mod_sub], spacing=1, expand=True),
                    ft.TextButton(t('mod_zip'), icon=ft.Icons.FOLDER_ZIP_OUTLINED,
                                  on_click=lambda e: self.pick_file(self.add_mod, t('extra_mod'), core.MOD_EXTS)),
                    ft.TextButton(t('mod_folder'), icon=ft.Icons.FOLDER_OPEN_OUTLINED,
                                  on_click=lambda e: self.pick_dir(self.add_mod, t('extra_mod')))],
                   spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Container(self.mod_list, padding=ft.padding.only(left=32))], spacing=6))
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
        # what the screen before the game shows until the player chooses (build_switch.py --start-view)
        self.sv_seg = ft.SegmentedButton(selected={s.get('m_start_view') or 'banner'}, allow_empty_selection=False, show_selected_icon=False,
                                         segments=[ft.Segment('banner', label=ft.Text(t('start_banner'))),
                                                   ft.Segment('icon', label=ft.Text(t('start_icon')))],
                                         on_change=lambda e: self.set('m_start_view', next(iter(e.control.selected))))
        self.start_card = card(t('start_title'), [self.sv_seg, soft(t('start_desc'), size=12.5)], icon=ft.Icons.VIEW_IN_AR_OUTLINED)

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
        icon_row, _ = self.path_field(t('adv_icon'), 'm_icon', 'file', ['jpg', 'jpeg', 'png', 'bmp', 'webp'], t('adv_icon_hint'))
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
                ft.Row([gen, opt], spacing=12, wrap=True),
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
        actions = ft.Row([ft.TextButton(t('learn_btn'), icon=ft.Icons.BUG_REPORT_OUTLINED, on_click=lambda e: self.learn_dialog()),
                          ft.OutlinedButton(t('build_cmd'), icon=ft.Icons.CODE, on_click=lambda e: self.show_command()),
                          ft.OutlinedButton(t('q_add'), icon=ft.Icons.PLAYLIST_ADD, on_click=lambda e: self.queue_add()), self.build_btn],
                         alignment=ft.MainAxisAlignment.END, spacing=12, wrap=True)
        self.queue_card = self.build_queue_card()
        self.ly_game_card = self.build_ly_game_card()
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
        return ft.Column([heading(t('game_title'), t('game_sub')), game_card, extras_card, target_card, self.renderer_card, self.shaders_card, self.start_card,
                          self.ly_game_card, adv_box, actions, self.queue_card, self.ready_card], spacing=18)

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
            self.set('m_mods', [])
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
        self.refresh_mods()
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

    def mods(self):
        """the chosen mods, in order (an older settings file's single m_mod too)"""
        out = list(self.s.get('m_mods') or [])
        if self.s.get('m_mod') and self.s['m_mod'] not in out:
            out.insert(0, self.s['m_mod'])
        return out

    def add_mod(self, path):
        if not path:
            return
        out = self.mods()
        if path not in out:
            out.append(path)
        self.set('m_mod', '')
        self.set('m_mods', out)
        self.refresh_game()

    def remove_mod(self, path):
        self.set('m_mod', '')
        self.set('m_mods', [p for p in self.mods() if p != path])
        self.refresh_game()

    def refresh_mods(self):
        """one row a mod: its name and what of it is built in and what goes to the card (read in the background the first time)"""
        chosen = self.mods()
        tid = (self.game or {}).get('title_id', '') or ''
        folder = (self.game or {}).get('kind') == 'folder'
        self.mod_sub.value = t('mod_some', n=len(chosen)) if chosen else t('mod_none')
        rows, todo = [], []
        for p in chosen:
            info = self.mod_info.get((p, tid))
            lines = []
            if not tid:
                lines.append(soft(t('mod_need_game'), size=12))
            elif info is None:
                lines.append(soft(t('mod_reading'), size=12))
                todo.append(p)
            elif not info['ok']:
                lines.append(ft.Text(t('mod_bad', why=info['error']), size=12, color=ft.Colors.ERROR))
            else:
                if info['built']:
                    what = ', '.join(info['built'])
                    lines.append(soft(t('mod_built_needs_dump', what=what) if folder else t('mod_built', what=what), size=12))
                if info['card']:
                    lines.append(soft(t('mod_card', what=', '.join(info['card'])), size=12))
            rows.append(ft.Row([ft.Icon(ft.Icons.FOLDER_ZIP_OUTLINED if os.path.isfile(p) else ft.Icons.FOLDER_OUTLINED, size=18,
                                        color=ft.Colors.ON_SURFACE_VARIANT),
                                ft.Column([ft.Text(os.path.basename(p.rstrip('/\\')), size=13, no_wrap=True,
                                                   overflow=ft.TextOverflow.ELLIPSIS, tooltip=p)] + lines, spacing=1, expand=True),
                                ft.IconButton(ft.Icons.CLOSE, tooltip=t('extra_remove'), icon_size=18,
                                              on_click=lambda e, p=p: self.remove_mod(p))],
                               spacing=10, vertical_alignment=ft.CrossAxisAlignment.START))
        self.mod_list.controls = rows
        if todo and not self.shot:
            def read(paths=todo, tid=tid):
                for p in paths:
                    self.mod_info[(p, tid)] = core.mod_summary(p, tid)
                self.refresh_mods()
                self.update()
            threading.Thread(target=read, daemon=True).start()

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
        update, dlc = (s.get('m_update') or '', s.get('m_dlc') or '') if not folder else ('', '')
        mods = self.mods()
        extract = False
        if not folder:
            have = os.path.isfile(os.path.join(game_dir, 'code.bin'))
            # (mods.txt says what mods the folder was extracted with: other mods, or none after some, extract it again)
            extract = (not have or s.get('m_reextract') or core.mods_marker(game_dir) != mods
                       or (update and not os.path.isfile(os.path.join(game_dir, 'update_title.bin')))
                       or (dlc and not os.path.isfile(os.path.join(game_dir, 'dlc_contents.bin'))))
            if extract:
                steps.append((t('step_extract'), 'proc', (core.extract_argv(src, game_dir, update, dlc, mods, s.get('m_3ds_keys')),
                                                          None, t('phase_extract'))))
        elif mods or core.mods_marker(game_dir, 'card_mods.txt'):
            if core.mods_marker(game_dir, 'card_mods.txt') != mods or s.get('m_reextract'):
                steps.append((t('step_cardmods'), 'proc', (core.cardmods_argv(game_dir, mods), None, t('step_cardmods'))))
        if extract or s.get('m_entries') or not os.path.isfile(os.path.join(game_dir, 'functions.txt')):
            a, b = core.entries_argvs(game_dir)
            steps.append((t('step_entries'), 'proc', (a, None, t('phase_entries'))))
            steps.append((t('step_cro'), 'proc', (b, None, t('phase_entries'))))
        target = s.get('m_target') or 'switch'
        backend = 'gl' if target == 'switch2' else (s.get('m_backend') or 'both')
        argv = core.build_argv(game_dir, target, backend, bool(s.get('m_shaders', True)), s.get('m_jobs'), s.get('m_work') or None,
                               s.get('m_gen') or None, s.get('m_opt') or None, s.get('m_title') or None, s.get('m_icon') or None,
                               None, bool(s.get('m_no_gen')), start_view=s.get('m_start_view') or 'banner')
        steps.append((t('step_build'), 'proc', (argv, None, t('phase_runtime'))))
        return steps

    # -- code the console met with no translation (core.console_missing): asked for with a button, and read by itself before a build
    # when the connection is a card or folder on this PC (a network one is not tried unasked: a console that is off would hold the build)
    def learn_dialog(self):
        dlg = ft.AlertDialog(title=ft.Text(t('learn_title')), content=ft.Container(ft.Text(t('learn_text'), size=14), width=560))

        def go(e):
            self.page.close(dlg)
            self.learn_from_console()
        dlg.actions = [ft.TextButton(t('close'), on_click=lambda e: self.page.close(dlg)), ft.FilledButton(t('learn_go'), on_click=go)]
        self.page.open(dlg)

    def learn_from_console(self):
        if not self.s.get('m_source'):
            self.toast(t('build_need_game'), error=True)
            return
        game_dir, said = self.game_dir(), {}

        def step(task):
            found, new = core.console_missing(self.s.get('m_link', 'sd'), self.s, game_dir)
            said['text'] = t('learn_new', n=new) if new else t('learn_known') if found else t('learn_none')
            self.out(said['text'])
        self.run_task(t('learn_task'), [(t('learn_step'), 'fn', step)], on_done=lambda: self.toast(said.get('text', '')))

    def learn_quietly(self, game_dir):
        if self.s.get('m_link', 'sd') not in ('sd', 'folder') or self.s.get('m_no_gen'):
            return
        try:
            found, new = core.console_missing(self.s.get('m_link', 'sd'), self.s, game_dir)
            if new:
                self.out(t('learn_auto', n=new))
        except Exception:  # (no card in the drive, a game not extracted yet: the build goes on without)
            pass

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
        # (what the build needs, checked before it starts: a missing switch-mesa ended a build minutes in with "fatal error:
        # EGL/egl.h: No such file or directory", which says nothing to most people)
        target = self.s.get('m_target') or 'switch'
        missing = [core.requirement_label(name) for name, _for, ok, _d, _f in core.check_items(self.s)
                   if not ok and not core.is_optional(name) and (target == 'switch2' or 'Switch 2' not in name)]
        if missing:
            self.toast(t('build_missing', what=', '.join(missing)), error=True)
            return
        prog = core.BuildProgress()
        labels = {k: t('phase_' + k) for k in core.BuildProgress.PHASES}
        self.last_shaders = None

        def kind_note():  # (under the step, for the whole build: whether it's the game's first, the longest, or a quicker one again)
            if prog.kind == 'first':
                return t('build_first')
            if prog.kind == 'again':
                return t('build_again_tool' if any(w in prog.kind_text for w in ("tool's runtime changed", 'recompiler changed',
                                                                               "runtime's compiled files aren't"))
                         else 'build_again')
            return ''

        order = ('gen', 'runtime', 'game', 'link', 'shaders')
        state = {'phase': None, 'since': time.time(), 'began': time.time(), 'fraction': None, 'pass': None, 'done': False}

        def head_text():
            ph = state['phase']
            what = labels.get(ph, head or steps[-1][0]) + ({'gl': ' (OpenGL)', 'deko3d': ' (deko3d)'}.get(state['pass'], ''))
            return t('build_step', n=order.index(ph) + 1, total=len(order), what=what) if ph in order else what

        def detail_text():  # (whether it's a first build, the time so far, and the time left in the step when the step can tell)
            now = time.time()
            parts = [kind_note()] if kind_note() else []
            parts.append(t('build_elapsed', t=core.clock(now - state['began'])))
            f, spent = state['fraction'], now - state['since']
            # (time left only on a first build, where every file is compiled: built again, the files that didn't change go by at once
            # and the rest at their own pace, so a rate from the count would promise seconds and take minutes)
            if prog.kind == 'first' and f and 0.03 <= f < 1 and spent >= 15:
                parts.append(t('build_eta', t=core.clock(spent * (1 - f) / f)))
            elif state['phase'] == 'gen':
                parts.append(t('build_gen_wait'))
            return '  ·  '.join(parts)

        def ticker():  # (every second, so the time moves even in a step that prints nothing for minutes)
            while True:
                time.sleep(1)
                if state['done'] or self.cancel_flag or not self.busy:
                    return
                self.status_set(head_text(), detail_text(), False)

        def on_line(line):
            got = prog.feed(line)
            if not got:
                return
            if 'kind' in got:
                self.status_set(None, detail_text())
                return
            if 'phase' not in got:
                return
            if got['phase'] != state['phase']:
                state['phase'], state['since'] = got['phase'], time.time()
            state['fraction'], state['pass'] = got['fraction'], got.get('pass')
            self.status_set(head_text(), detail_text(), got['fraction'])
            if prog.shaders_done:
                self.last_shaders = prog.shaders_done
            if got.get('ready'):
                self.ready = got['ready'].replace('\\', '/')

        argv, _cb, head = steps[-1][2]
        game_dir = self.game_dir()

        def build_step(task):  # (the console's notes first, once the steps before have extracted the game)
            self.learn_quietly(game_dir)
            self.status_set(head or steps[-1][0], '', None)
            self.out('> ' + ' '.join(quote(a) for a in argv))
            self.proc = core.popen(argv, env=core.build_env(self.s))
            state['began'] = state['since'] = time.time()
            threading.Thread(target=ticker, daemon=True).start()
            try:
                for line in self.proc.stdout:
                    self.out(line)
                    on_line(line)
                code = self.proc.wait()
            finally:
                state['done'] = True
            self.proc = None
            if code and not self.cancel_flag:
                raise RuntimeError(t('step_error', what=steps[-1][0], code=code))
        steps[-1] = (steps[-1][0], 'fn', build_step)
        self.ready_card.visible = False

        def done():
            if not prog.ready:
                self.ready = core.ready_folder(self.s.get('m_work'), self.game_name(), self.s.get('m_target') or 'switch')
            self.set('m_ready', self.ready)
            self.refresh_ready()
            if getattr(self, 'send_field', None):
                self.send_field.value = self.ready
        self.run_task(t('build_what', name=self.game_name()), steps, on_done=done, on_fail=lambda: self.refresh_ready())

    # -- the build queue: games built one after another (or a few at once), each with the options it had when it was added
    def build_queue_card(self):
        self.q_list = ft.Column([], spacing=6)
        if self.shot and self.shot[0] == 'juego-cola' and not self.queue:  # (--screenshot: made-up games in the queue)
            self.queue = [{'name': example_short(), 'dir': 'a', 'target': 'switch', 'steps': [], 'state': 'run', 'work': '', 'kind': 'again'},
                          {'name': 'puzzle_quest', 'dir': 'b', 'target': 'switch2', 'steps': [], 'state': 'wait', 'work': ''},
                          {'name': 'kart_racer', 'dir': 'c', 'target': 'switch', 'steps': [], 'state': 'ok', 'work': '', 'kind': 'first'}]
            self.s['m_queue_parallel'] = 2
        n = int(self.s.get('m_queue_parallel') or 1)
        self.q_par = ft.Dropdown(label=t('q_parallel'), value=str(n), dense=True, width=170, text_size=13,
                                 options=[ft.dropdown.Option(str(i), str(i)) for i in range(1, 5)],
                                 on_change=lambda e: self.queue_parallel(int(e.control.value)))
        self.q_warn = note(t('q_parallel_warn'), ft.Icons.WARNING_AMBER_ROUNDED, ft.Colors.TERTIARY)
        self.q_warn.visible = n > 1
        self.q_start = ft.FilledButton(t('q_start'), icon=ft.Icons.PLAY_ARROW_ROUNDED, on_click=lambda e: self.queue_start())
        c = card(t('q_title'), [self.q_list, ft.Row([self.q_par, ft.Container(expand=True),
                                                     ft.TextButton(t('q_clear'), icon=ft.Icons.CLEAR_ALL, on_click=lambda e: self.queue_clear()),
                                                     self.q_start], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                                 self.q_warn], icon=ft.Icons.QUEUE_OUTLINED, subtitle=t('q_sub'))
        c.key = 'build_queue'  # (Add to queue scrolls down to it: below the Build button it was out of sight)
        self.queue_refresh(update=False, box=c)
        return c

    def queue_parallel(self, n):
        self.set('m_queue_parallel', n)
        self.q_warn.visible = n > 1
        self.later()

    def queue_add(self):
        try:
            steps = self.plan()
        except ValueError as e:
            self.toast(str(e), error=True)
            return
        name = self.game_name()
        target = self.s.get('m_target') or 'switch'
        item = {'name': name, 'dir': self.game_dir(), 'target': target, 'steps': steps, 'state': 'wait',
                'work': self.s.get('m_work'), 'icon': (self.game or {}).get('icon')}
        same = [i for i, q in enumerate(self.queue) if q['name'] == item['name'] and q['target'] == target and q['state'] == 'wait']
        if same:
            self.queue[same[0]] = item
            self.toast(t('q_same', name=name))
        else:
            self.queue.append(item)
            self.toast(t('q_added', name=name))
        self.queue_refresh()
        try:  # (the queue is at the bottom of the page: shown, so it's clear where the game went)
            self.page.update()
            self.scroller.scroll_to(key='build_queue', duration=500, curve=ft.AnimationCurve.EASE_OUT)
        except Exception:
            pass

    def queue_remove(self, item):
        if item['state'] != 'run':
            self.queue.remove(item)
            self.queue_refresh()

    def queue_clear(self):
        self.queue = [q for q in self.queue if q['state'] in ('wait', 'run')]
        self.queue_refresh()

    def queue_refresh(self, update=True, box=None):
        if not hasattr(self, 'q_list'):
            return
        look = {'wait': (t('q_wait'), ft.Icons.SCHEDULE, None, None),
                'run': (t('q_run'), ft.Icons.PLAY_ARROW_ROUNDED, ft.Colors.ON_PRIMARY, ft.Colors.PRIMARY),
                'ok': (t('q_ok'), ft.Icons.CHECK, ft.Colors.ON_PRIMARY_CONTAINER, ft.Colors.PRIMARY_CONTAINER),
                'fail': (t('q_fail'), ft.Icons.ERROR_OUTLINE, ft.Colors.ON_ERROR, ft.Colors.ERROR),
                'cancel': (t('q_cancel'), ft.Icons.CANCEL_OUTLINED, None, None)}
        rows = []
        for q in self.queue:
            label, icon, fg, bg = look[q['state']]
            pic = (ft.Image(src_base64=q['icon'], width=36, height=36, fit=ft.ImageFit.COVER, border_radius=8) if q.get('icon')
                   else ft.Icon(ft.Icons.VIDEOGAME_ASSET_OUTLINED, size=28, color=ft.Colors.ON_SURFACE_VARIANT))
            rows.append(ft.Row([pic, ft.Column([ft.Text(q['name'], size=14, weight=ft.FontWeight.W_500),
                                                soft((t('target_switch2') if q['target'] == 'switch2' else t('target_switch'))
                                                     + {'first': ' · ' + t('q_first'), 'again': ' · ' + t('q_again')}.get(q.get('kind'), ''),
                                                     size=12)],
                                               spacing=0, expand=True),
                                chip(label, icon, fg, bg),
                                ft.IconButton(ft.Icons.CLOSE, icon_size=18, tooltip=t('extra_remove'), disabled=q['state'] == 'run',
                                              on_click=lambda e, q=q: self.queue_remove(q))],
                               spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER))
        self.q_list.controls = rows or [soft(t('q_empty'))]
        (box or self.queue_card).visible = bool(self.queue)
        self.q_start.disabled = self.busy or not any(q['state'] == 'wait' for q in self.queue)
        if update:
            self.later()

    def queue_start(self):
        todo = [q for q in self.queue if q['state'] == 'wait']
        if not todo:
            return
        if self.busy:
            self.toast(t('busy'))
            return
        if not os.path.isfile(core.dkp_path(self.s, 'devkitA64', 'bin', 'aarch64-none-elf-gcc' + ('.exe' if core.WIN else ''))):
            self.toast(t('build_need_dkp'), error=True)
            return
        most = max(1, int(self.s.get('m_queue_parallel') or 1))
        self.busy, self.cancel_flag, self.began, self.task_name = True, False, time.time(), t('q_what', n=len(todo))
        self.queue_procs = []
        self.st_words = None
        self.st_cancel.visible, self.st_cancel.disabled, self.st_cancel.text = True, False, t('cancel')
        self.st_icon.name, self.st_icon.color = ft.Icons.PENDING_OUTLINED, ft.Colors.PRIMARY
        self.st_bar.color = None
        self.draw_steps([], 0)
        self.out('=== ' + self.task_name)
        if not self.log_open:
            self.toggle_log(True)
        lock = threading.Lock()
        n = len(todo)

        def show():
            done = sum(1 for q in todo if q['state'] in ('ok', 'fail', 'cancel'))
            running = [q['name'] for q in todo if q['state'] == 'run']
            self.status_set(t('q_status', done=done, n=n), t('q_running', names=', '.join(running)) if running else '', done / n)
            self.queue_refresh()

        def one(q):
            tag = f"[{q['name']}] "
            prog = core.BuildProgress()
            try:
                for label, kind, payload in q['steps']:
                    if self.cancel_flag:
                        break
                    argv, _cb, _head = payload
                    self.out(tag + '> ' + ' '.join(quote(a) for a in argv))
                    proc = core.popen(argv, env=core.build_env(self.s))
                    with lock:
                        self.queue_procs.append(proc)
                    for line in proc.stdout:
                        self.out(tag + line)
                        if 'kind' in (prog.feed(line) or {}):
                            q['kind'] = prog.kind  # (its row says whether it's the game's first build, the longest, or one again)
                            show()
                    code = proc.wait()
                    with lock:
                        self.queue_procs.remove(proc)
                    if self.cancel_flag:
                        break
                    if code:
                        self.out(tag + t('step_error', what=label, code=code))
                        q['state'] = 'fail'
                        return
                q['state'] = 'cancel' if self.cancel_flag else 'ok'
                if q['state'] == 'ok':
                    q['ready'] = (prog.ready or core.ready_folder(q['work'], q['name'], q['target'])).replace('\\', '/')
            except Exception as e:  # shown, not raised: the queue goes on
                self.out(tag + f'*** {e}')
                q['state'] = 'cancel' if self.cancel_flag else 'fail'

        def run():
            threads = []
            try:
                while True:
                    with lock:
                        threads = [th for th in threads if th.is_alive()]
                        busy_dirs = {q['dir'] for q in todo if q['state'] == 'run'}
                        if self.cancel_flag:
                            for q in todo:
                                if q['state'] == 'wait':
                                    q['state'] = 'cancel'
                        # (two of the same game at once would make its C side by side: one waits for the other)
                        nxt = next((q for q in todo if q['state'] == 'wait' and q['dir'] not in busy_dirs), None)
                        if nxt and len(threads) < most:
                            nxt['state'] = 'run'
                            th = threading.Thread(target=one, args=(nxt,), daemon=True)
                            threads.append(th)
                            th.start()
                            show()
                            continue
                        if not threads and not any(q['state'] == 'wait' for q in todo):
                            break
                    show()
                    time.sleep(0.5)
            finally:
                ok = all(q['state'] == 'ok' for q in todo)
                last = next((q for q in reversed(todo) if q['state'] == 'ok'), None)
                if last:
                    self.ready = last['ready']
                    self.set('m_ready', self.ready)
                self.busy = False
                self.st_cancel.visible = False
                took = core.clock(time.time() - self.began)
                failed = [q['name'] for q in todo if q['state'] == 'fail']
                if ok:
                    self.st_icon.name, self.st_icon.color = ft.Icons.CHECK_CIRCLE, ft.Colors.PRIMARY
                    self.st_words = lambda: (t('done'), t('done_took', took=took))
                elif self.cancel_flag:
                    self.st_icon.name, self.st_icon.color = ft.Icons.CANCEL_OUTLINED, ft.Colors.ON_SURFACE_VARIANT
                    self.st_words = lambda what=self.task_name: (t('cancelled'), t('cancelled_detail', what=what))
                else:
                    self.st_icon.name, self.st_icon.color = ft.Icons.ERROR_OUTLINE, ft.Colors.ERROR
                    self.st_words = lambda: (t('failed', what=', '.join(failed)), t('failed_detail'))
                self.status_set(*self.st_words(), 1.0, '')
                self.out(f'({took})')
                self.queue_refresh()
                self.refresh_ready()
        self.queue_refresh()
        threading.Thread(target=run, daemon=True).start()

    def make_nsp(self):
        miss = [n for n, k in (('hacBrewPack', 'hacbrewpack'), ('prod.keys', 'keys')) if not os.path.isfile(self.s[k])]
        if not os.path.isfile(os.path.join(self.s['hbloader'], 'source', 'main.c')):
            miss.append('nx-hbloader')
        if miss:
            self.toast(t('nsp_missing', what=', '.join(miss)), error=True)
            return
        work = self.work_dir()
        game_dir = self.game_dir()
        # asked each time: may the capture button record video in this game (the last answer comes first)
        dlg = ft.AlertDialog(modal=True, title=ft.Text(t('nsp_video_title')), content=ft.Container(ft.Text(t('nsp_video_text')), width=480))

        def go(video):
            self.page.close(dlg)
            self.set('m_nsp_video', video)
            self.run_task(t('step_nsp'), [(t('step_nsp'), 'proc', (core.nsp_argv(self.s, game_dir, os.path.join(work, 'nsp'), work), None,
                                                                   t('step_nsp')))], on_done=lambda: self.refresh_ready())
        yes = ft.FilledButton if self.s.get('m_nsp_video') else ft.TextButton
        no = ft.TextButton if self.s.get('m_nsp_video') else ft.FilledButton
        dlg.actions = [no(t('nsp_video_no'), on_click=lambda e: go(False)), yes(t('nsp_video_yes'), on_click=lambda e: go(True))]
        self.page.open(dlg)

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
        return ft.Column([heading(t('console_title'), t('console_sub')), conn.control, send_card, self.build_saves_card(conn), log_card],
                         spacing=18)

    # the games' save slots on the console (save_slots.py), through the connection chosen above
    def build_saves_card(self, conn):
        import save_slots
        self.sv_conn, self.sv_sel = conn, None
        if not hasattr(self, 'sv_games'):
            self.sv_games = []
        if self.shot and self.shot[0] == 'consola-saves' and not self.sv_games:  # (--screenshot: made-up games)
            self.sv_games = [{'tid': '0004000000aaaa00', 'name': example_short().replace('_', ' ').title(),
                              'slots': {n: n in (1, 2, 5) for n in range(1, 10)}},
                             {'tid': '0004000000bbbb00', 'name': 'Puzzle Quest', 'slots': {n: n == 1 for n in range(1, 10)}}]
            self.sv_sel = ('0004000000aaaa00', 2)
        self.sv_list = ft.Column([], spacing=10)
        self.sv_backups = ft.TextField(label=t('sv_backups'), value=self.s.get('m_save_backups') or save_slots.default_backups(), dense=True,
                                       expand=True, border_radius=10, text_size=13)

        def set_backups(v):
            self.sv_backups.value = v
            self.set('m_save_backups', v)
            self.update()
        self.sv_backups.on_blur = lambda e: self.set('m_save_backups', self.sv_backups.value.strip())
        self.sv_backups.on_submit = self.sv_backups.on_blur
        self.sv_info = soft(t('sv_choose'))
        self.sv_target = ft.Dropdown(label=t('sv_copy_to'), dense=True, width=190, text_size=13,
                                     options=[ft.dropdown.Option(str(n), str(n)) for n in range(1, 10)])
        self.sv_btns = [ft.FilledTonalButton(t('sv_backup'), icon=ft.Icons.DOWNLOAD_OUTLINED, on_click=lambda e: self.sv_backup()),
                        ft.FilledTonalButton(t('sv_restore'), icon=ft.Icons.UPLOAD_OUTLINED, on_click=lambda e: self.sv_restore()),
                        self.sv_target,
                        ft.FilledTonalButton(t('sv_copy'), icon=ft.Icons.COPY_ALL_OUTLINED, on_click=lambda e: self.sv_copy()),
                        ft.TextButton(t('sv_delete'), icon=ft.Icons.DELETE_OUTLINE, style=ft.ButtonStyle(color=ft.Colors.ERROR),
                                      on_click=lambda e: self.sv_delete())]
        c = card(t('sv_title'), [
            self.sv_list,
            ft.Row([self.sv_backups,
                    ft.IconButton(ft.Icons.FOLDER_OPEN_OUTLINED, tooltip=t('sv_pick'), on_click=lambda e: self.pick_dir(set_backups, t('sv_pick'))),
                    ft.IconButton(ft.Icons.OPEN_IN_NEW, tooltip=t('sv_open'), on_click=lambda e: self.sv_open_backups())], spacing=4),
            self.sv_info,
            ft.Row(self.sv_btns, spacing=10, wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            note(t('sv_closed'), ft.Icons.INFO_OUTLINE)],
            icon=ft.Icons.SAVE_OUTLINED, subtitle=t('sv_sub'),
            trailing=ft.FilledButton(t('sv_read'), icon=ft.Icons.REFRESH, on_click=lambda e: self.sv_read()))
        self.sv_draw(update=False)
        return c

    def sv_game(self, tid):
        return next((g for g in self.sv_games if g['tid'] == tid), None)

    def sv_draw(self, update=True):
        rows = []
        for g in self.sv_games:
            boxes = []
            for n in range(1, 10):
                has, here = g['slots'].get(n), self.sv_sel == (g['tid'], n)
                boxes.append(ft.Container(
                    ft.Text(str(n), size=13, weight=ft.FontWeight.W_600, color=ft.Colors.ON_PRIMARY if has else ft.Colors.ON_SURFACE_VARIANT),
                    width=34, height=34, border_radius=8, alignment=ft.alignment.center,
                    bgcolor=ft.Colors.PRIMARY if has else SURF,
                    border=ft.border.all(3 if here else 1, ft.Colors.TERTIARY if here else ft.Colors.OUTLINE_VARIANT),
                    tooltip=t('sv_has' if has else 'sv_empty', n=n), on_click=lambda e, tid=g['tid'], n=n: self.sv_pick(tid, n)))
            rows.append(ft.Row([ft.Column([ft.Text(g['name'], size=14, weight=ft.FontWeight.W_500, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS),
                                           ft.Text(g['tid'], size=11, font_family=MONO, color=ft.Colors.ON_SURFACE_VARIANT)],
                                          spacing=0, width=260),
                                ft.Row(boxes, spacing=6, wrap=True, expand=True)], spacing=12,
                               vertical_alignment=ft.CrossAxisAlignment.CENTER))
        self.sv_list.controls = rows or [soft(t('sv_none'))]
        g = self.sv_game(self.sv_sel[0]) if self.sv_sel else None
        if g:
            n = self.sv_sel[1]
            self.sv_info.value = t('sv_chosen', name=g['name'], n=n, state=t('sv_state_has' if g['slots'].get(n) else 'sv_state_empty'))
        else:
            self.sv_sel, self.sv_info.value = None, t('sv_choose')
        for b in self.sv_btns:
            b.disabled = not g
        if update:
            self.later()

    def sv_pick(self, tid, n):
        self.sv_sel = (tid, n)
        self.sv_draw(update=False)
        self.update()

    def sv_folder(self):
        import save_slots
        return (self.sv_backups.value or '').strip() or save_slots.default_backups()

    def sv_open_backups(self):
        d = self.sv_folder()
        os.makedirs(d, exist_ok=True)
        core.open_folder(d)

    def sv_task(self, what, fn, reread=True):
        """fn(link) on a task, then the slots read again"""
        import save_slots
        kind, s = self.sv_conn.kind(), dict(self.s)

        def go(task):
            link = core.open_link(kind, s)
            try:
                fn(link)
                if reread:
                    self.sv_games = save_slots.games(link)
                    self.sv_draw()
            finally:
                link.close()
        self.run_task(what, [(what, 'fn', go)])

    def sv_progress(self, f, i, n):
        self.status_set(None, f'{f} · {i + 1}/{n}', (i + 1) / max(1, n))

    def sv_read(self):
        def fn(link):
            pass
        self.sv_task(t('sv_reading'), fn)

    def sv_backup(self):
        import save_slots
        tid, n = self.sv_sel
        g = self.sv_game(tid)

        def fn(link):
            path = save_slots.backup(link, tid, n, self.sv_folder(), g['name'], progress=self.sv_progress)
            self.out(t('sv_backed', path=path) if path else t('sv_nothing'))
        self.sv_task(t('sv_backup') + f' · {g["name"]} · {n}', fn, reread=False)

    def sv_restore(self):
        import save_slots
        tid, n = self.sv_sel
        g = self.sv_game(tid)

        def picked(folder):
            info, ok = save_slots.backup_info(folder)
            if not ok:
                self.toast(t('sv_no_save_in'), error=True)
                return

            def go():
                def fn(link):
                    kept = save_slots.restore(link, tid, n, folder, True, self.sv_folder(), g['name'], self.sv_progress)
                    self.out(t('sv_restored', n=n))
                    if kept:
                        self.out(t('sv_kept', path=kept))
                self.sv_task(t('sv_restore') + f' · {g["name"]} · {n}', fn)

            def replace_then():
                if g['slots'].get(n):
                    self.confirm(t('sv_replace_title', n=n), t('sv_replace_text', name=g['name'], n=n, folder=self.sv_folder()), go)
                else:
                    go()
            if info.get('title_id') and info['title_id'] != tid:
                self.confirm(t('sv_restore'), t('sv_other_game', game=info.get('game', '?'), tid=info['title_id']), replace_then)
            else:
                replace_then()
        self.pick_dir(picked, t('sv_restore_pick'))

    def sv_copy(self):
        import save_slots
        tid, a = self.sv_sel
        g = self.sv_game(tid)
        b = int(self.sv_target.value or 0)
        if not b or b == a:
            self.toast(t('sv_same'), error=True)
            return
        if not g['slots'].get(a):
            self.toast(t('sv_nothing'), error=True)
            return

        def go():
            def fn(link):
                kept = save_slots.copy(link, tid, a, b, True, self.sv_folder(), g['name'], self.sv_progress)
                self.out(t('sv_copied', a=a, b=b))
                if kept:
                    self.out(t('sv_kept', path=kept))
            self.sv_task(t('sv_copy') + f' · {g["name"]} · {a} → {b}', fn)
        if g['slots'].get(b):
            self.confirm(t('sv_replace_title', n=b), t('sv_replace_text', name=g['name'], n=b, folder=self.sv_folder()), go)
        else:
            go()

    def sv_delete(self):
        import save_slots
        tid, n = self.sv_sel
        g = self.sv_game(tid)
        if not g['slots'].get(n):
            self.toast(t('sv_nothing'), error=True)
            return

        def go():
            def fn(link):
                kept = save_slots.delete(link, tid, n, self.sv_folder(), g['name'], self.sv_progress)
                self.out(t('sv_deleted', n=n))
                self.out(t('sv_backed', path=kept))
            self.sv_task(t('sv_delete') + f' · {g["name"]} · {n}', fn)
        self.confirm(t('sv_delete_title', n=n), t('sv_delete_text', name=g['name'], n=n, folder=self.sv_folder()), go)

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
        file_row, self.sh_file = self.path_field(t('sh_file'), 'm_sh_file', 'file', ['3dsnx-shaders'], on_set=lambda p: self.sh_file_picked(p))
        self.sh_file_info = soft('', size=13)
        self.sh_target = ft.Dropdown(label=t('sh_target'), dense=True, expand=True, text_size=13, options=[])
        self.sh_file_picked(self.sh_file.value, quiet=True)
        import_card = card(t('sh_import_title'), [
            file_row, self.sh_file_info,
            ft.Row([self.sh_target, ft.FilledButton(t('sh_import'), icon=ft.Icons.UPLOAD, on_click=lambda e: self.sh_import(conn))], spacing=12,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            soft(t('sh_target_note'), size=12)],
            icon=ft.Icons.UPLOAD_OUTLINED, subtitle=t('sh_import_desc'))
        sync_card = card(t('sh_sync_title'), [
            ft.Row([soft(t('sh_sync_desc'), size=13, expand=True),
                    ft.FilledTonalButton(t('sh_sync'), icon=ft.Icons.SYNC, on_click=lambda e: self.sh_sync(conn))], spacing=16,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER)], icon=ft.Icons.SYNC_ALT)
        warn = ft.Container(note(t('sh_note'), ft.Icons.SHIELD_OUTLINED, ft.Colors.ON_TERTIARY_CONTAINER), padding=14, border_radius=12,
                            bgcolor=ft.Colors.TERTIARY_CONTAINER)
        deko = ft.Container(note(t('sh_deko_only'), ft.Icons.INFO_OUTLINE, ft.Colors.ON_SECONDARY_CONTAINER), padding=14, border_radius=12,
                            bgcolor=ft.Colors.SECONDARY_CONTAINER)
        return ft.Column([heading(t('sh_title'), t('sh_sub')), deko, warn, conn.control,
                          export_card, import_card,
                          sync_card], spacing=18)

    def sh_known(self):
        return example_known() if self.shot else core.known_games(self.s.get('m_games') or os.path.join(core.ROOT, 'games'))

    def sh_fill_games(self, on_console=None):
        """on_console: {title id: shaders in its pack} read from a console (the games known on this PC otherwise)"""
        known = self.sh_known()
        tids = list(on_console) if on_console is not None else list(known)
        opts = []
        for tid in tids:
            name = known.get(tid, (t('sh_unknown'), ''))[0]
            if on_console is not None:
                name += '  ·  ' + t('sh_count', n=on_console[tid])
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
                import dk_shaders
                tids = dk_shaders.console_packs(link)
            finally:
                link.close()
            self.sh_tid.value = ''
            self.sh_fill_games(tids)
            for tid, n in tids.items():
                self.out(f"  {tid}  {self.sh_known().get(tid, (t('sh_unknown'), ''))[0]}: {t('sh_count', n=n)}")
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

    def sh_file_picked(self, path, quiet=False):
        """a .3dsnx-shaders file chosen: which game it is for and how many it holds, and that game as the one to add them to"""
        import dk_shaders
        known = self.sh_known()
        tid = None
        if self.shot:
            tid, n = next(iter(known), '0004000000000000'), 1234
        elif path and os.path.isfile(path):
            try:
                tid, n = dk_shaders.share_info(path)
            except ValueError as e:
                self.sh_file_info.value = t('sh_file_bad', err=e)
                self.sh_file_info.color = ft.Colors.ERROR
        else:
            self.sh_file_info.value = ''
        if tid:
            self.sh_file_info.value = t('sh_file_info', game=known.get(tid, (t('sh_unknown'), ''))[0], tid=tid, n=n)
            self.sh_file_info.color = ft.Colors.ON_SURFACE_VARIANT
        tids = ([tid] if tid else []) + [x for x in known if x != tid]
        self.sh_target.options = [ft.dropdown.Option(x, f"{known.get(x, (t('sh_unknown'), ''))[0]}  ({x})") for x in tids]
        self.sh_target.value = tid or (tids[0] if tids else None)
        if not quiet:
            self.update()

    def sh_import(self, conn):
        f = (self.s.get('m_sh_file') or '').strip()
        if not f or not os.path.isfile(f):
            self.toast(t('sh_need_file'), error=True)
            return
        import dk_shaders
        try:
            dk_shaders.share_info(f)
        except ValueError as e:
            self.toast(t('sh_file_bad', err=e), error=True)
            return
        kind = conn.kind()
        target = self.sh_target.value

        def go(task):
            link = core.open_link(kind, self.s)
            try:
                dk_shaders.import_shaders(link, f, log=self.out, tid=target)
            finally:
                link.close()
        self.run_task(t('step_import'), [(t('step_import'), 'fn', go)])

    def sh_sync(self, conn):
        kind = conn.kind()
        if kind == 'ttx':
            self.toast(t('sh_sync_ttx'), error=True)
            return
        try:
            where = (['--sd', core.link_target(kind, self.s)] if kind in ('sd', 'folder')
                     else ['--ftp', f"{self.s['ftp_host']}:{self.s['ftp_port']}"])
        except RuntimeError as e:
            self.toast(str(e), error=True)
            return
        argv = [sys.executable, '-u', os.path.join(HERE, 'dk_shaders.py'), 'sync'] + where
        self.run_task(t('sh_sync_title'), [(t('sh_sync'), 'proc', (argv, None, t('sh_sync_title')))])

    # ---------------------------------------------------------------- Layouts: your own screen layouts
    def ly_all(self):
        """your layouts: one list for the Layouts section and the Game section's choice"""
        if not hasattr(self, 'ly'):
            import layouts
            self.L = layouts
            self.ly = example_layouts() if self.shot else layouts.load()
        return self.ly

    def ly_save(self):
        if not self.shot:
            try:
                self.L.save(self.ly)
            except OSError as e:
                self.toast(str(e), error=True)
        self.ly_game_refresh()

    def ly_now(self):
        cur = getattr(self, 'ly_cur', None)
        return self.ly[cur] if cur is not None and 0 <= cur < len(self.ly) else None

    def build_layouts(self):
        self.ly_all()
        if not hasattr(self, 'conn_pickers'):
            self.conn_pickers = []
        conn = ConnectionPicker(self)
        self.conn_pickers.append(conn)
        self.ly_cur = 0 if self.ly else None
        self.ly_sel = 0
        self.ly_keep = True
        self.ly_drag = None
        self.ly_ctrls = []
        self.ly_canvas = ft.Stack([], width=LY_W, height=LY_H)
        frame = ft.Container(self.ly_canvas, width=LY_W, height=LY_H, bgcolor='#101418', border_radius=8,
                             border=ft.border.all(2, ft.Colors.OUTLINE), clip_behavior=ft.ClipBehavior.HARD_EDGE)
        self.ly_list = ft.Column([], spacing=4)
        self.ly_name = ft.TextField(label=t('ly_name'), dense=True, width=280, border_radius=10, text_size=13, max_length=24,
                                    on_blur=lambda e: self.ly_rename(e.control.value), on_submit=lambda e: self.ly_rename(e.control.value))
        self.ly_f = {k: ft.TextField(label=lab, dense=True, width=92, border_radius=10, text_size=13, text_style=ft.TextStyle(font_family=MONO),
                                     on_blur=lambda e, k=k: self.ly_field(k, e.control.value),
                                     on_submit=lambda e, k=k: self.ly_field(k, e.control.value))
                     for k, lab in (('x', 'X'), ('y', 'Y'), ('w', t('ly_w')), ('h', t('ly_h')))}
        self.ly_which = ft.Text('', size=13, weight=ft.FontWeight.W_600, width=150)
        self.ly_op_text = ft.Text('100%', size=13, width=44, font_family=MONO)
        self.ly_op = ft.Slider(min=self.L.MIN_OPACITY, max=100, divisions=(100 - self.L.MIN_OPACITY) // 5, value=100, width=200,
                               tooltip=t('ly_opacity_tip'), on_change=lambda e: self.ly_opacity(e.control.value, False),
                               on_change_end=lambda e: self.ly_opacity(e.control.value, True))
        self.ly_warn = ft.Container(note(t('ly_many'), ft.Icons.WARNING_AMBER_ROUNDED, ft.Colors.ON_TERTIARY_CONTAINER), padding=12, border_radius=12,
                                    bgcolor=ft.Colors.TERTIARY_CONTAINER, visible=False)
        self.ly_full = ft.Container(note(t('ly_full', n=self.L.MAX_SENT), ft.Icons.WARNING_AMBER_ROUNDED, ft.Colors.ERROR), visible=False)

        def tool(label, icon, fn, color=None):
            return ft.OutlinedButton(label, icon=icon, icon_color=color, on_click=lambda e: fn(),
                                     style=ft.ButtonStyle(padding=ft.padding.symmetric(8, 12)))
        add_row = ft.Row([tool(t('ly_add_top'), ft.Icons.ADD_BOX, lambda: self.ly_add('top'), LY_TOP),
                          tool(t('ly_add_bottom'), ft.Icons.ADD_BOX, lambda: self.ly_add('bottom'), LY_BOTTOM),
                          tool(t('ly_remove'), ft.Icons.DELETE_OUTLINE, self.ly_remove),
                          tool(t('ly_front'), ft.Icons.FLIP_TO_FRONT, self.ly_front)], spacing=8, wrap=True)
        place_row = ft.Row([tool(t('ly_row'), ft.Icons.VIEW_COLUMN_OUTLINED, lambda: self.ly_arrange('row')),
                            tool(t('ly_column'), ft.Icons.TABLE_ROWS_OUTLINED, lambda: self.ly_arrange('column')),
                            tool(t('ly_grid'), ft.Icons.GRID_VIEW, lambda: self.ly_arrange('grid')),
                            tool(t('ly_center_h'), ft.Icons.ALIGN_HORIZONTAL_CENTER, lambda: self.ly_center(True, False)),
                            tool(t('ly_center_v'), ft.Icons.ALIGN_VERTICAL_CENTER, lambda: self.ly_center(False, True)),
                            tool(t('ly_largest'), ft.Icons.FIT_SCREEN, self.ly_largest)], spacing=8, wrap=True)
        fields = ft.Row([self.ly_which, self.ly_f['x'], self.ly_f['y'], self.ly_f['w'], self.ly_f['h'],
                         ft.Switch(label=t('ly_keep'), value=True, on_change=lambda e: setattr(self, 'ly_keep', e.control.value)),
                         ft.Row([ft.Text(t('ly_opacity'), size=13), self.ly_op, self.ly_op_text], spacing=4, tight=True,
                                vertical_alignment=ft.CrossAxisAlignment.CENTER)],
                        spacing=8, wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        legend = ft.Row([chip(t('ly_top') + ' 400×240', ft.Icons.SQUARE_ROUNDED, '#FFFFFF', LY_TOP),
                         chip(t('ly_bottom') + ' 320×240', ft.Icons.SQUARE_ROUNDED, '#1A1205', LY_BOTTOM),
                         soft(t('ly_canvas_note'), size=12)], spacing=10, wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self.ly_editor = ft.Column([ft.Row([self.ly_name], spacing=12), legend, add_row, place_row,
                                    ft.Row([frame], scroll=ft.ScrollMode.AUTO), fields, self.ly_warn], spacing=12)
        mine = card(t('ly_mine'), [self.ly_list, self.ly_full,
                                   ft.Row([ft.FilledTonalButton(t('ly_new'), icon=ft.Icons.ADD, on_click=lambda e: self.ly_new()),
                                           ft.OutlinedButton(t('ly_copy'), icon=ft.Icons.CONTENT_COPY, on_click=lambda e: self.ly_new(True))],
                                          spacing=10, wrap=True),
                                   soft(t('ly_base', names=', '.join(self.L.BUILT_IN)), size=12)],
                    icon=ft.Icons.DASHBOARD_OUTLINED, subtitle=t('ly_mine_desc'))
        edit = card(t('ly_edit'), [self.ly_editor], icon=ft.Icons.OPEN_WITH, subtitle=t('ly_edit_desc'))
        send = card(t('ly_send_title'), [conn.control,
                                         ft.Row([ft.Container(expand=True),
                                                 ft.FilledButton(t('ly_send'), icon=ft.Icons.SEND, on_click=lambda e: self.ly_send(conn))])],
                    icon=ft.Icons.SEND_TO_MOBILE_OUTLINED, subtitle=t('ly_send_desc'))
        self.ly_draw(update=False)
        if self.shot and self.shot[0] == 'layouts-editor':  # (an extra picture: the editor, which is below the first screenful)
            self.ly_cur, self.ly_sel = 2, 1
            self.ly_draw(update=False)
            return ft.Column([edit, send], spacing=18)
        return ft.Column([heading(t('ly_title'), t('ly_sub')), mine, edit, send], spacing=18)

    def ly_screen(self, idx, it):
        top = it['screen'] == 'top'
        sel = idx == self.ly_sel
        label = ft.Text(self.ly_label(it), size=12, color='#FFFFFF' if top else '#1A1205', weight=ft.FontWeight.W_600,
                        text_align=ft.TextAlign.CENTER)
        handle = ft.GestureDetector(
            ft.Container(ft.Icon(ft.Icons.OPEN_IN_FULL, size=12, color='#FFFFFF'), width=22, height=22, border_radius=6,
                         bgcolor=ft.Colors.with_opacity(0.6, '#000000'), alignment=ft.alignment.center, tooltip=t('ly_resize')),
            right=2, bottom=2, mouse_cursor=ft.MouseCursor.RESIZE_UP_LEFT_DOWN_RIGHT, drag_interval=20,
            on_pan_start=lambda e: self.ly_grab(idx), on_pan_update=lambda e: self.ly_resize(idx, e), on_pan_end=lambda e: self.ly_drop())
        body = ft.Container(ft.Stack([ft.Container(label, alignment=ft.alignment.center), handle]),
                            bgcolor=self.ly_fill(it), border_radius=3,
                            border=ft.border.all(3 if sel else 1, '#FFFFFF' if sel else ft.Colors.with_opacity(0.45, '#FFFFFF')))
        g = ft.GestureDetector(body, left=it['x'] * LY_K, top=it['y'] * LY_K, width=it['w'] * LY_K, height=it['h'] * LY_K,
                               mouse_cursor=ft.MouseCursor.MOVE, drag_interval=20, on_tap=lambda e: self.ly_pick(idx),
                               on_pan_start=lambda e: self.ly_grab(idx), on_pan_update=lambda e: self.ly_move(idx, e),
                               on_pan_end=lambda e: self.ly_drop())
        self.ly_ctrls.append((g, body, label))
        return g

    def ly_fill(self, it):
        """the screen's colour in the editor, as see-through as the game will draw it"""
        return ft.Colors.with_opacity(0.85 * self.L.opacity_of(it) / 100, LY_TOP if it['screen'] == 'top' else LY_BOTTOM)

    def ly_label(self, it):
        op = self.L.opacity_of(it)
        return f"{t('ly_top') if it['screen'] == 'top' else t('ly_bottom')}\n{it['w']}×{it['h']}" + (f'\n{op}%' if op < 100 else '')

    def ly_opacity(self, value, done):
        it = self.ly_item()
        if not it:
            return
        it['opacity'] = self.L.opacity_of({'opacity': value})
        _g, body, label = self.ly_ctrls[self.ly_sel]
        body.bgcolor = self.ly_fill(it)
        label.value = self.ly_label(it)
        self.ly_op_text.value = f"{it['opacity']}%"
        if done:
            self.ly_save()
        self.update()

    def ly_draw(self, update=True):
        lay = self.ly_now()
        self.ly_ctrls = []
        line = ft.Colors.with_opacity(0.16, '#FFFFFF')
        kids = [ft.Container(left=LY_W / 2, top=0, width=1, height=LY_H, bgcolor=line),
                ft.Container(left=0, top=LY_H / 2, width=LY_W, height=1, bgcolor=line)]
        if lay:
            n = len(lay['screens'])
            self.ly_sel = max(0, min(self.ly_sel, n - 1)) if n else -1
            kids += [self.ly_screen(i, it) for i, it in enumerate(lay['screens'])]
            if not n:
                kids.append(ft.Container(ft.Text(t('ly_no_screens'), size=13, color='#B0B8C0'), left=0, top=0, width=LY_W, height=LY_H,
                                         alignment=ft.alignment.center))
            self.ly_name.value = lay['name']
        self.ly_canvas.controls = kids
        self.ly_editor.visible = lay is not None
        self.ly_warn.visible = bool(lay) and len(lay['screens']) >= 3
        rows = []
        for i, l in enumerate(self.ly):
            on = i == self.ly_cur
            tops = sum(1 for s in l['screens'] if s['screen'] == 'top')
            rows.append(ft.Container(ft.Row([
                ft.Checkbox(value=l['send'], tooltip=t('ly_send_tip'), on_change=lambda e, l=l: self.ly_mark(l, e.control.value)),
                ft.Text(l['name'], size=14, weight=ft.FontWeight.W_600 if on else ft.FontWeight.W_400, expand=True),
                soft(t('ly_counts', top=tops, bottom=len(l['screens']) - tops), size=12),
                ft.IconButton(ft.Icons.DELETE_OUTLINE, tooltip=t('ly_delete'), on_click=lambda e, i=i: self.ly_delete(i))],
                spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                padding=ft.padding.symmetric(2, 8), border_radius=10, ink=True, on_click=lambda e, i=i: self.ly_open(i),
                bgcolor=ft.Colors.SECONDARY_CONTAINER if on else None))
        self.ly_list.controls = rows or [soft(t('ly_none'), size=13)]
        self.ly_full.visible = sum(1 for l in self.ly if l['send'] and l['screens']) > self.L.MAX_SENT
        self.ly_fields_fill()
        if update:
            self.update()

    def ly_item(self):
        lay = self.ly_now()
        return lay['screens'][self.ly_sel] if lay and 0 <= self.ly_sel < len(lay['screens']) else None

    def ly_fields_fill(self):
        it = self.ly_item()
        for k, f in self.ly_f.items():
            f.value = str(it[k]) if it else ''
            f.disabled = it is None
        self.ly_which.value = (t('ly_top') if it['screen'] == 'top' else t('ly_bottom')) + f' #{self.ly_sel + 1}' if it else t('ly_pick')
        self.ly_which.color = (LY_TOP if it['screen'] == 'top' else LY_BOTTOM) if it else None
        self.ly_op.value = self.L.opacity_of(it) if it else 100
        self.ly_op.disabled = it is None
        self.ly_op_text.value = f'{self.L.opacity_of(it)}%' if it else ''

    def ly_place(self, idx):
        """one screen's rectangle and numbers on the page again, without building the rest (while it is dragged)"""
        it = self.ly_now()['screens'][idx]
        g, _body, label = self.ly_ctrls[idx]
        g.left, g.top, g.width, g.height = it['x'] * LY_K, it['y'] * LY_K, it['w'] * LY_K, it['h'] * LY_K
        label.value = self.ly_label(it)
        self.ly_fields_fill()
        self.update()

    def ly_pick(self, idx):
        if idx == self.ly_sel:
            return
        self.ly_sel = idx
        for i, (_g, body, _l) in enumerate(self.ly_ctrls):
            body.border = ft.border.all(3 if i == idx else 1, '#FFFFFF' if i == idx else ft.Colors.with_opacity(0.45, '#FFFFFF'))
        self.ly_fields_fill()
        self.update()

    def ly_grab(self, idx):
        self.ly_pick(idx)
        it = self.ly_now()['screens'][idx]
        self.ly_drag = {k: float(it[k]) for k in 'xywh'}  # (the pointer's own path: what is shown is this, snapped and fitted)

    def ly_move(self, idx, e):
        d, lay = self.ly_drag, self.ly_now()
        if not d or not lay:
            return
        d['x'] += e.delta_x / LY_K
        d['y'] += e.delta_y / LY_K
        it = lay['screens'][idx]
        c = dict(it, x=d['x'], y=d['y'])
        self.L.snap(c, [o for i, o in enumerate(lay['screens']) if i != idx])
        it.update(self.L.fit(c, keep=False))
        self.ly_place(idx)

    def ly_resize(self, idx, e):
        d, lay = self.ly_drag, self.ly_now()
        if not d or not lay:
            return
        L = self.L
        d['w'] += e.delta_x / LY_K
        d['h'] += e.delta_y / LY_K
        it = lay['screens'][idx]
        c = dict(it, w=d['w'], h=d['h'])
        L.snap(c, [o for i, o in enumerate(lay['screens']) if i != idx], moving=False)
        c['w'] = min(c['w'], L.W - it['x'])  # (the corner stays where it is: the screen grows down and to the right only)
        c['h'] = min(c['h'], L.H - it['y'])
        if self.ly_keep and L.height_for(it['screen'], c['w']) > L.H - it['y']:
            c['w'] = L.width_for(it['screen'], L.H - it['y'])
        it.update(L.fit(c, keep=self.ly_keep))
        self.ly_place(idx)

    def ly_drop(self):
        self.ly_drag = None
        self.ly_save()

    def ly_field(self, key, value):
        it = self.ly_item()
        if not it:
            return
        try:
            v = int(float(value))
        except ValueError:
            self.ly_fields_fill()
            self.update()
            return
        if v == it[key]:
            return
        it[key] = v
        if key == 'h' and self.ly_keep:
            it['w'] = self.L.width_for(it['screen'], v)
        self.L.fit(it, keep=self.ly_keep)
        self.ly_save()
        self.ly_draw()

    def ly_free_name(self):
        taken = {l['name'].lower() for l in self.ly} | {n.lower() for n in self.L.BUILT_IN}
        return next(f'Layout {n}' for n in range(1, 200) if f'layout {n}' not in taken)

    def ly_new(self, copy=False):
        L, cur = self.L, self.ly_now()
        if copy and cur:
            lay = {'name': L.clean_name(cur['name'][:19] + ' copy'), 'send': True, 'screens': [dict(s) for s in cur['screens']]}
        else:
            lay = {'name': self.ly_free_name(), 'send': True, 'screens': L.arrange([L.new_screen('top'), L.new_screen('bottom')], 'row')}
        self.ly.append(lay)
        self.ly_cur, self.ly_sel = len(self.ly) - 1, 0
        self.ly_save()
        self.ly_draw()

    def ly_open(self, i):
        self.ly_cur, self.ly_sel = i, 0
        self.ly_draw()

    def ly_delete(self, i):
        del self.ly[i]
        self.ly_cur = min(self.ly_cur or 0, len(self.ly) - 1) if self.ly else None
        self.ly_sel = 0
        self.ly_save()
        self.ly_draw()

    def ly_mark(self, lay, on):
        lay['send'] = bool(on)
        self.ly_save()
        self.ly_full.visible = sum(1 for l in self.ly if l['send'] and l['screens']) > self.L.MAX_SENT
        self.update()

    def ly_rename(self, value):
        lay = self.ly_now()
        if not lay or value == lay['name']:
            return
        lay['name'] = self.L.clean_name(value)
        self.ly_save()
        self.ly_draw()

    def ly_add(self, screen):
        lay = self.ly_now()
        if not lay:
            return
        if len(lay['screens']) >= self.L.MAX_SCREENS:
            self.toast(t('ly_max_screens', n=self.L.MAX_SCREENS), error=True)
            return
        lay['screens'].append(self.L.new_screen(screen, lay['screens']))
        self.ly_sel = len(lay['screens']) - 1
        self.ly_save()
        self.ly_draw()

    def ly_remove(self):
        lay = self.ly_now()
        if lay and self.ly_item():
            del lay['screens'][self.ly_sel]
            self.ly_save()
            self.ly_draw()

    def ly_front(self):
        lay, it = self.ly_now(), self.ly_item()
        if it:
            lay['screens'].remove(it)
            lay['screens'].append(it)
            self.ly_sel = len(lay['screens']) - 1
            self.ly_save()
            self.ly_draw()

    def ly_arrange(self, how):
        lay = self.ly_now()
        if lay and lay['screens']:
            self.L.arrange(lay['screens'], how)
            self.ly_save()
            self.ly_draw()

    def ly_center(self, across, down):
        it = self.ly_item()
        if it:
            self.L.center(it, across, down)
            self.ly_save()
            self.ly_draw()

    def ly_largest(self):
        it = self.ly_item()
        if it:
            it['w'], it['h'] = self.L.W, self.L.H
            self.L.center(self.L.fit(it, keep=True))
            self.ly_save()
            self.ly_draw()

    def ly_send(self, conn):
        """layouts.txt into every game the console has, with no build"""
        kind = conn.kind()
        games = self.s.get('m_games') or os.path.join(core.ROOT, 'games')
        lays = [dict(l) for l in self.ly]
        sent = []

        def go(_task):
            link = core.open_link(kind, self.s)
            try:
                names = sorted(n for n in os.listdir(games) if os.path.isfile(os.path.join(games, n, 'exheader.bin'))) if os.path.isdir(games) else []
                on = self.L.games_on(link, names)
                if not on:
                    raise RuntimeError(t('ly_send_none'))
                sent.append(self.L.send(link, on, lays, log=lambda s: self.out(s + '\n')))
            finally:
                link.close()
        self.run_task(t('ly_send_task'), [(t('ly_send_task'), 'fn', go)],
                      on_done=lambda: self.toast(t('ly_send_done', n=sent[0] if sent else 0, m=len(self.L.sent(lays)))))

    def build_ly_game_card(self):
        """the Game section's part: which of your layouts go with what is built"""
        self.ly_game_box = ft.Row([], spacing=8, wrap=True, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self.ly_game_refresh()
        return card(t('ly_game_title'), [self.ly_game_box], icon=ft.Icons.DASHBOARD_OUTLINED, subtitle=t('ly_game_desc'),
                    trailing=ft.TextButton(t('ly_game_edit'), icon=ft.Icons.EDIT_OUTLINED, on_click=lambda e: self.show('layouts')))

    def ly_game_refresh(self):
        if not hasattr(self, 'ly_game_box'):
            return
        lays = self.ly_all()
        self.ly_game_box.controls = [ft.Chip(label=ft.Text(l['name'], size=13), selected=l['send'], show_checkmark=True,
                                             on_select=lambda e, l=l: self.ly_game_mark(l, e.control.selected))
                                     for l in lays if l['screens']] or [soft(t('ly_game_none'), size=13)]

    def ly_game_mark(self, lay, on):
        lay['send'] = bool(on)
        self.ly_save()
        if 'layouts' in self.sections:
            self.ly_draw(update=False)
        self.update()

    # ---------------------------------------------------------------- 4. Texturas
    def build_textures(self):
        if not hasattr(self, 'conn_pickers'):
            self.conn_pickers = []
        conn = ConnectionPicker(self)
        self.conn_pickers.append(conn)
        self.tx_conn = conn
        self.tx_path = None      # the pack chosen on this PC
        self.tx_info = None      # texmods.probe of it, or {'error': ...}
        self.tx_state = None     # texmods.state of the console, once read
        self.tx_path_text = soft(t('tx_none'), size=13, expand=True, no_wrap=True, overflow=ft.TextOverflow.ELLIPSIS)
        self.tx_games = ft.Dropdown(label=t('tx_game'), dense=True, expand=True, text_size=13, options=[],
                                    on_change=lambda e: self.tx_game_picked(e.control.value))
        self.tx_tid = ft.TextField(label=t('tx_tid'), dense=True, width=220, border_radius=10, text_size=13,
                                   text_style=ft.TextStyle(font_family=MONO))
        self.tx_name = ft.TextField(label=t('tx_name'), dense=True, expand=True, border_radius=10, text_size=13)
        self.tx_after = ft.Checkbox(label=t('tx_activate_after'), value=True)
        self.tx_found = ft.Column([], spacing=8)
        self.tx_game_row = ft.Row([self.tx_games, self.tx_tid], spacing=12)
        self.tx_code_box = ft.Container(visible=False, padding=14, border_radius=12, bgcolor=ft.Colors.ERROR_CONTAINER)
        self.tx_send_btn = ft.FilledButton(t('tx_send'), icon=ft.Icons.UPLOAD, on_click=lambda e: self.tx_send(conn))
        self.tx_fill_games()
        add_card = card(t('tx_add_title'), [
            ft.Row([ft.OutlinedButton(t('tx_pick_file'), icon=ft.Icons.FOLDER_ZIP_OUTLINED,
                                      on_click=lambda e: self.pick_file(self.tx_pick, t('tx_pick_title'), core.MOD_EXTS)),
                    ft.OutlinedButton(t('tx_pick_dir'), icon=ft.Icons.FOLDER_OPEN_OUTLINED,
                                      on_click=lambda e: self.pick_dir(self.tx_pick, t('tx_pick_title'))),
                    self.tx_path_text], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            self.tx_found, self.tx_game_row, self.tx_code_box,
            ft.Row([self.tx_name], spacing=12),
            ft.Row([self.tx_after, ft.Container(expand=True), self.tx_send_btn], vertical_alignment=ft.CrossAxisAlignment.CENTER)],
            icon=ft.Icons.ADD_PHOTO_ALTERNATE_OUTLINED, subtitle=t('tx_add_desc'))
        self.tx_list = ft.Column([soft(t('tx_not_read'), size=13)], spacing=10)
        console_card = card(t('tx_console_title'), [self.tx_list], icon=ft.Icons.SD_STORAGE_OUTLINED, subtitle=t('tx_console_desc'),
                            trailing=ft.FilledTonalButton(t('tx_read'), icon=ft.Icons.REFRESH, on_click=lambda e: self.tx_read(conn)))
        info = ft.Container(note(t('tx_note'), ft.Icons.INFO_OUTLINE, ft.Colors.ON_TERTIARY_CONTAINER), padding=14, border_radius=12,
                            bgcolor=ft.Colors.TERTIARY_CONTAINER)
        if self.shot:  # example state: a made-up pack and console
            hd = core.tr('hd-textures', 'texturas-hd')
            self.tx_path = f'D:/3DS/mods/{hd}.7z'
            self.tx_name.value = hd
            self.tx_info = {'tids': [], 'textures': 1624, 'built': True}
            self.tx_state = {EXAMPLE_TID.upper(): {'stored': [core.tr('retro-textures', 'texturas-retro')], 'active': hd},
                             '000400000F800200': {'stored': [core.tr('test-pack', 'pack-de-prueba')], 'active': None}}
            self.tx_draw()
        self.tx_show()
        return ft.Column([heading(t('tx_title'), t('tx_sub')), info, conn.control, add_card, console_card], spacing=18)

    def tx_known(self):
        return example_known() if self.shot else core.known_games(self.s.get('m_games') or os.path.join(core.ROOT, 'games'))

    def tx_game_label(self, tid):
        name = self.tx_known().get(tid.lower(), (None, ''))[0]
        return name or t('sh_unknown')

    def tx_fill_games(self, only=None):
        known = self.tx_known()
        tids = [x.lower() for x in only] if only else list(known)
        self.tx_games.options = [ft.dropdown.Option(x, known.get(x, (t('sh_unknown'), ''))[0]) for x in tids]

    def tx_game_picked(self, tid):
        self.tx_tid.value = (tid or '').upper()
        self.update()

    def tx_pick(self, path):
        if not path:
            return
        self.tx_path, self.tx_info = path, None
        self.tx_name.value = __import__('texmods').default_name(path)
        self.tx_show()
        self.update()

        def read():
            import texmods
            try:
                self.tx_info = texmods.probe(path)
            except Exception as e:
                self.tx_info = {'error': str(e)}
            self.tx_show()
            self.update()
        threading.Thread(target=read, daemon=True).start()

    def tx_show(self):
        """the chosen pack: which game it is for (or the question), and whether part of it must go to the build"""
        info, p = self.tx_info, self.tx_path
        self.tx_path_text.value = p or t('tx_none')
        self.tx_path_text.tooltip = p
        found, ask = [], False
        self.tx_code_box.visible = False
        if p and info is None:
            found.append(ft.Row([ft.ProgressRing(width=16, height=16, stroke_width=2), soft(t('tx_reading'), size=13)], spacing=8))
        elif info and info.get('error'):
            found.append(ft.Text(t('mod_bad', why=info['error']), size=13, color=ft.Colors.ERROR))
        elif info:
            tids = [x for x in info['tids']]
            if info['textures']:
                found.append(soft(t('tx_count', n=info['textures']), size=13))
            else:
                found.append(ft.Text(t('tx_no_textures'), size=13, color=ft.Colors.ERROR))
            if len(tids) == 1:
                tid = tids[0].upper()
                self.tx_tid.value = tid
                found.append(ft.Row([chip(t('tx_found', name=self.tx_game_label(tid)), ft.Icons.CHECK_CIRCLE_OUTLINE),
                                     ft.Text(tid, size=12, font_family=MONO, color=ft.Colors.ON_SURFACE_VARIANT)], spacing=10))
            elif tids:
                ask = True
                self.tx_fill_games(tids)
                found.append(note(t('tx_found_many'), ft.Icons.HELP_OUTLINE, ft.Colors.PRIMARY))
            else:
                ask = True
                self.tx_fill_games()
                found.append(note(t('tx_ask_game'), ft.Icons.HELP_OUTLINE, ft.Colors.PRIMARY))
            if info['built']:
                body = [ft.Row([ft.Icon(ft.Icons.CODE, size=18, color=ft.Colors.ON_ERROR_CONTAINER),
                                ft.Text(t('tx_code_title'), size=14, weight=ft.FontWeight.W_600, color=ft.Colors.ON_ERROR_CONTAINER)], spacing=8),
                        ft.Text(t('tx_code'), size=12.5, color=ft.Colors.ON_ERROR_CONTAINER)]
                if info['textures']:
                    body.append(ft.Text(t('tx_code_also'), size=12.5, color=ft.Colors.ON_ERROR_CONTAINER))
                body.append(ft.Row([ft.FilledButton(t('tx_add_build'), icon=ft.Icons.BUILD_OUTLINED, on_click=lambda e: self.tx_to_build())],
                                   alignment=ft.MainAxisAlignment.END))
                self.tx_code_box.content = ft.Column(body, spacing=8)
                self.tx_code_box.visible = True
        self.tx_found.controls = found
        self.tx_game_row.visible = ask
        ok = bool(info and not info.get('error') and info.get('textures'))
        self.tx_send_btn.disabled = not ok
        self.tx_name.disabled = not ok
        self.tx_after.disabled = not ok

    def tx_to_build(self):
        tid = (self.tx_tid.value or '').strip().lower()
        self.add_mod(self.tx_path)
        mine = ((self.game or {}).get('title_id') or '').lower()
        self.toast(t('tx_added_build') if not tid or tid == mine else t('tx_added_other', tid=tid.upper()))
        self.show('juego')

    def tx_task(self, conn, what, work, reread=True):
        """work(link, log, progress) on the console, then the list read again"""
        kind = conn.kind()

        def go(task):
            import texmods
            link = core.open_link(kind, self.s)
            try:
                work(texmods, link, self.out, lambda d, n: self.status_set(what + '…', f'{d} / {n}' if n < 100000 else
                                                                         f'{core.size_text(d)} / {core.size_text(n)}', d / max(n, 1)))
                if reread:
                    self.tx_state = texmods.state(link)
            finally:
                link.close()
            self.tx_draw()
        self.run_task(what, [(what, 'fn', go)])

    def tx_send(self, conn):
        tid = (self.tx_tid.value or '').strip().lower().removeprefix('0x')
        if not (self.tx_info and self.tx_info.get('textures')):
            self.toast(t('tx_need_pack'), error=True)
            return
        if not core.re.fullmatch(r'[0-9a-f]{16}', tid):
            self.toast(t('tx_need_tid'), error=True)
            return
        import texmods
        name, path, on = texmods.pack_name(self.tx_name.value or 'pack'), self.tx_path, self.tx_after.value

        def work(tm, link, log, prog):
            tm.send(link, path, tid, name, log, prog)
            if on:
                tm.activate(link, tid, name, log, prog)
        self.tx_task(conn, t('step_tx_send'), work)

    def tx_read(self, conn):
        self.tx_task(conn, t('step_tx_read'), lambda tm, link, log, prog: None)

    def tx_on(self, tid, name):
        if self.tx_conn.kind() == 'ttx':
            self.out(t('tx_ttx_slow'))
        self.tx_task(self.tx_conn, t('step_tx_on'), lambda tm, link, log, prog: tm.activate(link, tid, name, log, prog))

    def tx_off(self, tid):
        if self.tx_conn.kind() == 'ttx':
            self.out(t('tx_ttx_slow'))
        self.tx_task(self.tx_conn, t('step_tx_off'), lambda tm, link, log, prog: tm.deactivate(link, tid, log, prog))

    def tx_delete(self, tid, name):
        self.confirm(t('tx_delete_title'), t('tx_delete_q', name=name),
                     lambda: self.tx_task(self.tx_conn, t('step_tx_delete'), lambda tm, link, log, prog: tm.remove(link, tid, name)))

    def tx_draw(self):
        """the console's packs, a block for each game"""
        st = self.tx_state
        if st is None:
            self.tx_list.controls = [soft(t('tx_not_read'), size=13)]
            return
        if not st:
            self.tx_list.controls = [soft(t('tx_empty'), size=13)]
            return
        blocks = []
        for tid in sorted(st, key=lambda x: self.tx_game_label(x).lower()):
            g = st[tid]
            rows = [ft.Row([ft.Text(self.tx_game_label(tid), size=14, weight=ft.FontWeight.W_600),
                            ft.Text(tid, size=12, font_family=MONO, color=ft.Colors.ON_SURFACE_VARIANT)], spacing=10,
                           vertical_alignment=ft.CrossAxisAlignment.CENTER)]
            if g['active'] is not None:
                label = g['active'] or t('tx_by_hand')
                rows.append(ft.Row([ft.Icon(ft.Icons.CHECK_CIRCLE, size=18, color=ft.Colors.PRIMARY),
                                    ft.Text(label, size=13, expand=True), chip(t('tx_active'), bg=ft.Colors.PRIMARY_CONTAINER,
                                                                             color=ft.Colors.ON_PRIMARY_CONTAINER),
                                    ft.OutlinedButton(t('tx_off'), icon=ft.Icons.TOGGLE_OFF_OUTLINED, on_click=lambda e, x=tid: self.tx_off(x))],
                                   spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER))
            for name in g['stored']:
                rows.append(ft.Row([ft.Icon(ft.Icons.INVENTORY_2_OUTLINED, size=18, color=ft.Colors.ON_SURFACE_VARIANT),
                                    ft.Text(name, size=13, expand=True),
                                    ft.FilledTonalButton(t('tx_on'), icon=ft.Icons.TOGGLE_ON_OUTLINED,
                                                         on_click=lambda e, x=tid, n=name: self.tx_on(x, n)),
                                    ft.IconButton(ft.Icons.DELETE_OUTLINE, tooltip=t('tx_delete'), icon_size=18,
                                                  on_click=lambda e, x=tid, n=name: self.tx_delete(x, n))],
                                   spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER))
            blocks.append(ft.Container(ft.Column(rows, spacing=6), padding=12, border_radius=12, bgcolor=SURF,
                                       border=ft.border.all(1, ft.Colors.with_opacity(0.6, ft.Colors.OUTLINE_VARIANT))))
        self.tx_list.controls = blocks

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
        self.lang_seg = ft.SegmentedButton(selected={LANG}, allow_empty_selection=False, show_selected_icon=True,
                                           segments=[ft.Segment(code, label=ft.Text(name)) for code, name in LANGS],
                                           on_change=lambda e: self.set_lang(next(iter(e.control.selected))))
        look = card(t('set_look'), [ft.Text(t('set_theme'), size=14), self.theme_seg,
                                    ft.Row([ft.Icon(ft.Icons.TRANSLATE, size=18, color=ft.Colors.ON_SURFACE_VARIANT),
                                            ft.Text(t('set_lang'), size=14)], spacing=8),
                                    self.lang_seg, soft(t('set_lang_desc'), size=12)], icon=ft.Icons.PALETTE_OUTLINED)

        def seg(key, choices):
            return ft.SegmentedButton(selected={self.s.get(key)}, allow_empty_selection=False, show_selected_icon=False,
                                      segments=[ft.Segment(v, label=ft.Text(l)) for v, l in choices],
                                      on_change=lambda e: self.default_changed(key, next(iter(e.control.selected))))
        defaults = card(t('set_defaults'), [
            ft.Row([ft.Text(t('target_title'), size=14, width=120), seg('m_target', [('switch', t('target_switch')), ('switch2', t('target_switch2'))])],
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Row([ft.Text(t('renderer_title'), size=14, width=120),
                    seg('m_backend', [('both', t('renderer_both_short')), ('deko3d', 'deko3d'), ('gl', 'OpenGL')])],
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Row([ft.Text(t('shaders_title'), size=14, width=120),
                    ft.Switch(label=t('shaders_switch'), value=bool(self.s.get('m_shaders', True)),
                              on_change=lambda e: self.default_changed('m_shaders', e.control.value))], vertical_alignment=ft.CrossAxisAlignment.CENTER),
            ft.Row([ft.Text(t('start_title'), size=14, width=120),
                    seg('m_start_view', [('banner', t('start_banner')), ('icon', t('start_icon'))])],
                   vertical_alignment=ft.CrossAxisAlignment.CENTER),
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
        elif key == 'm_start_view' and hasattr(self, 'sv_seg'):
            self.sv_seg.selected = {value}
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
                                                ft.Segment('ttx', label=ft.Text(t('conn_ttx')), icon=ft.Icon(ft.Icons.BOLT)),
                                                ft.Segment('folder', label=ft.Text(t('conn_folder')), icon=ft.Icon(ft.Icons.FOLDER_OUTLINED))],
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
        self.dest_name = soft('', size=12)
        self.dest_row = ft.Row([ft.TextButton(t('conn_folder_pick'), icon=ft.Icons.FOLDER_OPEN_OUTLINED,
                                              on_click=lambda e: app.pick_dir(self.dest_picked, t('conn_folder'))),
                                ft.Container(self.dest_name, expand=True)], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self.result = ft.Row([], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)
        self.control = card(t('conn_title'), [self.seg, self.desc, self.sd_row, self.ftp_row, self.ttx_row, self.dest_row,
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

    def dest_picked(self, p):
        if p:
            self.app.set('m_dest', p)
        self.refresh()

    def refresh(self, scan=False, update=True):
        s = self.app.s
        kind = self.kind()
        self.seg.selected = {kind}
        self.desc.controls[1].value = t('conn_' + kind + '_desc')
        self.sd_row.visible, self.ftp_row.visible, self.ttx_row.visible = kind == 'sd', kind == 'ftp', kind == 'ttx'
        self.dest_row.visible = kind == 'folder'
        self.dest_name.value = s.get('m_dest') or t('conn_folder_none')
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
EXAMPLE_TID = '000400000F800100'


def example_name():
    return core.tr('My 3DS game', 'Mi juego de 3DS')


def example_short():
    return core.tr('mygame', 'mijuego')


def example_dump():
    return core.tr('D:/3DS/my-game.3ds', 'D:/3DS/mi-juego.3ds')


def example_user():
    return core.tr('C:/Users/you', 'C:/Users/tu')


def example_settings():
    return {
        'devkitpro': 'C:/devkitPro', 'm_games': 'C:/3ds-nx/games', 'm_work': '', 'm_3ds_keys': f'{example_user()}/.3ds',
        'keys': f'{example_user()}/.3ds-nx/prod.keys', 'hacbrewpack': 'C:/3ds-nx/third_party/nxtools/hacbrewpack.exe',
        'hbloader': 'C:/3ds-nx/third_party/nxtools/nx-hbloader', 'm_source': example_dump(), 'm_name': example_short(),
        'm_update': core.tr('D:/3DS/my-game (update).cia', 'D:/3DS/mi-juego (update).cia'), 'm_dlc': '', 'm_mod': '',
        'm_target': 'switch', 'm_backend': 'both', 'm_shaders': True, 'm_jobs': os.cpu_count() or 8, 'm_link': 'sd', 'm_sd': 'I:',
        'ftp_host': '192.168.1.20', 'ftp_port': '5000', 'm_ttx_host': '192.168.1.20', 'm_ttx_port': '28302',
        'm_ready': f'C:/3ds-nx/build_switch/{example_short()}/sd', 'm_log_open': True, 'm_theme': 'system', 'm_sh_file': '',
    }


def example_requirements():
    tr = core.tr
    ok = lambda n, use, d: (n, use, True, d, [])  # noqa: E731
    opt, build, nsp = tr(' (optional)', ' (opcional)'), tr('building', 'compilar'), tr('the NSP', 'el NSP')
    pick = tr('Choose file…', 'Elegir archivo…')
    return [ok(tr('Python 3.10 or newer', 'Python 3.10 o más nuevo'), tr('everything', 'todo'), sys.version.split()[0]),
            ok('devkitPro (devkitA64)', build, 'C:/devkitPro/devkitA64/bin/aarch64-none-elf-gcc.exe'),
            ok(tr('libnx and switch-tools', 'libnx y switch-tools'), build, 'ok'), ok('switch-mesa, libdrm_nouveau, glad (OpenGL)', build, 'ok'),
            ok(tr('deko3d and uam (come with 3ds-nx)', 'deko3d y uam (vienen con 3ds-nx)'), tr('the deko3d renderer', 'el renderer deko3d'), 'ok'),
            ok(tr('C++ compiler for this PC (g++)', 'Compilador de C++ para esta PC (g++)'), tr("deko3d's shaders", 'los shaders de deko3d'),
               'C:/devkitPro/msys2/usr/bin/g++.exe'),
            ok('ounce-devkit' + opt, tr('the Switch 2 NRO', 'el NRO de Switch 2'), 'ok'),
            ok('Pillow' + opt, tr("the game's icon", 'el ícono del juego'), 'ok'),
            ('hacBrewPack' + opt, nsp, False, 'C:/3ds-nx/third_party/nxtools/hacbrewpack.exe',
             [(tr('How to get it', 'Cómo obtenerlo'), ('none',)), (pick, ('none',)), (tr('Page', 'Página'), ('url', ''))]),
            ok('nx-hbloader' + opt, nsp, 'C:/3ds-nx/third_party/nxtools/nx-hbloader'),
            (tr("Your console's prod.keys", 'prod.keys de tu consola') + opt, nsp, False, f'{example_user()}/.3ds-nx/prod.keys',
             [(tr('Get from the console by FTP', 'Traer de la consola por FTP'), ('none',)), (pick, ('none',)), ('Lockpick_RCM', ('url', ''))]),
            ok(tr('3DS system files', 'Archivos de sistema del 3DS') + opt,
               tr('games that use the shared font or Miis', 'los juegos que usan la fuente o los Mii'), tr('7 imported', '7 importados'))]


def example_drives():
    return [('I:\\', 'SWITCH SD')]


def example_layouts():
    return [{'name': core.tr('Stacked', 'Apiladas'), 'send': True,
             'screens': [{'screen': 'top', 'x': 240, 'y': 0, 'w': 800, 'h': 480}, {'screen': 'bottom', 'x': 480, 'y': 480, 'w': 320, 'h': 240}]},
            {'name': core.tr('Map on the left', 'Mapa a la izquierda'), 'send': True,
             'screens': [{'screen': 'bottom', 'x': 0, 'y': 204, 'w': 416, 'h': 312}, {'screen': 'top', 'x': 416, 'y': 100, 'w': 864, 'h': 518}]},
            {'name': core.tr('Two players', 'Dos jugadores'), 'send': False,
             'screens': [{'screen': 'top', 'x': 0, 'y': 0, 'w': 640, 'h': 384}, {'screen': 'top', 'x': 640, 'y': 0, 'w': 640, 'h': 384},
                         {'screen': 'bottom', 'x': 416, 'y': 384, 'w': 448, 'h': 336}]}]


def example_known():
    return {EXAMPLE_TID.lower(): (example_name(), ''), '000400000f800200': (core.tr('Another 3DS game', 'Otro juego de 3DS'), ''),
            '000400000f800300': (core.tr('A third game', 'Un tercer juego'), '')}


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
    return {'kind': 'dump', 'path': example_dump(), 'name': example_name(), 'publisher': core.tr('Your publisher', 'Tu editor'),
            'title_id': EXAMPLE_TID, 'icon': example_icon(), 'encrypted': False, 'error': '', 'short': example_short(),
            'extracted': False}, example_short()


def apply_example_state(app, section):
    g, short = example_game()
    app.game = g
    app.s['m_name'] = short
    app.s['m_source'] = example_dump()
    app.extras = {'update': app.s['m_update']}
    mods = [core.tr('D:/3DS/mods/my-code-mod.7z', 'D:/3DS/mods/mi-mod-de-codigo.7z'), core.tr('D:/3DS/mods/hd-textures.zip', 'D:/3DS/mods/texturas-hd.zip')]
    app.s['m_mods'] = mods
    app.mod_info[(mods[0], EXAMPLE_TID)] = {'ok': True, 'error': '', 'card': [],
                                            'built': ['code.bps', 'exheader', core.tr('3 versions: the one made for your game is used',
                                                                                      '3 versiones: se usa la hecha para tu juego')]}
    app.mod_info[(mods[1], EXAMPLE_TID)] = {'ok': True, 'error': '', 'built': [],
                                            'card': [core.tr(f'texture pack: 1624 files → 3ds-nx/textures/{EXAMPLE_TID}',
                                                             f'texture pack: 1624 archivos → 3ds-nx/textures/{EXAMPLE_TID}')]}
    app.ready = app.s['m_ready']
    app.last_shaders = (1843, 1843)
    for line in ['=== ' + t('build_what', name=short), '> python -u tools/switch/build_switch.py games/' + short + ' --backend both --target switch',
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
        app.st_words = lambda: (t('done'), t('done_took', took='6 min 41 s'))
        app.status_set(*app.st_words(), 1.0, '')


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
    ap.add_argument('--lang', choices=('en', 'es'), default='en', help='(--screenshot) the language, English by default')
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
        app = App(page, shot, args.lang if shot else None)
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
