// The screen before the game starts: a few settings, and the renderer. Each build knows its own renderer (RENDERER_ID, which
// tools/switch/build_switch.py passes to this file alone):
//   Switch: deko3d (the faster) or OpenGL through Mesa (the more compatible). build_switch.py --backend both puts both in one NRO,
//           <game>.nro (RENDERER_BOTH: chosen here, nx_renderer_dk). THREEDS_NX_TWO_NROS=1, or a build of one renderer, makes one NRO
//           each (<game>-dk.nro, <game>.nro): then the screen only says which one this is.
//   Switch 2: the GPU (OpenGL through Mesa's Zink on OunceVK's Vulkan, <game>-switch2.nro: the console's only OpenGL driver) or the
//           runtime's own software rasterizer on the CPU, a mode of this same NRO (Options::soft): chosen here.
// "Show at start: No" skips this screen from then on; holding B while the game starts shows it again.
//
// Kept in sdmc:/3ds-nx/launch/<game>.txt ("renderer = deko3d|opengl" on a Switch, "zink|software" on a Switch 2; "show = 0|1") with
// every other option of the game, the in-game menu's (+ and -) too: each game has its own. Drawn in software into the window's own
// framebuffer, which is let go before the GPU renderer takes the window.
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
#ifdef RENDERER_BOTH
// One NRO with both of the Switch's renderers (build_switch.py --backend both): the two builds of gl_backend.cpp side by side, every
// call into them through a thunk that reads this (build_switch.py's renderer_thunks.S). Set here, before either takes the window.
extern "C" unsigned char nx_renderer_dk;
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
// the game's file over o (switch.txt's, for the keys it lacks); a value out of range counts as none
Saved read_saved(const char *game, Options &o) {
    Saved s;
    if (FILE *f = fopen(saved_path(game).c_str(), "r")) {
        char line[128], key[32], val[64];
        while (fgets(line, sizeof line, f))
            if (sscanf(line, " %31[a-z_0-9] = %63[^\r\n ]", key, val) == 2) {
                const int v = atoi(val);
                if (!strcmp(key, "renderer")) {
                    for (int i = 0; i < k_count; i++)
                        if (!strcmp(val, k_renderers[i].saved)) s.renderer = i;  // (another console's name: none saved)
                } else if (!strcmp(key, "show")) s.show = v != 0;
                else if (!strcmp(key, "precise_position")) o.precise_choice = v == 0 || v == 1 ? v : -1;  // (2, a test once: the game's)
                else if (!strcmp(key, "res_handheld")) { if (v >= 1 && v <= 5) o.res_handheld = v; }
                else if (!strcmp(key, "res_docked")) { if (v >= 1 && v <= 5) o.res_docked = v; }
                else if (!strcmp(key, "layout")) { if (v >= 0 && v <= 3) o.layout = v; }
                else if (!strcmp(key, "show_fps")) { if (v >= 0) o.show_fps = v != 0; }
                else if (!strcmp(key, "gpu_effects")) o.gpu_effects = v != 0;
                else if (!strcmp(key, "gpu_vs")) o.gpu_vs = v ? 1 : 0;
                else if (!strcmp(key, "shader_bar")) o.shader_bar = v != 0;
                else if (!strcmp(key, "r3_layouts")) { if (v & 15) o.r3_layouts = v & 15; }
                // (depth_clamp and far_margin, tests once: dropped)
            }
        fclose(f);
    }
    return s;
}
void write_saved(const char *game, const Saved &s, const Options &o) {
    mkdir("sdmc:/3ds-nx", 0777);
    mkdir("sdmc:/3ds-nx/launch", 0777);
    if (FILE *f = fopen(saved_path(game).c_str(), "w")) {
        fprintf(f, "# this game's options: the screen before it and the in-game menu (+ and -) write this file\n"
                   "# %s\nrenderer = %s\n# 1: the screen before the game shown at start (hold B while it starts to see it when it's off)\n"
                   "show = %d\n"
                   "# resolution, times the 3DS's (1 to 5)\nres_handheld = %d\nres_docked = %d\n"
                   "# screen layout: 0 side by side, 1 large top, 2 large bottom, 3 top only\nlayout = %d\n"
                   "# the layouts R3 goes through, a bit each (1 side by side, 2 large top, 4 large bottom, 8 top only)\nr3_layouts = %u\n"
                   "show_fps = %d\n# a bar at the bottom while shaders are made during the game\nshader_bar = %d\n"
                   "# advanced: frame copies into textures on the GPU (0: through memory, slower, exact)\ngpu_effects = %d\n"
                   "# advanced: vertex programs on the GPU (0: on the CPU, slower)\ngpu_vs = %d\n"
                   "# advanced: exact vertex depth, 1 on, 0 off, -1 the game's own choice (its render.txt)\nprecise_position = %d\n",
                k_saved_note, k_renderers[s.renderer >= 0 ? s.renderer : k_self].saved, (int)s.show, o.res_handheld, o.res_docked,
                o.layout, o.r3_layouts, (int)o.show_fps, (int)o.shader_bar, (int)o.gpu_effects, o.gpu_vs, o.precise_choice);
        fclose(f);
    }
}
enum Row { R_RENDERER, R_RES_HANDHELD, R_RES_DOCKED, R_LAYOUT, R_FPS, R_SHOW, R_START, R_COUNT };
const char *k_layouts[] = {"Side by side", "Large top", "Large bottom", "Top only"};
}  // namespace

