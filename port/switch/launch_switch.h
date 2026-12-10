// launch_switch.cpp: the screen before the game starts, and each game's own options (sdmc:/3ds-nx/launch/<game>.txt)
#pragma once

namespace launch {
// Every option the two menus show (this screen and the in-game one) is the game's own, kept in sdmc:/3ds-nx/launch/<game>.txt. A key a
// game's file doesn't have yet starts from switch.txt's value (what every game started with before), else from defaults().
struct Options {
    int res_handheld, res_docked, layout;
    bool show_fps;
    bool soft;  // renderer = soft: the software rasterizer. Changed only where it is one of the renderers shown (Switch 2)
    // "precise" on vertex positions (gl_backend.cpp's dk_precise): in, the game's own choice (its render.txt); out, the one to use
    int precise;  // 0 off, 1 on, 2 exact another way (render.txt only)
    int precise_choice;  // the player's: -1 the game's own, 0 off, 1 on (the in-game menu's Advanced; takes effect at the next start)
    bool gpu_effects;    // frame copies into textures on the GPU (gl_backend.cpp's gl_set_effects); off: through memory, slower, exact
    int gpu_vs;          // vertex programs: 1 on the GPU, 0 on the CPU (2: on the GPU, each checked once: switch.txt only)
    bool shader_bar;     // a bar at the bottom while shaders are made during the game
    // readings under the frame rate while the game plays (the in-game menu's Advanced): the resolution; the clocks and their load.
    // (The clock_* keys of 2026-12-08, the console's clocks for this game, are not read: nothing here changes a clock.)
    bool show_res, show_stats;
    int log_level;  // the log: 0 crashes only, 1 normal, 2 detailed (rt.h's rt_log_set_level; the in-game menu's Advanced)
    unsigned r3_layouts;  // the screen layouts R3 goes through, a bit each (frontend_switch.cpp's layouts); never 0
    // The game's language (3DS numbers: 0 Japanese, 1 English, ... 11 Chinese (traditional)); -1 the console's. language_known: this
    // file has it (else the game's settings.ini says, as before this screen had it). in: languages, the ones the game's regions have (a
    // bit each), and console_language, the console's own as a 3DS number (-1 none)
    int language;
    bool language_known;
    unsigned languages;
    int console_language;
    // The save slot (1-9; runtime's kernel::g_save_slot), chosen only here, before the game starts. in: slots_used, the slots with a
    // save (bit n for slot n)
    int save_slot;
    unsigned slots_used;
    // The 3DS's local wireless play with other consoles (localplay_switch.cpp): 0 off, 1 the console's own local wireless, 2 consoles
    // on the same network. Read when the game starts.
    int local_play;
    // The top screen drawn once a frame when the game draws it for each eye (gsp.cpp's one eye): 0 as the game does, 1 one eye.
    int one_eye;
    // The console the game is told it runs on: 0 a 3DS, 1 a New 3DS (a game that only reads the second stick there then does; it may
    // also turn its New 3DS extras on). Read when the game starts.
    int new_3ds;
    // What the screen before the game shows: 0 the game's 3D banner, moving (the game's icon when it has none), 1 the game's icon.
    // Either way the banner's jingle plays.
    int start_view;
};
// The start_view of a game that never chose: the builder's choice for this game (build_switch.py --start-view; frontend_switch.cpp
// has it, the one file compiled for each game)
extern int default_start_view;
// the options of a game that never changed one: what "Restore default options" sets
Options defaults();
enum class Result {
    Start,  // start the game in this NRO
    Leave,  // another renderer's NRO was chosen: end, and the Homebrew loader starts it
    Quit,   // B: back to the Homebrew menu without starting
};
// game: the game's short name (RECOMP_GAME_NAME), for its file of options. game_dir: its files' folder (the banner and the icon). o: in, switch.txt's (for keys the game's file lacks) with the
// game's own precise; out, the game's.
Result run(const char *game, const char *game_dir, Options &o, int argc, char **argv);
// the game's options into its file (the in-game menu's changes). reset_screen: the renderer and "show this screen" back to their
// defaults too (Restore default options)
void save_options(const char *game, const Options &o, bool reset_screen = false);
}  // namespace launch
