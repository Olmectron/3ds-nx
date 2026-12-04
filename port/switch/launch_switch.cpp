// The screen before the game starts: a few settings, and the renderer. Each build knows its own renderer (RENDERER_ID, which
// tools/switch/build_switch.py passes to this file alone):
//   Switch: deko3d (<game>-dk.nro, the faster) or OpenGL through Mesa (<game>.nro, the more compatible), each its own NRO. The screen
//           only says which one this is: the player picks the NRO in the Homebrew Menu, so there is nothing to choose here.
//   Switch 2: the GPU (OpenGL through Mesa's Zink on OunceVK's Vulkan, <game>-switch2.nro: the console's only OpenGL driver) or the
//           runtime's own software rasterizer on the CPU, a mode of this same NRO (Options::soft): chosen here.
// "Show at start: No" skips this screen from then on; holding B while the game starts shows it again.
//
// Kept in sdmc:/3ds-nx/launch/<game>.txt ("renderer = deko3d|opengl" on a Switch, "zink|software" on a Switch 2; "show = 0|1"); the
// other settings are switch.txt's, the same as the in-game menu's (R3). Drawn in software into the window's own framebuffer, which is let
// go before the GPU renderer takes the window.
#include <switch.h>

#include <sys/stat.h>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "launch_switch.h"

extern "C" const u8 default_font_bin[];  // libnx's console font: 16x16, a bit a pixel
extern "C" u32 __nx_applet_exit_mode;    // frontend_switch.cpp: 1, the applet manager's exit (0: back to the Homebrew loader)

#ifndef RENDERER_ID
#define RENDERER_ID "gl"  // (a build that doesn't say: OpenGL's)
#endif

