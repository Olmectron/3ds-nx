// Screen sharing with another console (share_switch.cpp): Toronja's GameShare protocol, so toronja-link.nro is the receiver.
#pragma once
#include <cstddef>
#include <cstdint>

namespace share {
enum { OFF = 0, NETWORK = 1, WIRELESS = 2 };  // the network the console is on; a local wireless network this console makes (LDN)

void start(int mode);  // (again while running: restarts with the new mode)
void stop();
int state();  // 0 off, 1 waiting for a receiver, 2 one is connected, 3 couldn't start

// The GPU thread, once a frame: a receiver is due a picture of *screen (0 top 400x240, 1 bottom 320x240, 2 both in 400x480, the top
// above and the bottom centred under it). It answers every true with submit_frame (rgba null: it couldn't), rows bottom to top.
bool wants_frame(int *screen);
void submit_frame(const uint8_t *rgba, int w, int h, int screen);

// The receiver's pad: buttons as bits A B X Y Up Down Left Right L R + - ZL ZR L3 R3, sticks as libnx has them, the touch in the
// bottom screen's 320x240. False with none connected or none heard from for half a second. A touch or press that began a moment ago is
// in it however soon it ended over there, so a quick tap lasts long enough here for the game to see it (share_switch.cpp's MIN_TOUCH).
struct Pad {
    uint32_t buttons;
    int16_t lx, ly, rx, ry;
    bool touching;
    uint16_t tx, ty;
};
bool remote_pad(Pad &out);
bool take_menu_request();  // the receiver asked for this console's menu
int take_layout_request(); // -1 none; 0 this console's own layout, 1 top only, 2 bottom only
int take_fps_request();    // -1 none; 0 or 1: this console's frame rate counter
void set_status(uint32_t game_fps, bool fps_counter, int layout);

void audio(const int16_t *stereo, size_t frames);  // the game's sound as it's mixed, 32728 Hz (any thread)
}  // namespace share
