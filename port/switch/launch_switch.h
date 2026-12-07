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
    unsigned r3_layouts;  // the screen layouts R3 goes through, a bit each (frontend_switch.cpp's layouts); never 0
};
// the options of a game that never changed one: what "Restore default options" sets
Options defaults();
enum class Result {
    Start,  // start the game in this NRO
    Leave,  // another renderer's NRO was chosen: end, and the Homebrew loader starts it
    Quit,   // B: back to the Homebrew menu without starting
};
// game: the game's short name (RECOMP_GAME_NAME), for its file of options. o: in, switch.txt's (for keys the game's file lacks) with the
// game's own precise; out, the game's.
Result run(const char *game, Options &o, int argc, char **argv);
// the game's options into its file (the in-game menu's changes). reset_screen: the renderer and "show this screen" back to their
// defaults too (Restore default options)
void save_options(const char *game, const Options &o, bool reset_screen = false);
}  // namespace launch