namespace launch {
namespace {
// colours 0xAABBGGRR (the framebuffer's RGBA_8888, little-endian)
constexpr u32 C_BG = 0xff1a1412u, C_CARD = 0xff2a2220u, C_CARD_HI = 0xff3d302cu, C_TEXT = 0xffeeeeeeu, C_DIM = 0xff9e9e9eu,
              C_PRIMARY = 0xffffa64fu /* (79, 166, 255): blue */, C_ACCENT = 0xff7ad2ffu /* (255, 210, 122): amber */,
              C_GREEN = 0xff8cd681u, C_LINE = 0xff3a3a3au, C_BAR = 0xff241d1au;

// This console's renderers, the first the fastest. id: RENDERER_ID of the build that is it. mode: a mode of any NRO (the software
// rasterizer: Options::soft), the only kind chosen here. saved: its name in the launch file.
struct Renderer {
    const char *id;
    bool mode;
    const char *saved, *label, *description;
    u32 colour;
};
#ifdef __SWITCH2__
constexpr Renderer k_renderers[] = {
    {"gl", false, "zink", "GPU  (OpenGL on Vulkan)",
     "OpenGL by Zink on the console's Vulkan: fast. New: a few glitches.", C_ACCENT},
    {"soft", true, "software", "CPU  (software)",
     "The 3DS's own rules on the CPU, at 1x: slower, no GPU driver.", C_GREEN},
};
constexpr const char *k_saved_note = "zink: the GPU, faster; software: the CPU, slower, no GPU driver";
#else
constexpr Renderer k_renderers[] = {
    {"dk", false, "deko3d", "deko3d  (fast)", "The highest frame rate. Newer: a few games may still show small glitches.", C_ACCENT},
    {"gl", false, "opengl", "OpenGL  (compatible)", "Slower, but the most tested: the safest choice when a game misbehaves.", C_GREEN},
};
constexpr const char *k_saved_note = "deko3d: faster; opengl: slower, the most compatible";
#endif
constexpr int k_count = (int)(sizeof k_renderers / sizeof k_renderers[0]);
int self_index() {
    for (int i = 0; i < k_count; i++)
        if (!strcmp(k_renderers[i].id, RENDERER_ID)) return i;
    return 0;
}
const int k_self = self_index();

struct Canvas {
    u32 *px;
    u32 stride;
    void rect(int x, int y, int w, int h, u32 c) {
        for (int j = std::max(0, y); j < std::min(720, y + h); j++) {
            u32 *row = px + (size_t)j * stride;
            for (int i = std::max(0, x); i < std::min(1280, x + w); i++) row[i] = c;
        }
    }
    // a rectangle with rounded corners (radius r), as Material's cards and buttons
    void round_rect(int x, int y, int w, int h, int r, u32 c) {
        for (int j = 0; j < h; j++) {
            int inset = 0;
            const int dy = j < r ? r - j : j >= h - r ? j - (h - r - 1) : 0;
            if (dy) {
                while (inset < r && (r - inset) * (r - inset) + dy * dy > r * r) inset++;
            }
            rect(x + inset, y + j, w - 2 * inset, 1, c);
        }
    }
    int text(int x, int y, const char *s, u32 c, int scale = 1) {
        for (; *s; s++, x += 16 * scale) {
            const u16 *g = (const u16 *)default_font_bin + 16 * (u8)*s;
            for (int j = 0; j < 16; j++)
                for (int i = 0; i < 16; i++)
                    if (g[j] & (0x8000 >> i)) rect(x + i * scale, y + j * scale, scale, scale, c);
        }
        return x;
    }
};
int text_w(const std::string &s, int scale = 1) { return (int)s.size() * 16 * scale; }

// s in lines of at most `width` pixels, broken at spaces (a word longer than a line is cut)
std::vector<std::string> wrap(const char *s, int width) {
    const size_t most = std::max(1, width / 16);
    std::vector<std::string> lines;
    std::string line, word;
    auto put = [&](std::string w) {
        while (w.size() > most) lines.push_back(w.substr(0, most)), w.erase(0, most);
        if (line.empty()) line = w;
        else if (line.size() + 1 + w.size() <= most) line += " " + w;
        else lines.push_back(line), line = w;
    };
    for (const char *p = s;; p++) {
        if (*p && *p != ' ') { word += *p; continue; }
        if (!word.empty()) put(word), word.clear();
        if (!*p) break;
    }
    if (!line.empty()) lines.push_back(line);
    return lines;
}

// the game's title from this NRO's own NACP (its asset section), or "" (an NRO without one)
std::string nacp_title(const std::string &self) {
    FILE *f = fopen(self.c_str(), "rb");
    if (!f) return "";
    std::string title;
    u32 size = 0;
    struct {
        u32 magic, version;
        u64 icon_off, icon_size, nacp_off, nacp_size;
    } as{};
    if (!fseek(f, 0x18, SEEK_SET) && fread(&size, 4, 1, f) == 1 && !fseek(f, size, SEEK_SET) && fread(&as, sizeof as, 1, f) == 1 &&
        as.magic == 0x54455341u /* ASET */ && as.nacp_size >= 0x3000) {
        char name[0x201] = {};
        for (int lang = 0; lang < 16 && !name[0]; lang++)
            if (fseek(f, (long)(size + as.nacp_off + lang * 0x300), SEEK_SET) || fread(name, 1, 0x200, f) != 0x200) break;
        title = name;
    }
    fclose(f);
    return title;
}

struct Saved {
    int renderer = -1;  // k_renderers' index; -1: none saved
    bool show = true;
};
std::string saved_path(const char *game) { return std::string("sdmc:/3ds-nx/launch/") + game + ".txt"; }
Saved read_saved(const char *game) {
    Saved s;
    if (FILE *f = fopen(saved_path(game).c_str(), "r")) {
        char line[128], key[32], val[64];
        while (fgets(line, sizeof line, f))
            if (sscanf(line, " %31[a-z_] = %63[^\r\n ]", key, val) == 2) {
                if (!strcmp(key, "renderer")) {
                    for (int i = 0; i < k_count; i++)
                        if (!strcmp(val, k_renderers[i].saved)) s.renderer = i;  // (another console's name: none saved)
                } else if (!strcmp(key, "show")) s.show = atoi(val) != 0;
            }
        fclose(f);
    }
    return s;
}
void write_saved(const char *game, const Saved &s) {
    mkdir("sdmc:/3ds-nx", 0777);
    mkdir("sdmc:/3ds-nx/launch", 0777);
    if (FILE *f = fopen(saved_path(game).c_str(), "w")) {
        fprintf(f, "# the screen before the game (hold B while it starts to see it when it's off)\n"
                   "# %s\nrenderer = %s\n# 1: shown at start\nshow = %d\n",
                k_saved_note, k_renderers[s.renderer >= 0 ? s.renderer : k_self].saved, (int)s.show);
        fclose(f);
    }
}

enum Row { R_RENDERER, R_RES_HANDHELD, R_RES_DOCKED, R_LAYOUT, R_FPS, R_SHOW, R_START, R_COUNT };
const char *k_layouts[] = {"Side by side", "Large top", "Large bottom", "Top only"};
}  // namespace

Result run(const char *game, Options &o, int argc, char **argv) {
    const std::string self = argc > 0 && argv[0] ? argv[0] : "";
    for (int i = 1; i < argc; i++)
        if (!strcmp(argv[i], "--launched")) return Result::Start;  // (chosen on the other one's screen a moment ago)
    // what this NRO can run as: itself, and its modes (Switch 2's software rasterizer)
    bool there[k_count];
    int choices = 0, soft = -1;
    for (int i = 0; i < k_count; i++) {
        there[i] = i == k_self || k_renderers[i].mode;
        choices += there[i];
        if (k_renderers[i].mode) soft = i;
    }
    Saved saved = read_saved(game);
    // none saved: the one this NRO is (or the software rasterizer, when switch.txt already says renderer = soft)
    if (saved.renderer < 0) saved.renderer = soft >= 0 && o.soft ? soft : k_self;
    if (!there[saved.renderer]) saved.renderer = k_self;
    auto apply = [&] {
        if (soft >= 0) o.soft = saved.renderer == soft;
    };

    PadState pad;
    padInitializeAny(&pad);
    bool b_held = false;
    for (int i = 0; i < 6; i++) {  // (the controllers' first states take a few frames to arrive)
        svcSleepThread(16000000ull);
        padUpdate(&pad);
        b_held |= (padGetButtons(&pad) & HidNpadButton_B) != 0;
    }
    if (!saved.show && !b_held) {
        apply();
        return Result::Start;
    }

    std::string title = nacp_title(self);
    if (title.empty()) title = game;
    if (title.size() > 34) title = title.substr(0, 33) + "~";

    Framebuffer fb;
    if (R_FAILED(framebufferCreate(&fb, nwindowGetDefault(), 1280, 720, PIXEL_FORMAT_RGBA_8888, 2))) return Result::Start;
    framebufferMakeLinear(&fb);
    int sel = R_START;
    const int first = choices > 1 ? R_RENDERER : R_RES_HANDHELD;  // (a renderer row with nothing to choose only says which one this is)
    const int x = 160, w = 960, row_h = 58, top = 120, line_h = 22;
    std::vector<std::string> about[k_count];
    size_t most_lines = 1;
    for (int i = 0; i < k_count; i++) about[i] = wrap(k_renderers[i].description, w - 56), most_lines = std::max(most_lines, about[i].size());
    const int extra = 6 + line_h * (int)most_lines;  // the renderer card's room for its description, the same for every renderer
    Result out = Result::Start;
    bool done = false;
    while (!done && appletMainLoop()) {
        padUpdate(&pad);
        const u64 down = padGetButtonsDown(&pad);
        const int step = down & (HidNpadButton_Left | HidNpadButton_StickLLeft) ? -1
                         : down & (HidNpadButton_Right | HidNpadButton_StickLRight | HidNpadButton_A) ? 1 : 0;
        if (down & (HidNpadButton_Up | HidNpadButton_StickLUp)) sel = sel == first ? R_START : sel - 1;
        if (down & (HidNpadButton_Down | HidNpadButton_StickLDown)) sel = sel == R_START ? first : sel + 1;
        if (step) switch (sel) {
            case R_RENDERER:
                if (choices > 1) do saved.renderer = (saved.renderer + step + k_count) % k_count;
                    while (!there[saved.renderer]);
                break;
            case R_RES_HANDHELD: o.res_handheld = (o.res_handheld + step + 4) % 5 + 1; break;
            case R_RES_DOCKED: o.res_docked = (o.res_docked + step + 4) % 5 + 1; break;
            case R_LAYOUT: o.layout = (o.layout + step + 4) % 4; break;
            case R_FPS: o.show_fps = !o.show_fps; break;
            case R_SHOW: saved.show = !saved.show; break;
            case R_START: if (down & HidNpadButton_A) done = true; break;
            }
        if (down & HidNpadButton_Plus) done = true;
        if (down & HidNpadButton_B) {  // leave without starting
            out = Result::Quit;
            break;
        }

        u32 stride;
        Canvas c{(u32 *)framebufferBegin(&fb, &stride), stride / 4};
        c.rect(0, 0, 1280, 720, C_BG);
        // the app bar
        c.rect(0, 0, 1280, 88, C_BAR);
        c.text(56, 28, title.c_str(), C_TEXT, 2);
        c.text(1280 - 56 - text_w("3ds-nx"), 36, "3ds-nx", C_DIM);
        // the rows, a card each
        static const char *k_label[R_COUNT] = {"Renderer", "Resolution (handheld)", "Resolution (docked)", "Screen layout", "Show FPS",
                                              "Show this screen at start", ""};
        for (int r = 0; r < R_START; r++) {
            const int y = top + r * (row_h + 10) + (r > R_RENDERER ? extra : 0);
            c.round_rect(x, y, w, row_h + (r == R_RENDERER ? extra : 0), 12, r == sel ? C_CARD_HI : C_CARD);
            if (r == sel) c.round_rect(x, y + 12, 6, row_h - 24 + (r == R_RENDERER ? extra : 0), 3, C_PRIMARY);
            c.text(x + 28, y + 21, k_label[r], r == sel ? C_TEXT : C_DIM);
            char v[64];
            u32 vc = C_TEXT;
            switch (r) {
            case R_RENDERER: {
                const Renderer &rr = k_renderers[saved.renderer];
                snprintf(v, sizeof v, choices > 1 ? "< %s >" : "%s", rr.label);
                vc = rr.colour;
                int ly = y + 58;
                for (const std::string &l : about[saved.renderer]) c.text(x + 28, ly, l.c_str(), C_DIM), ly += line_h;
                break;
            }
            case R_RES_HANDHELD: snprintf(v, sizeof v, "< %dx  %dx%d >", o.res_handheld, 400 * o.res_handheld, 240 * o.res_handheld); break;
            case R_RES_DOCKED: snprintf(v, sizeof v, "< %dx  %dx%d >", o.res_docked, 400 * o.res_docked, 240 * o.res_docked); break;
            case R_LAYOUT: snprintf(v, sizeof v, "< %s >", k_layouts[o.layout & 3]); break;
            case R_FPS: snprintf(v, sizeof v, "%s", o.show_fps ? "On" : "Off"); break;
            case R_SHOW: snprintf(v, sizeof v, "%s", saved.show ? "Yes" : "No (hold B at start)"); break;
            }
            c.text(x + w - 28 - text_w(v), y + 21, v, vc);
        }
        // the start button
        const int by = top + R_START * (row_h + 10) + extra + 24, bw = 360;
        c.round_rect((1280 - bw) / 2, by, bw, 64, 32, sel == R_START ? C_PRIMARY : C_CARD);
        const char *start = "Start the game";
        c.text((1280 - text_w(start)) / 2, by + 24, start, sel == R_START ? 0xff1a1412u : C_TEXT);
        c.rect(0, 720 - 48, 1280, 1, C_LINE);
        c.text(56, 720 - 32, "Up/Down choose   Left/Right change   A / + start   B leave", C_DIM);
        framebufferEnd(&fb);
    }
    framebufferClose(&fb);
    if (out == Result::Quit) return out;
    write_saved(game, saved);
    apply();
    return Result::Start;
}
}  // namespace launch
