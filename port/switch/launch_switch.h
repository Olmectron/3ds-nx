// launch_switch.cpp: the screen before the game starts
#pragma once

namespace launch {
struct Options {  // switch.txt's, shown and changed there
    int res_handheld, res_docked, layout;
    bool show_fps;
    bool soft;  // renderer = soft: the software rasterizer. Changed only where it is one of the renderers shown (Switch 2)
};
enum class Result {
    Start,  // start the game in this NRO
    Leave,  // another renderer's NRO was chosen: end, and the Homebrew loader starts it
    Quit,   // B: back to the Homebrew menu without starting
};
// game: the game's short name (RECOMP_GAME_NAME), for its file of choices, sdmc:/3ds-nx/launch/<game>.txt
Result run(const char *game, Options &o, int argc, char **argv);
}  // namespace launch