Result run(const char *game, Options &o, int argc, char **argv) {
    const std::string self = argc > 0 && argv[0] ? argv[0] : "";
    for (int i = 1; i < argc; i++)
        if (!strcmp(argv[i], "--launched")) {  // (chosen on the other one's screen a moment ago)
            read_saved(game, o);
            if (o.precise_choice >= 0) o.precise = o.precise_choice;
            return Result::Start;
        }
    // what this NRO can run as: itself, and its modes (Switch 2's software rasterizer)
    bool there[k_count];
    int choices = 0, soft = -1;
    for (int i = 0; i < k_count; i++) {
#ifdef RENDERER_BOTH
        there[i] = true;  // (both renderers are in this NRO)
#else
        there[i] = i == k_self || k_renderers[i].mode;
#endif
        choices += there[i];
        if (k_renderers[i].mode) soft = i;
    }
    Saved saved = read_saved(game, o);
    // none saved: the one this NRO is (or the software rasterizer, when switch.txt already says renderer = soft)
    if (saved.renderer < 0) saved.renderer = soft >= 0 && o.soft ? soft : k_self;
    if (!there[saved.renderer]) saved.renderer = k_self;
    const int game_precise = o.precise;
    auto apply = [&] {
#ifdef RENDERER_BOTH
        nx_renderer_dk = !strcmp(k_renderers[saved.renderer].id, "dk");
#endif
        if (soft >= 0) o.soft = saved.renderer == soft;
        o.precise = o.precise_choice < 0 ? game_precise : o.precise_choice;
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
    const int x = 160, w = 960, row_h = 50, top = 112, line_h = 22;  // (7 rows and the button above the help line, at 672)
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
            const int y = top + r * (row_h + 8) + (r > R_RENDERER ? extra : 0);
            c.round_rect(x, y, w, row_h + (r == R_RENDERER ? extra : 0), 12, r == sel ? C_CARD_HI : C_CARD);
            if (r == sel) c.round_rect(x, y + 12, 6, row_h - 24 + (r == R_RENDERER ? extra : 0), 3, C_PRIMARY);
            c.text(x + 28, y + 17, k_label[r], r == sel ? C_TEXT : C_DIM);
            char v[64];
            u32 vc = C_TEXT;
            switch (r) {
            case R_RENDERER: {
                const Renderer &rr = k_renderers[saved.renderer];
                snprintf(v, sizeof v, choices > 1 ? "< %s >" : "%s", rr.label);
                vc = rr.colour;
                int ly = y + 50;
                for (const std::string &l : about[saved.renderer]) c.text(x + 28, ly, l.c_str(), C_DIM), ly += line_h;
                break;
            }
            case R_RES_HANDHELD: snprintf(v, sizeof v, "< %dx  %dx%d >", o.res_handheld, 400 * o.res_handheld, 240 * o.res_handheld); break;
            case R_RES_DOCKED: snprintf(v, sizeof v, "< %dx  %dx%d >", o.res_docked, 400 * o.res_docked, 240 * o.res_docked); break;
            case R_LAYOUT: snprintf(v, sizeof v, "< %s >", k_layouts[o.layout & 3]); break;
            case R_FPS: snprintf(v, sizeof v, "%s", o.show_fps ? "On" : "Off"); break;
            case R_SHOW: snprintf(v, sizeof v, "%s", saved.show ? "Yes" : "No (hold B at start)"); break;
            }
            c.text(x + w - 28 - text_w(v), y + 17, v, vc);
        }
        // the start button
        const int by = top + R_START * (row_h + 8) + extra + 16, bw = 360;
        c.round_rect((1280 - bw) / 2, by, bw, 56, 28, sel == R_START ? C_PRIMARY : C_CARD);
        const char *start = "Start the game";
        c.text((1280 - text_w(start)) / 2, by + 20, start, sel == R_START ? 0xff1a1412u : C_TEXT);
        c.rect(0, 720 - 48, 1280, 1, C_LINE);
        c.text(56, 720 - 32, "Up/Down choose   Left/Right change   A / + start   B leave", C_DIM);
        framebufferEnd(&fb);
    }
    framebufferClose(&fb);
    if (out == Result::Quit) return out;
    write_saved(game, saved, o);
    apply();
    return Result::Start;
}
Options defaults() {
    Options o{};
    o.res_handheld = 3, o.res_docked = 4, o.layout = 0, o.show_fps = false, o.soft = false, o.precise = 1, o.precise_choice = -1;
    o.gpu_effects = true, o.gpu_vs = 1, o.shader_bar = true, o.r3_layouts = 15;
    return o;
}
void save_options(const char *game, const Options &o, bool reset_screen) {
    Options ignored = o;
    Saved s = read_saved(game, ignored);
    if (reset_screen) s = Saved{};
    write_saved(game, s, o);
}
}  // namespace launch
