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

#include <malloc.h>
#include <sys/stat.h>

#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <memory>
#include <string>
#include <vector>

#include "rt.h"

#include "banner3d.h"
#define NX_BANNER_DK_WEAK  // (the GPU's drawing of this screen is only in a build with the deko3d renderer: null elsewhere)
#include "banner_dk.h"
#include "launch_switch.h"
#include "layouts_switch.h"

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
    {"dk", false, "deko3d", "deko3d  (recommended)", "The fastest, and the best choice for every game.", C_ACCENT},
    {"gl", false, "opengl", "OpenGL", "Slower: for a game that fails or glitches with deko3d.", C_GREEN},
};
constexpr const char *k_saved_note = "deko3d: the fastest, the best choice; opengl: slower, for a game with problems in deko3d";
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
    int clip_top = 0, clip_bottom = 720;  // the rows drawn (the list between the app bar and the help line scrolls)
    void rect(int x, int y, int w, int h, u32 c) {
        for (int j = std::max(clip_top, y); j < std::min(clip_bottom, y + h); j++) {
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
    // the same, laid over what is there: a of 255 parts of c
    void glass(int x, int y, int w, int h, int r, u32 c, int a) {
        const u32 cr = c & 0xff, cg = c >> 8 & 0xff, cb = c >> 16 & 0xff;
        for (int j = 0; j < h; j++) {
            if (y + j < clip_top || y + j >= clip_bottom) continue;
            int inset = 0;
            const int dy = j < r ? r - j : j >= h - r ? j - (h - r - 1) : 0;
            if (dy)
                while (inset < r && (r - inset) * (r - inset) + dy * dy > r * r) inset++;
            u32 *row = px + (size_t)(y + j) * stride;
            for (int i = std::max(0, x + inset); i < std::min(1280, x + w - inset); i++) {
                const u32 d = row[i];
                row[i] = 0xff000000u | ((d & 0xff) * (255 - a) + cr * a) / 255 | ((d >> 8 & 0xff) * (255 - a) + cg * a) / 255 << 8 |
                         ((d >> 16 & 0xff) * (255 - a) + cb * a) / 255 << 16;
            }
        }
    }
    // a line with round ends, its edge smoothed (a button's letter: the font's own, enlarged, is too coarse inside a disc)
    void stroke(float x0, float y0, float x1, float y1, float width, u32 c) {
        const float half = width / 2, dx = x1 - x0, dy = y1 - y0, len2 = dx * dx + dy * dy;
        const u32 cr = c & 0xff, cg = c >> 8 & 0xff, cb = c >> 16 & 0xff;
        for (int j = std::max(clip_top, (int)(std::min(y0, y1) - half - 1)); j <= std::min(clip_bottom - 1, (int)(std::max(y0, y1) + half + 1)); j++)
            for (int i = std::max(0, (int)(std::min(x0, x1) - half - 1)); i <= std::min(1279, (int)(std::max(x0, x1) + half + 1)); i++) {
                const float qx = i + 0.5f - x0, qy = j + 0.5f - y0;
                const float t = len2 > 0 ? std::clamp((qx * dx + qy * dy) / len2, 0.0f, 1.0f) : 0.0f;
                const float ex = qx - t * dx, ey = qy - t * dy;
                const float cover = std::clamp(half + 0.5f - std::sqrt(ex * ex + ey * ey), 0.0f, 1.0f);
                if (cover <= 0) continue;
                const u32 a = (u32)(cover * 255), d = px[(size_t)j * stride + i];
                px[(size_t)j * stride + i] = 0xff000000u | ((d & 0xff) * (255 - a) + cr * a) / 255 | ((d >> 8 & 0xff) * (255 - a) + cg * a) / 255 << 8 |
                                             ((d >> 16 & 0xff) * (255 - a) + cb * a) / 255 << 16;
            }
    }
    // a filled triangle, its edge smoothed (nine samples a pixel)
    void tri(float ax, float ay, float bx, float by, float cx, float cy, u32 c) {
        const u32 cr = c & 0xff, cg = c >> 8 & 0xff, cb = c >> 16 & 0xff;
        const float area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
        if (area == 0) return;
        const int x0 = std::max(0, (int)std::min({ax, bx, cx})), x1 = std::min(1279, (int)std::max({ax, bx, cx}) + 1);
        const int y0 = std::max(clip_top, (int)std::min({ay, by, cy})), y1 = std::min(clip_bottom - 1, (int)std::max({ay, by, cy}) + 1);
        for (int j = y0; j <= y1; j++)
            for (int i = x0; i <= x1; i++) {
                int in = 0;
                for (int k = 0; k < 9; k++) {
                    const float qx = i + (k % 3 + 0.5f) / 3, qy = j + (k / 3 + 0.5f) / 3;
                    const float e0 = (bx - ax) * (qy - ay) - (by - ay) * (qx - ax), e1 = (cx - bx) * (qy - by) - (cy - by) * (qx - bx),
                                e2 = (ax - cx) * (qy - cy) - (ay - cy) * (qx - cx);
                    in += area > 0 ? (e0 >= 0 && e1 >= 0 && e2 >= 0) : (e0 <= 0 && e1 <= 0 && e2 <= 0);
                }
                if (!in) continue;
                const u32 a = (u32)in * 255 / 9, d = px[(size_t)j * stride + i];
                px[(size_t)j * stride + i] = 0xff000000u | ((d & 0xff) * (255 - a) + cr * a) / 255 | ((d >> 8 & 0xff) * (255 - a) + cg * a) / 255 << 8 |
                                             ((d >> 16 & 0xff) * (255 - a) + cb * a) / 255 << 16;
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

// A game's name in the letters the screen's font has: an accented Latin letter as its plain one, any other sign left out. Cut with
// three dots when longer than `most` letters.
std::string plain_name(const std::string &s, size_t most) {
    static const char k_fold[] = "AAAAAAACEEEEIIIIDNOOOOOxOUUUUYTsaaaaaaaceeeeiiiidnooooo/ouuuuyty";  // U+00C0 to U+00FF
    std::string out;
    for (size_t i = 0; i < s.size(); i++) {
        const unsigned char c = (unsigned char)s[i];
        if (c < 0x80) {
            out += (char)c;
        } else if (c == 0xC3 && i + 1 < s.size()) {
            const unsigned char d = (unsigned char)s[++i];
            if (d >= 0x80 && d <= 0xBF) out += k_fold[d - 0x80];
        } else if (c >= 0xC0) {  // (some other sign: its following bytes go with it)
            while (i + 1 < s.size() && ((unsigned char)s[i + 1] & 0xC0) == 0x80) i++;
        }
    }
    if (out.size() > most && most > 3) out = out.substr(0, most - 3) + "...";
    return out;
}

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
        int r3 = -1, r3_count = 4;  // (a file from before the game had more than the first four layouts)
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
                else if (!strcmp(key, "layout")) { if (v >= 0 && v < layouts::count()) o.layout = v; }
                else if (!strcmp(key, "show_fps")) { if (v >= 0) o.show_fps = v != 0; }
                else if (!strcmp(key, "gpu_effects")) o.gpu_effects = v != 0;
                else if (!strcmp(key, "gpu_vs")) o.gpu_vs = v ? 1 : 0;
                else if (!strcmp(key, "shader_bar")) o.shader_bar = v != 0;
                else if (!strcmp(key, "show_res")) o.show_res = v != 0;
                else if (!strcmp(key, "show_stats")) o.show_stats = v != 0;
                // (clock_cpu, clock_gpu_handheld, clock_gpu_docked, clock_mem, a day's overclocking view: not read)
                else if (!strcmp(key, "log_level")) { if (v >= 0 && v <= 2) o.log_level = v; }
                // (gpu_clock, the 460 MHz handheld boost on by default until 2026-12-08: not read, so no clock changes by itself)
                else if (!strcmp(key, "r3_layouts")) r3 = v;
                else if (!strcmp(key, "r3_count")) { if (v >= 1 && v <= 32) r3_count = v; }
                else if (!strcmp(key, "language")) { if (v >= -1 && v <= 11) o.language = v, o.language_known = true; }
                else if (!strcmp(key, "save_slot")) { if (v >= 1 && v <= 9) o.save_slot = v; }
                else if (!strcmp(key, "local_play")) { if (v >= 0 && v <= 2) o.local_play = v; }
                else if (!strcmp(key, "one_eye")) o.one_eye = v != 0;
                else if (!strcmp(key, "new_3ds")) o.new_3ds = v != 0;
                else if (!strcmp(key, "start_view")) { if (v == 0 || v == 1) o.start_view = v; }
                // (depth_clamp and far_margin, tests once: dropped)
            }
        fclose(f);
        if (r3 >= 0) {  // R3's layouts as chosen, and every layout the game got since then (a layout sent later starts in R3's turn)
            const unsigned known = r3_count >= 32 ? ~0u : (1u << r3_count) - 1;
            const unsigned bits = (((unsigned)r3 & known) | ~known) & layouts::all_bits();
            if (bits) o.r3_layouts = bits;
        }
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
                   "# screen layout: 0 side by side, 1 large top, 2 large bottom, 3 top only, 4 bottom only, 5 on the game's own\nlayout = %d\n"
                   "# the layouts R3 goes through, a bit each (1 side by side, 2 large top, 4 large bottom, 8 top only, 16 bottom only,\n"
                   "# 32 on the game's own), and how many layouts the game had when this was written\nr3_layouts = %u\nr3_count = %d\n"
                   "show_fps = %d\n# a bar at the bottom while shaders are made during the game\nshader_bar = %d\n"
                   "# advanced: frame copies into textures on the GPU (0: through memory, slower, exact)\ngpu_effects = %d\n"
                   "# advanced: vertex programs on the GPU (0: on the CPU, slower)\ngpu_vs = %d\n"
                   "# advanced: exact vertex depth, 1 on, 0 off, -1 the game's own choice (its render.txt)\nprecise_position = %d\n",
                k_saved_note, k_renderers[s.renderer >= 0 ? s.renderer : k_self].saved, (int)s.show, o.res_handheld, o.res_docked,
                o.layout, o.r3_layouts, layouts::count(), (int)o.show_fps, (int)o.shader_bar, (int)o.gpu_effects, o.gpu_vs, o.precise_choice);
        fprintf(f, "# the save slot the game plays on (1 to 9), chosen on the screen before it\nsave_slot = %d\n", o.save_slot);
        fprintf(f, "# advanced: under the frame rate while the game plays, the resolution; the clocks and how busy each is\n"
                   "show_res = %d\nshow_stats = %d\n", (int)o.show_res, (int)o.show_stats);
        fprintf(f, "# advanced: the log, 0 crashes only, 1 normal, 2 detailed (for a bug report)\nlog_level = %d\n", o.log_level);
        fprintf(f, "# advanced: local play with other consoles, 0 off, 1 local wireless (the same title on each), 2 consoles on the same network;\n"
                   "# from the game's next start\nlocal_play = %d\n", o.local_play);
        fprintf(f, "# advanced: 1 draws the top screen once a frame in a game that draws it for both eyes (faster; the picture is the same)\n"
                   "one_eye = %d\n", o.one_eye);
        fprintf(f, "# advanced: 1 tells the game the console is a New 3DS (for a game that reads the second stick only there);\n"
                   "# from the game's next start\nnew_3ds = %d\n", o.new_3ds);
        fprintf(f, "# advanced: what the screen before the game shows, 0 the game's 3D banner, 1 the game's icon\nstart_view = %d\n", o.start_view);
        if (o.language_known)
            fprintf(f, "# the game's language: -1 the console's; 0 Japanese, 1 English, 2 French, 3 German, 4 Italian, 5 Spanish, 6 Chinese\n"
                       "# (simplified), 7 Korean, 8 Dutch, 9 Portuguese, 10 Russian, 11 Chinese (traditional)\nlanguage = %d\n", o.language);
        fclose(f);
    }
}
enum Row { R_RENDERER, R_SLOT, R_RES_HANDHELD, R_RES_DOCKED, R_LAYOUT, R_FPS, R_LANGUAGE, R_NEW3DS, R_VIEW, R_SHOW, R_COUNT };
const char *k_languages[] = {"Japanese", "English", "French", "German", "Italian", "Spanish", "Chinese (simplified)",
                             "Korean", "Dutch", "Portuguese", "Russian", "Chinese (traditional)"};
// what the game is told with no choice of the player's (services/languages.h's pick_language): the console's, if the game has it;
// else English, or the region's one language
int console_pick(const Options &o) {
    if (o.console_language >= 0 && o.console_language < 12 && (o.languages >> o.console_language & 1)) return o.console_language;
    return o.languages & 2 ? 1 : o.languages ? __builtin_ctz(o.languages) : 1;
}

// ---------------------------------------------------------------------------------------------------------------- the front view
// What the screen opens on, as a 3DS's HOME Menu shows a game: its 3D banner (exefs/banner.bin) moving over a light background, with
// the banner's jingle, and turning a little as the console is moved; or the game's icon (exefs/icon.bin) on a plate of glass
// (Options::start_view, and what a game without a banner gets). Two buttons under it: A starts the game, Y opens the options.
constexpr u32 F_TEXT = 0xff3a3432u, F_DIM = 0xff8a8580u, F_BLUE = 0xffe08a2au /* (42, 138, 224) */, F_WHITE = 0xffffffffu,
              F_EDGE = 0xffc4c0bcu;

std::vector<u8> read_file(const std::string &path, size_t most = 16u << 20) {
    std::vector<u8> out;
    if (FILE *f = fopen(path.c_str(), "rb")) {
        fseek(f, 0, SEEK_END);
        const long size = ftell(f);
        fseek(f, 0, SEEK_SET);
        if (size > 0 && (size_t)size <= most) {
            out.resize((size_t)size);
            if (fread(out.data(), 1, out.size(), f) != out.size()) out.clear();
        }
        fclose(f);
    }
    return out;
}

// the large icon of a game's icon file (an SMDH): 48x48, 0xAABBGGRR, or nothing
std::vector<u32> smdh_icon(const std::vector<u8> &smdh) {
    std::vector<u32> px;
    if (smdh.size() < 0x24C0 + 48 * 48 * 2 || memcmp(smdh.data(), "SMDH", 4)) return px;
    px.resize(48 * 48);
    const u8 *p = smdh.data() + 0x24C0;  // RGB565 in 8x8 tiles, each in Z order
    for (int tile = 0; tile < 36; tile++)
        for (int i = 0; i < 64; i++, p += 2) {
            int x = 0, y = 0;
            for (int b = 0; b < 3; b++) x |= (i >> (2 * b) & 1) << b, y |= (i >> (2 * b + 1) & 1) << b;
            const u32 v = p[0] | p[1] << 8;
            const u32 r = (v >> 11) * 255 / 31, g = (v >> 5 & 63) * 255 / 63, b = (v & 31) * 255 / 31;
            px[(size_t)(tile / 6 * 8 + y) * 48 + tile % 6 * 8 + x] = 0xff000000u | b << 16 | g << 8 | r;
        }
    return px;
}

struct Front {
    // The GPU draws the screen (banner_dk.cpp): no thread here draws the banner, this one only places and lights its vertices, and
    // the screen's own picture is sent again only when it changes (still_drawn: it is as the GPU has it).
    bool gpu = false, still_drawn = false;
    std::vector<u32> bg;  // the background, drawn once
    std::shared_ptr<banner3d::Model> model;
    std::vector<u32> icon;  // 48x48; empty: the game has none
    // the banner as last drawn (rw x rh), and that enlarged to the size shown (colour times its cover, the cover in the top byte)
    std::vector<u32> shown;
    // the frame its thread finished last, waiting for the screen's thread to take it (fresh): neither thread waits for the other
    // beyond a swap of two pointers
    std::vector<u32> ready;
    bool fresh = false;
    float drawn_at = -1.0f;
    static constexpr int k_bw = 800, k_bh = 480;  // the banner's size on screen: the 3DS's top screen, twice over
    static constexpr int k_bx = (1280 - k_bw) / 2, k_by = 84;  // and where
    // a banner pixel (colour times its cover, the cover in the top byte) laid on the background's pixel there
    static u32 over(u32 s, u32 d) {
        const u32 a = s >> 24;
        if (a >= 255) return s;
        if (!a) return d;
        const u32 n = 255 - a;
        return 0xff000000u | std::min(255u, (s & 255) + (d & 255) * n / 255) | std::min(255u, (s >> 8 & 255) + (d >> 8 & 255) * n / 255) << 8 |
               std::min(255u, (s >> 16 & 255) + (d >> 16 & 255) * n / 255) << 16;
    }
    // its thread (work), on another core: what it draws goes into shown under lock. wanted: the banner is on screen. turn, tip: yaw
    // and pitch for its next frame
    Thread thread{};
    bool threaded = false;
    Mutex lock{};
    std::atomic<bool> stop{false}, wanted{false};
    std::atomic<float> turn{0.0f}, tip{0.0f};
    u64 t0 = 0, last = 0;
    HidSixAxisSensorHandle six[4]{};
    float yaw = 0.0f, pitch = 0.0f;  // how far the console's movement has turned it; it comes back by itself
    bool sound = false;
    u32 frames_drawn = 0, sound_frames = 0;
    u64 draw_ticks = 0, draw_worst = 0;
    void *pcm = nullptr;
    AudioOutBuffer out{};

    void load(const std::string &dir) {
        const u64 a = armGetSystemTick();
        icon = smdh_icon(read_file(dir + EXEFS_PREFIX "icon.bin", 1u << 20));
        const std::vector<u8> banner = read_file(dir + EXEFS_PREFIX "banner.bin");
        if (!banner.empty()) model = banner3d::Parse(banner);
        LOG("[launch] the game's banner: %s (%u bytes, %u meshes, %u frames, %u samples of sound; read in %u ms); icon: %s\n",
            model ? "read" : banner.empty() ? "none" : "not understood", (unsigned)banner.size(), model ? (unsigned)model->meshes.size() : 0u,
            model ? (unsigned)model->frames : 0u, model ? (unsigned)(model->sound.size() / 2) : 0u,
            (unsigned)(armTicksToNs(armGetSystemTick() - a) / 1000000), icon.empty() ? "none" : "read");
        // The background: near white at the top to a light grey, in large squares a shade apart, as the 3DS's own
        bg.resize(1280 * 720);
        for (int y = 0; y < 720; y++)
            for (int x = 0; x < 1280; x++) {
                int v = 246 - y * 30 / 720;
                if (((x + 2000 - y / 2) / 64 + y / 64) & 1) v -= 4;
                const int d = std::abs(x - 640) / 40;  // a little darker to the sides
                v = std::max(0, v - d * d / 24);
                bg[(size_t)y * 1280 + x] = 0xff000000u | (u32)std::min(255, v + 3) << 16 | (u32)v << 8 | (u32)v;
            }
        // movement: the console's own sensor in handheld, the controllers' otherwise
        hidGetSixAxisSensorHandles(&six[0], 1, HidNpadIdType_Handheld, HidNpadStyleTag_NpadHandheld);
        hidGetSixAxisSensorHandles(&six[1], 1, HidNpadIdType_No1, HidNpadStyleTag_NpadFullKey);
        hidGetSixAxisSensorHandles(&six[2], 2, HidNpadIdType_No1, HidNpadStyleTag_NpadJoyDual);
        for (auto &h : six) hidStartSixAxisSensor(h);
        t0 = last = armGetSystemTick();
        if (model && !gpu) start_threads();
        start_sound();
    }
    // The jingle, once: the whole of it handed to the console's audio output at its own rate
    void start_sound() {
        if (!model || model->sound.size() < 2 || model->sound_rate <= 0) return;
        if (R_FAILED(audoutInitialize())) return;
        if (R_FAILED(audoutStartAudioOut())) {
            audoutExit();
            return;
        }
        sound = true;
        const u32 rate = audoutGetSampleRate() ? audoutGetSampleRate() : 48000;
        const size_t in_frames = model->sound.size() / 2;
        const size_t frames = (size_t)((u64)in_frames * rate / (u32)model->sound_rate);
        const size_t size = (frames * 4 + 0xfff) & ~(size_t)0xfff;
        pcm = memalign(0x1000, size);
        if (!pcm) return;
        memset(pcm, 0, size);
        s16 *o = (s16 *)pcm;
        const s16 *in = model->sound.data();
        for (size_t i = 0; i < frames; i++) {
            const u64 at = (u64)i * (u32)model->sound_rate * 256 / rate;
            const size_t k = (size_t)(at >> 8), k1 = std::min(k + 1, in_frames - 1);
            const int f = (int)(at & 255);
            if (k >= in_frames) break;
            o[i * 2] = (s16)((in[k * 2] * (256 - f) + in[k1 * 2] * f) >> 8);
            o[i * 2 + 1] = (s16)((in[k * 2 + 1] * (256 - f) + in[k1 * 2 + 1] * f) >> 8);
        }
        out.next = nullptr, out.buffer = pcm, out.buffer_size = size, out.data_size = frames * 4, out.data_offset = 0;
        if (R_SUCCEEDED(audoutAppendAudioOutBuffer(&out))) sound_frames = (u32)frames;
    }
    // before the game takes the sensors and the audio output (frontend_switch.cpp starts both again as its own)
    void close() {
        stop_threads();
        for (auto &h : six) hidStopSixAxisSensor(h);
        LOG("[launch] the banner: %u frames drawn by %d threads, %u ms each (vertices %u us, drawing %u us, enlarging %u us), the slowest %u ms; its jingle: %u frames played at the console's rate\n",
            frames_drawn, bands, frames_drawn ? (unsigned)(armTicksToNs(draw_ticks / frames_drawn) / 1000000) : 0u,
            frames_drawn ? (unsigned)(armTicksToNs(vertex_ticks / frames_drawn) / 1000) : 0u,
            frames_drawn ? (unsigned)(armTicksToNs(step_ticks[0] / frames_drawn) / 1000) : 0u,
            frames_drawn ? (unsigned)(armTicksToNs(step_ticks[1] / frames_drawn) / 1000) : 0u,
            (unsigned)(armTicksToNs(draw_worst) / 1000000), sound_frames);
        if (sound) {
            audoutStopAudioOut();
            audoutExit();
            sound = false;
        }
        free(pcm);
        pcm = nullptr;
    }

    // The console's turning since the last frame, onto yaw and pitch: the banner stays where it was while the console turns round it,
    // as a 3DS's does, and drifts back to face the player.
    void move(float dt) {
        float best = 0.0f, vx = 0.0f, vy = 0.0f;
        for (auto &h : six) {
            HidSixAxisSensorState s{};
            if (hidGetSixAxisSensorStates(h, &s, 1) < 1) continue;
            const float size = std::fabs(s.angular_velocity.x) + std::fabs(s.angular_velocity.y) + std::fabs(s.angular_velocity.z);
            if (size > best) best = size, vx = s.angular_velocity.x, vy = s.angular_velocity.y;
        }
        if (best > 0.004f) {  // (turns a second; under this it is the sensor's own noise)
            yaw -= vy * 6.2832f * dt * 0.8f;
            pitch -= vx * 6.2832f * dt * 0.8f;
        }
        const float keep = std::exp(-dt * 1.6f);
        yaw = std::clamp(yaw * keep, -0.6f, 0.6f);
        pitch = std::clamp(pitch * keep, -0.4f, 0.4f);
    }

    // One frame of the banner, k_bw x k_bh, into `next`: colour times its cover, the cover in the top byte. Drawn in software: 36 ms a
    // frame at half that size on one core of the first Switch (measured 2026-12-10, a banner of 6 meshes). So it is drawn by every core
    // the program has, each taking one row in `bands` (rows are independent of each other), on threads of their own, and the screen
    // keeps its sixty frames a second whatever the banner takes.
#ifdef __SWITCH2__
    static constexpr int k_rw = k_bw, k_rh = k_bh;
#else
    static constexpr int k_rw = k_bw / 2, k_rh = k_bh / 2;  // (the first Switch draws it at half the size)
#endif
    std::vector<u32> small, next;
    banner3d::Frame verts;
    u64 vertex_ticks = 0;
    float frame_t = 0.0f, frame_turn = 0.0f, frame_tip = 0.0f;
    // a part of a frame: step 0 draws the model's rows, step 1 enlarges them (it reads the rows beside each: after every row is drawn)
    // Each thread takes the next share of the rows (one row in k_shares) until none is left: a core that is busy with something else
    // (the screen's own thread is on one of them) does fewer, and no thread waits long for another.
    static constexpr int k_shares = 12;
    std::atomic<int> next_share{0};
    void part(int step) {
        for (;;) {
            const int share = next_share.fetch_add(1);
            if (share >= k_shares) return;
            part(step, share);
        }
    }
    void part(int step, int band) {
        const int rw = k_rw, rh = k_rh, w = k_bw, h = k_bh;
        const int bands = k_shares;
        if (step == 0) {
            // one with no animation of its own sways a little, so it is seen to be a model
            const float sway = model->Animated() ? 0.0f : 0.38f * std::sin(frame_t * 0.9f);
            banner3d::Render(*model, frame_t, frame_turn + sway, frame_tip, small.data(), rw, rh, 0xffe6e4e4u, bands, band, nullptr, &verts);
            return;
        }
        // (each pixel goes straight onto the screen's background, here on these threads: the screen's thread only copies rows)
        for (int j = band; j < h; j += bands) {
            u32 *to = next.data() + (size_t)j * w;
            const u32 *under = bg.data() + (size_t)(k_by + j) * 1280 + k_bx;
            if (rw == w) {
                const u32 *from = small.data() + (size_t)j * w;
                for (int i = 0; i < w; i++) to[i] = over(from[i], under[i]);
                continue;
            }
            // twice the size, each pixel from the four round it: an edge of the model comes out as part cover
            const int fy = std::max(0, j * 128 - 64), y0 = fy >> 8, y1 = std::min(rh - 1, y0 + 1), wy = fy & 255;
            const u32 *r0 = small.data() + (size_t)y0 * rw, *r1 = small.data() + (size_t)y1 * rw;
            for (int i = 0; i < w; i++) {
                const int fx = std::max(0, i * 128 - 64), x0 = fx >> 8, x1 = std::min(rw - 1, x0 + 1), wx = fx & 255;
                const u32 p[4] = {r0[x0], r0[x1], r1[x0], r1[x1]};
                if (!(p[0] | p[1] | p[2] | p[3])) {
                    to[i] = under[i];
                    continue;
                }
                if (p[0] == p[1] && p[0] == p[2] && p[0] == p[3]) {
                    to[i] = over(p[0], under[i]);
                    continue;
                }
                const u32 k[4] = {(u32)(256 - wx) * (256 - wy), (u32)wx * (256 - wy), (u32)(256 - wx) * wy, (u32)wx * wy};
                u32 r = 0, g = 0, b = 0, a = 0;
                for (int n = 0; n < 4; n++)
                    if (p[n]) r += (p[n] & 255) * k[n], g += (p[n] >> 8 & 255) * k[n], b += (p[n] >> 16 & 255) * k[n], a += (p[n] >> 24) * k[n];
                to[i] = over((a >> 16) << 24 | (b >> 16) << 16 | (g >> 16) << 8 | (r >> 16), under[i]);
            }
        }
    }
    // The helpers: one more thread for each other core. Each waits for a step (go), does its band of it, and says so (finished).
    struct Helper {
        Front *front;
        int band;
        Thread thread;
    };
    Helper helpers[2]{};
    int bands = 1;  // the threads drawing: this one and the helpers that started
    Mutex steps{};
    CondVar go{}, finished{};
    int step_number = 0, step_kind = 0, step_done = 0;
    u64 step_ticks[2]{};  // this thread's own time in each step, for the log
    bool helpers_stop = false;
    static void help_entry(void *p) {
        Helper *h = (Helper *)p;
        h->front->help(h->band);
    }
    void help(int band) {
        int seen = 0;
        for (;;) {
            mutexLock(&steps);
            while (step_number == seen && !helpers_stop) condvarWait(&go, &steps);
            if (step_number == seen) {  // (told to end, which is only once the thread that asks for steps has ended)
                mutexUnlock(&steps);
                return;
            }
            seen = step_number;
            const int kind = step_kind;
            mutexUnlock(&steps);
            part(kind);
            mutexLock(&steps);
            step_done++;
            condvarWakeAll(&finished);
            mutexUnlock(&steps);
        }
    }
    void step(int kind) {
        mutexLock(&steps);
        next_share.store(0);
        step_kind = kind, step_done = 0, step_number++;
        condvarWakeAll(&go);
        mutexUnlock(&steps);
        const u64 began = armGetSystemTick();
        part(kind);
        step_ticks[kind] += armGetSystemTick() - began;
        mutexLock(&steps);
        while (step_done < bands - 1) condvarWait(&finished, &steps);
        mutexUnlock(&steps);
    }
    void render(float t, float turn_now, float tip_now) {
        const u64 began = armGetSystemTick();
        frame_t = t, frame_turn = turn_now, frame_tip = tip_now;
        small.assign((size_t)k_rw * k_rh, 0);
        next.resize((size_t)k_bw * k_bh);
        {  // every vertex once, for every thread's rows
            const float sway = model->Animated() ? 0.0f : 0.38f * std::sin(frame_t * 0.9f);
            banner3d::Render(*model, frame_t, frame_turn + sway, frame_tip, small.data(), k_rw, k_rh, 0xffe6e4e4u, 1, 0, &verts);
            vertex_ticks += armGetSystemTick() - began;
        }
        step(0);
        step(1);
        const u64 took = armGetSystemTick() - began;
        frames_drawn++, draw_ticks += took, draw_worst = std::max(draw_worst, took);
    }
    float seconds() const { return (float)(armTicksToNs(armGetSystemTick() - t0) / 1000) / 1e6f; }
    // the thread: a frame after another while the banner is on screen, sixty a second at most
    static void work_entry(void *p) { ((Front *)p)->work(); }
    void work() {
        while (!stop.load()) {
            if (!wanted.load()) {
                svcSleepThread(20000000ull);
                continue;
            }
            const u64 began = armGetSystemTick();
            render(seconds(), turn.load(), tip.load());
            mutexLock(&lock);
            ready.swap(next);
            fresh = true;
            mutexUnlock(&lock);
            const u64 ns = armTicksToNs(armGetSystemTick() - began);
            if (ns < 16000000ull) svcSleepThread(16000000ull - ns);
        }
    }
    // this thread on core 1; a helper on core 2, and one on core 0 just under the screen's own thread, which mostly waits there
    void start_threads() {
        if (R_FAILED(threadCreate(&thread, work_entry, this, nullptr, 0x40000, 0x2C, 1))) return;
        static const int k_core[2] = {2, 0}, k_prio[2] = {0x2C, 0x2D};
        for (int i = 0; i < 2; i++) {
            Helper &h = helpers[bands - 1];
            h.front = this, h.band = bands;
            if (R_FAILED(threadCreate(&h.thread, help_entry, &h, nullptr, 0x40000, k_prio[i], k_core[i]))) continue;
            bands++;  // (before any thread runs: each reads it)
        }
        for (int i = 0; i < bands - 1; i++) threadStart(&helpers[i].thread);
        if (R_SUCCEEDED(threadStart(&thread))) threaded = true;
    }
    void stop_threads() {
        if (!threaded) return;
        stop.store(true);
        threadWaitForExit(&thread);
        threadClose(&thread);
        mutexLock(&steps);
        helpers_stop = true;
        condvarWakeAll(&go);
        mutexUnlock(&steps);
        for (int i = 0; i < bands - 1; i++) {
            threadWaitForExit(&helpers[i].thread);
            threadClose(&helpers[i].thread);
        }
        threaded = false;
    }
    // the banner at x, y of c, over what is there
    void draw_banner(Canvas &c, int x, int y, float t) {
        const int w = k_bw, h = k_bh;
        turn.store(yaw), tip.store(pitch);
        if (!threaded && (drawn_at < 0.0f || t - drawn_at >= 1.0f / 20.0f)) {  // (no thread to be had: here, twenty times a second)
            drawn_at = t;
            render(t, yaw, pitch);
            shown.swap(next);
        }
        mutexLock(&lock);
        if (fresh) shown.swap(ready), fresh = false;
        mutexUnlock(&lock);
        if (shown.size() == (size_t)w * h)  // (the background is in it already)
            for (int j = 0; j < h; j++) {
                if (y + j < 0 || y + j >= 720) continue;
                memcpy(c.px + (size_t)(y + j) * c.stride + x, shown.data() + (size_t)j * w, (size_t)w * 4);
            }
    }
    // The game's icon as the HOME Menu frames one: on a plate of white glass with round corners, wider than the icon, so a bar of glass
    // shows at each side; the icon's own corners rounded too. It bobs, and leans with the console.
    void draw_icon(Canvas &c, float t) {
        const int size = 240, pw = 400, ph = 304, r = 44;
        const int cx = 640 + (int)(yaw * 90.0f), cy = 330 + (int)(7.0f * std::sin(t * 1.7f)) + (int)(pitch * 60.0f);
        const int px = cx - pw / 2, py = cy - ph / 2;
        for (int k = 0; k < 6; k++) c.glass(px - 10 + k * 2, py + 18 + k * 2, pw + 20 - k * 4, ph - k * 4 + 8, r, 0xff505050u, 10);  // its shadow
        c.glass(px, py, pw, ph, r, F_WHITE, 200);
        c.glass(px + 6, py + 6, pw - 12, ph / 2 - 6, r - 6, F_WHITE, 110);  // the light on its upper half
        c.glass(px, py, pw, ph, r, F_WHITE, 0);
        const int ix = cx - size / 2, iy = cy - size / 2, ir = 30;
        if (icon.empty()) {
            c.round_rect(ix, iy, size, size, ir, F_EDGE);
            return;
        }
        c.glass(ix - 4, iy - 4, size + 8, size + 8, ir + 4, 0xff606060u, 60);
        for (int j = 0; j < size; j++) {
            if (iy + j < 0 || iy + j >= 720) continue;
            int inset = 0;
            const int dy = j < ir ? ir - j : j >= size - ir ? j - (size - ir - 1) : 0;
            if (dy)
                while (inset < ir && (ir - inset) * (ir - inset) + dy * dy > ir * ir) inset++;
            const int fy = std::max(0, j * 256 * 48 / size - 128), y0 = fy >> 8, y1 = std::min(47, y0 + 1), wy = fy & 255;
            u32 *row = c.px + (size_t)(iy + j) * c.stride;
            for (int i = inset; i < size - inset; i++) {
                const int fx = std::max(0, i * 256 * 48 / size - 128), x0 = fx >> 8, x1 = std::min(47, x0 + 1), wx = fx & 255;
                const u32 p[4] = {icon[y0 * 48 + x0], icon[y0 * 48 + x1], icon[y1 * 48 + x0], icon[y1 * 48 + x1]};
                const u32 k[4] = {(u32)(256 - wx) * (256 - wy), (u32)wx * (256 - wy), (u32)(256 - wx) * wy, (u32)wx * wy};
                u32 rr = 0, g = 0, b = 0;
                for (int n = 0; n < 4; n++) rr += (p[n] & 255) * k[n], g += (p[n] >> 8 & 255) * k[n], b += (p[n] >> 16 & 255) * k[n];
                if (ix + i >= 0 && ix + i < 1280) row[ix + i] = 0xff000000u | (b >> 16) << 16 | (g >> 16) << 8 | (rr >> 16);
            }
        }
    }
    // The buttons: a bar along the bottom, as a 3DS's HOME Menu has under its icons. Back on the left, small; then Settings, and Start
    // on the right in blue, each with an icon, its name, and in a small disc the pad's button that does the same. They take a touch too.
    static constexpr int k_bar_y = 628, k_back_w = 150, k_mid = (1280 + k_back_w) / 2;
    enum { B_NONE = -1, B_BACK, B_OPTIONS, B_START };
    int pressed = B_NONE;  // the one under a finger
    static int button_at(int x, int y) {
        if (y < k_bar_y || y >= 720 || x < 0 || x >= 1280) return B_NONE;
        return x < k_back_w ? B_BACK : x < k_mid ? B_OPTIONS : B_START;
    }
    // the pad's button for it, small, in a disc: its letter drawn as strokes in the disc's middle (the font's own is too large for it)
    static void badge(Canvas &c, int x, int y, const char *key, u32 disc, u32 ink) {
        c.round_rect(x, y, 26, 26, 13, disc);
        const float cx = x + 13.0f, cy = y + 13.0f, w = 2.2f;
        switch (key[0]) {
        case 'A':
            c.stroke(cx, cy - 6, cx - 4.6f, cy + 6, w, ink), c.stroke(cx, cy - 6, cx + 4.6f, cy + 6, w, ink);
            c.stroke(cx - 2.7f, cy + 2, cx + 2.7f, cy + 2, w, ink);
            break;
        case 'Y':
            c.stroke(cx - 4.6f, cy - 6, cx, cy + 0.5f, w, ink), c.stroke(cx + 4.6f, cy - 6, cx, cy + 0.5f, w, ink);
            c.stroke(cx, cy + 0.5f, cx, cy + 6, w, ink);
            break;
        case 'B':
            c.stroke(cx - 3.6f, cy - 6, cx - 3.6f, cy + 6, w, ink);
            c.stroke(cx - 3.6f, cy - 6, cx + 1, cy - 6, w, ink), c.stroke(cx + 1, cy - 6, cx + 3.4f, cy - 3.1f, w, ink);
            c.stroke(cx + 3.4f, cy - 3.1f, cx + 1, cy - 0.2f, w, ink), c.stroke(cx - 3.6f, cy - 0.2f, cx + 1.4f, cy - 0.2f, w, ink);
            c.stroke(cx + 1.4f, cy - 0.2f, cx + 4, cy + 2.9f, w, ink), c.stroke(cx + 4, cy + 2.9f, cx + 1.4f, cy + 6, w, ink);
            c.stroke(cx - 3.6f, cy + 6, cx + 1.4f, cy + 6, w, ink);
            break;
        }
    }
    void bar(Canvas &c) const {
        constexpr u32 k_bed = 0xffd2cecau, k_plate = 0xfff6f4f2u, k_plate_down = 0xffdedad6u, k_shade = 0xffb4b0acu, k_blue_down = 0xffc47420u,
                      k_blue_shade = 0xffa86018u;
        c.rect(0, k_bar_y, 1280, 720 - k_bar_y, k_bed);
        c.rect(0, k_bar_y, 1280, 2, k_shade);
        const int y = k_bar_y + 10, h = 720 - k_bar_y - 20, cy = y + h / 2;
        auto plate = [&](int x, int w, int which, bool blue) {
            const bool down = pressed == which;
            c.round_rect(x, y + 3, w, h, 16, blue ? k_blue_shade : k_shade);  // its lower edge
            c.round_rect(x, y + (down ? 2 : 0), w, h, 16, blue ? (down ? k_blue_down : F_BLUE) : (down ? k_plate_down : k_plate));
            return down ? 2 : 0;
        };
        {  // back: an arrow to the left
            const int d = plate(8, k_back_w - 14, B_BACK, false);
            c.tri(62, cy + d, 86, cy - 14 + d, 86, cy + 14 + d, F_TEXT);
            badge(c, 8 + k_back_w - 14 - 8 - 26, y + 7 + d, "B", F_TEXT, F_WHITE);
        }
        auto wide = [&](int x, int w, int which, bool blue, const char *label, const char *key) {
            const int d = plate(x, w, which, blue);
            const u32 ink = blue ? F_WHITE : F_TEXT;
            const int total = 34 + 16 + text_w(label, 2), ix = x + (w - total) / 2, iy = cy + d;
            if (which == B_START) {  // a triangle pointing right: go
                c.tri(ix + 4, iy - 16, ix + 4, iy + 16, ix + 32, iy, ink);
            } else {  // three sliders
                static const int k_knob[3] = {9, 23, 14};
                for (int k = 0; k < 3; k++) {
                    const float ly = iy - 11.0f + k * 11.0f;
                    c.stroke(ix + 1.0f, ly, ix + 33.0f, ly, 3.0f, ink);
                    c.round_rect(ix + k_knob[k] - 6, (int)ly - 6, 12, 12, 6, ink);
                    c.round_rect(ix + k_knob[k] - 3, (int)ly - 3, 6, 6, 3, blue ? F_BLUE : k_plate);
                }
            }
            c.text(ix + 34 + 16, iy - 16, label, ink, 2);
            badge(c, x + w - 10 - 26, y + 7 + d, key, blue ? F_WHITE : F_TEXT, blue ? F_BLUE : F_WHITE);  // in its top right corner
        };
        wide(k_back_w, k_mid - k_back_w - 6, B_OPTIONS, false, "Settings", "Y");
        wide(k_mid, 1280 - k_mid - 8, B_START, true, "Start", "A");
    }
    // true: c was drawn anew. false (only with the GPU): it is as it was, and only the banner's vertices (verts) are new
    bool draw(Canvas &c, const std::string &title, bool icon_view) {
        const u64 now = armGetSystemTick();
        const float t = seconds();
        move(std::min(0.1f, (float)(armTicksToNs(now - last) / 1000) / 1e6f));
        last = now;
        const bool gpu_banner = gpu && model && !icon_view;
        if (gpu_banner) {
            const u64 began = armGetSystemTick();
            const float sway = model->Animated() ? 0.0f : 0.38f * std::sin(t * 0.9f);
            banner3d::Render(*model, t, yaw + sway, pitch, nullptr, k_bw, k_bh, 0xffe6e4e4u, 1, 0, &verts);
            vertex_ticks += armGetSystemTick() - began;
            frames_drawn++;
            if (still_drawn) return false;
        }
        still_drawn = gpu_banner;
        for (int y = 0; y < 720; y++) memcpy(c.px + (size_t)y * c.stride, bg.data() + (size_t)y * 1280, 1280 * 4);
        const std::string name = plain_name(title, (1280 - 96) / 32);
        c.text((1280 - text_w(name, 2)) / 2, 30, name.c_str(), F_TEXT, 2);
        // (the corner's label only where a long name leaves it room)
        if ((1280 + text_w(name, 2)) / 2 + 24 < 1280 - 56 - text_w("3ds-nx")) c.text(1280 - 56 - text_w("3ds-nx"), 38, "3ds-nx", F_DIM);
        wanted.store(model && !icon_view && !gpu);
        if (gpu_banner) {
        } else if (model && !icon_view) draw_banner(c, k_bx, k_by, t);
        else draw_icon(c, t);
        bar(c);
        return true;
    }
};
}  // namespace

Result run(const char *game, const char *game_dir, Options &o, int argc, char **argv) {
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
    const std::string whole_title = title;  // (the banner's screen has room for more of it, and cuts it itself)
    if (title.size() > 34) title = title.substr(0, 33) + "~";

    // The screen: the GPU's where this build has it (banner_dk.cpp: the banner at the display's sixty frames a second), the display's
    // plain framebuffer otherwise, everything drawn by this program. A start that ended while the GPU's screen was being set up leaves
    // its mark on the card, and the next ones use the plain one.
    static const char *const k_trying = "sdmc:/3ds-nx/launch/start-screen-gpu.trying";
    Framebuffer fb;
    bool gpu = false;
    u32 gpu_frames = 0;
    std::vector<u32> gpu_canvas;
    if (nx_banner_dk_open) {
        if (FILE *f = fopen(k_trying, "rb")) {
            fclose(f);
            LOG("[launch] the start screen's GPU drawing did not get through its first frames the last time (%s is there): drawn in software\n", k_trying);
        } else {
            mkdir("sdmc:/3ds-nx", 0777);
            mkdir("sdmc:/3ds-nx/launch", 0777);
            if (FILE *m = fopen(k_trying, "wb")) fclose(m);
            gpu = nx_banner_dk_open(nwindowGetDefault());
            if (!gpu) remove(k_trying);
        }
    }
    auto plain_screen = [&] {
        if (R_FAILED(framebufferCreate(&fb, nwindowGetDefault(), 1280, 720, PIXEL_FORMAT_RGBA_8888, 2))) return false;
        framebufferMakeLinear(&fb);
        return true;
    };
    if (gpu) gpu_canvas.assign(1280 * 720, 0xff000000u);
    else if (!plain_screen()) return Result::Start;
    // The options, laid out as a console's settings are: the sections down the left with the start button under them, the chosen
    // section's rows on the right, a few lines about the chosen row under those, and what the buttons do along the bottom.
    constexpr u32 S_BG = 0xff2d2d2du, S_LINE = 0xff5a5a5au, S_TEXT = 0xffffffffu, S_DIM = 0xffa8a8a8u, S_HI = 0xffc5ff00u /* (0, 255, 197) */,
                  S_ROW = 0xff3c3c3cu, S_VALUE = 0xffe3c300u /* (0, 195, 227) */, S_INK = 0xff1a1412u;
    struct Section {
        const char *name;
        std::vector<int> rows;
    };
    const std::vector<Section> sections = {
        {"General", {R_SLOT, R_LANGUAGE, R_FPS}},
        {"Graphics", {R_RENDERER, R_RES_HANDHELD, R_RES_DOCKED, R_LAYOUT}},
        {"Controls", {R_NEW3DS}},
        {"Start screen", {R_VIEW, R_SHOW}},
    };
    const int n_sections = (int)sections.size();
    int section = 0, item = 0;  // section == n_sections: the start button
    const int side_x = 48, side_w = 330, row_h = 56, pitch = 68, top = 124, px = 450, pw = 774, start_y = 672 - 24 - 64;
    bool in_rows = false;       // the rows on the right have the cursor (else the sections)
    static const char *k_label[R_COUNT] = {"Renderer", "Save slot", "Resolution (handheld)", "Resolution (docked)", "Screen layout", "Show FPS",
                                          "Game language", "New 3DS mode", "This screen shows", "Show this screen"};
    auto change = [&](int row, int step) {
        switch (row) {
        case R_RENDERER:
            if (choices > 1) do saved.renderer = (saved.renderer + step + k_count) % k_count;
                while (!there[saved.renderer]);
            break;
        case R_RES_HANDHELD: o.res_handheld = (o.res_handheld + step + 4) % 5 + 1; break;
        case R_RES_DOCKED: o.res_docked = (o.res_docked + step + 4) % 5 + 1; break;
        case R_LAYOUT: o.layout = (o.layout + step + layouts::count()) % layouts::count(); break;
        case R_FPS: o.show_fps = !o.show_fps; break;
        case R_SLOT: o.save_slot = (o.save_slot - 1 + step + 9) % 9 + 1; break;
        case R_LANGUAGE: {  // the console's, then each the game has, in turn (the game is told it as it starts: at once)
            int l = o.language_known ? o.language : -1;
            for (int k = 0; k < 13; k++) {
                l += step;
                if (l < -1) l = 11;
                if (l > 11) l = -1;
                if (l == -1 || (o.languages >> l & 1)) break;
            }
            o.language = l, o.language_known = true;
            break;
        }
        case R_NEW3DS: o.new_3ds = !o.new_3ds; break;  // (the game is told as it starts: at once)
        case R_VIEW: o.start_view = !o.start_view; break;
        case R_SHOW: saved.show = !saved.show; break;
        }
    };
    auto value = [&](int row, char *v, size_t size, u32 &colour) {
        colour = S_VALUE;
        switch (row) {
        case R_RENDERER:
            snprintf(v, size, choices > 1 ? "< %s >" : "%s", k_renderers[saved.renderer].label);
            colour = k_renderers[saved.renderer].colour;
            break;
        case R_RES_HANDHELD: snprintf(v, size, "< %dx  %dx%d >", o.res_handheld, 400 * o.res_handheld, 240 * o.res_handheld); break;
        case R_RES_DOCKED: snprintf(v, size, "< %dx  %dx%d >", o.res_docked, 400 * o.res_docked, 240 * o.res_docked); break;
        case R_LAYOUT: snprintf(v, size, "< %s >", layouts::at(o.layout).name.c_str()); break;
        case R_FPS: snprintf(v, size, "%s", o.show_fps ? "On" : "Off"); break;
        case R_SLOT:
            snprintf(v, size, "< %d >", o.save_slot);
            if (o.slots_used >> o.save_slot & 1) colour = C_GREEN;
            break;
        case R_LANGUAGE:
            if (o.language_known && o.language >= 0) snprintf(v, size, "< %s >", k_languages[o.language]);
            else if (o.language_known) snprintf(v, size, "< Console's (%s) >", k_languages[console_pick(o)]);
            else snprintf(v, size, "< As the game last had it >");
            break;
        case R_NEW3DS:
            snprintf(v, size, "%s", o.new_3ds ? "On" : "Off");
            if (o.new_3ds) colour = C_ACCENT;
            break;
        case R_VIEW: snprintf(v, size, "< %s >", o.start_view ? "The game's icon" : "The 3D banner"); break;
        case R_SHOW: snprintf(v, size, "%s", saved.show ? "Yes" : "No"); break;
        }
    };
    auto about = [&](int row) -> std::string {
        switch (row) {
        case R_RENDERER: return k_renderers[saved.renderer].description;
        case R_RES_HANDHELD: return "How many times the 3DS's 400x240 the game is drawn at with the console in your hands.";
        case R_RES_DOCKED: return "How many times the 3DS's 400x240 the game is drawn at with the console in its dock.";
        case R_LAYOUT: return "Where the 3DS's two screens go on this one. More layouts, and which of them R3 goes through, are in the game's menu "
                              "(+ and -).";
        case R_FPS: return "The frame rate, in a corner while the game plays.";
        case R_SLOT:
            return std::string("Nine saves of the game, each on its own. Slot ") + (char)('0' + o.save_slot) +
                   (o.slots_used >> o.save_slot & 1 ? " has a save." : " is empty: the game starts new on it.");
        case R_LANGUAGE: return "The language the game is told the console is set to.";
        case R_NEW3DS:
            return "The game is told the console is a New 3DS. Turn it on only for a game that needs the second stick or the ZL and ZR "
                   "buttons and does not take them without it. A game may turn other New 3DS extras on too, which can change how it "
                   "looks or runs: leave it off everywhere else.";
        case R_VIEW: return "What the screen before the game shows: the game's 3D banner, moving, or its icon.";
        case R_SHOW: return "No: the game starts at once. Hold B while it starts to see this screen again.";
        }
        return "";
    };
    Result out = Result::Start;
    bool done = false;
    bool front_view = true;  // the banner and its two buttons; false: the options
    Front front;
    front.gpu = gpu;
    front.load(game_dir);
    // the GPU's screen given up (it refused something): the plain one from here on
    auto give_up_gpu = [&] {
        nx_banner_dk_close();
        remove(k_trying);
        gpu = front.gpu = false, front.still_drawn = false;
        if (!plain_screen()) return false;
        if (front.model) front.start_threads();
        return true;
    };
    if (gpu && front.model && !nx_banner_dk_model(front.model.get()) && !give_up_gpu()) return Result::Start;
    // a frame: what to draw on, then that shown (anew: the picture changed; banner: the model's vertices, drawn over it by the GPU)
    auto begin = [&]() -> Canvas {
        if (gpu) return Canvas{gpu_canvas.data(), 1280};
        u32 stride;
        u32 *px = (u32 *)framebufferBegin(&fb, &stride);
        return Canvas{px, stride / 4};
    };
    auto end = [&](bool anew, const banner3d::Frame *banner) {
        if (!gpu) {
            framebufferEnd(&fb);
            return;
        }
        if (nx_banner_dk_frame(anew ? gpu_canvas.data() : nullptr, banner, Front::k_bx, Front::k_by, Front::k_bw, Front::k_bh)) {
            if (++gpu_frames == 30) remove(k_trying);
        } else if (!give_up_gpu()) {
            done = true;
        }
    };
    hidInitializeTouchScreen();
    bool touching = false;
    int touch_began = Front::B_NONE, touch_last = Front::B_NONE;
    while (!done && appletMainLoop()) {
        padUpdate(&pad);
        u64 down = padGetButtonsDown(&pad);
        if (front_view) {
            HidTouchScreenState ts{};
            const bool now = hidGetTouchScreenStates(&ts, 1) && ts.count > 0;
            int fired = Front::B_NONE;
            if (now) {
                touch_last = Front::button_at((int)ts.touches[0].x, (int)ts.touches[0].y);
                if (!touching) touch_began = touch_last;
            } else if (touching) {
                if (touch_began == touch_last) fired = touch_began;
                touch_began = touch_last = Front::B_NONE;
            }
            touching = now;
            const int under = now && touch_began == touch_last ? touch_began : Front::B_NONE;
            if (under != front.pressed) front.pressed = under, front.still_drawn = false;
            if (fired == Front::B_START) down |= HidNpadButton_A;
            if (fired == Front::B_OPTIONS) down |= HidNpadButton_Y;
            if (fired == Front::B_BACK) down |= HidNpadButton_B;
            if (down & (HidNpadButton_A | HidNpadButton_Plus)) done = true;
            if (down & HidNpadButton_Y) front_view = false, front.wanted.store(false), front.still_drawn = false;
            if (down & HidNpadButton_B) {  // leave without starting
                out = Result::Quit;
                break;
            }
            Canvas c = begin();
            const bool icon_view = o.start_view != 0;
            const bool anew = front.draw(c, whole_title, icon_view);
            end(anew, gpu && front.model && !icon_view ? &front.verts : nullptr);
            continue;
        }
        const bool up = down & (HidNpadButton_Up | HidNpadButton_StickLUp), dn = down & (HidNpadButton_Down | HidNpadButton_StickLDown);
        const bool left = down & (HidNpadButton_Left | HidNpadButton_StickLLeft), right = down & (HidNpadButton_Right | HidNpadButton_StickLRight);
        bool back = (down & HidNpadButton_Y) != 0;  // to the banner
        {  // a touch: a section, a row (on its value: the one before or the one after, by the half touched), the start button, Back
            HidTouchScreenState ts{};
            const bool now = hidGetTouchScreenStates(&ts, 1) && ts.count > 0;
            const bool tap = now && !touching;
            touching = now;
            const int tx = tap ? (int)ts.touches[0].x : -1, ty = tap ? (int)ts.touches[0].y : -1;
            if (tap && ty >= 672 && tx < 260) {
                down |= HidNpadButton_B;
            } else if (tap && tx >= side_x && tx < side_x + side_w) {
                if (ty >= start_y && ty < start_y + 64) done = true;
                for (int i = 0; i < n_sections; i++)
                    if (ty >= top + i * pitch - 6 && ty < top + i * pitch + row_h + 6) section = i, item = 0, in_rows = false;
            } else if (tap && section < n_sections && tx >= px && tx < px + pw) {
                const std::vector<int> &rows = sections[section].rows;
                for (int k = 0; k < (int)rows.size(); k++) {
                    if (ty < top + k * pitch - 6 || ty >= top + k * pitch + row_h + 6) continue;
                    in_rows = true, item = k;
                    char v[64];
                    u32 colour;
                    value(rows[k], v, sizeof v, colour);
                    const int vw = text_w(v), vx = px + pw - 20 - vw;
                    if (tx >= vx - 24) change(rows[k], tx < vx + vw / 2 ? -1 : 1);
                }
            }
        }
        if (down & HidNpadButton_Plus) done = true;
        if (!in_rows) {
            if (up) section = (section + n_sections) % (n_sections + 1), item = 0;
            if (dn) section = (section + 1) % (n_sections + 1), item = 0;
            if (section == n_sections) {
                if (down & HidNpadButton_A) done = true;
            } else if ((down & HidNpadButton_A) || right) {
                in_rows = true, item = 0;
            }
            if (down & HidNpadButton_B) back = true;
        } else {
            const std::vector<int> &rows = sections[section].rows;
            const int n = (int)rows.size();
            if (up) item = (item + n - 1) % n;
            if (dn) item = (item + 1) % n;
            if (left) change(rows[item], -1);
            if (right || (down & HidNpadButton_A)) change(rows[item], 1);
            if (down & HidNpadButton_B) in_rows = false;
        }
        if (back) {  // (the banner's screen is drawn anew: what is on the canvas is this one)
            front_view = true, front.still_drawn = false;
            continue;
        }

        Canvas c = begin();
        // the cursor's frame around a box: a ring in the highlight colour
        auto ring = [&](int bx, int by, int bw, int bh) {
            c.round_rect(bx - 5, by - 5, bw + 10, bh + 10, 10, S_HI);
            c.round_rect(bx - 2, by - 2, bw + 4, bh + 4, 7, S_BG);
        };
        c.rect(0, 0, 1280, 720, S_BG);
        c.text(72, 30, title.c_str(), S_TEXT, 2);
        if (72 + text_w(title, 2) + 24 < 1280 - 72 - text_w("3ds-nx")) c.text(1280 - 72 - text_w("3ds-nx"), 38, "3ds-nx", S_DIM);  // (where a long name leaves room)
        c.rect(40, 88, 1200, 1, S_LINE);
        // the sections, and the start button under them
        for (int i = 0; i < n_sections; i++) {
            const int y = top + i * pitch;
            const bool here = i == section;
            if (here && !in_rows) ring(side_x, y, side_w, row_h);
            if (here) c.rect(side_x + 10, y + 12, 4, row_h - 24, S_HI);
            c.text(side_x + 28, y + 20, sections[i].name, here ? S_HI : S_TEXT);
        }
        {
            const int y = start_y;
            const bool here = section == n_sections;
            c.round_rect(side_x, y, side_w, 64, 32, here ? S_HI : S_ROW);
            const char *start = "Start the game";
            c.text(side_x + (side_w - text_w(start)) / 2, y + 24, start, here ? S_INK : S_TEXT);
        }
        c.rect(410, 108, 1, 672 - 24 - 108, S_LINE);
        // the chosen section's rows
        if (section < n_sections) {
            const std::vector<int> &rows = sections[section].rows;
            for (int k = 0; k < (int)rows.size(); k++) {
                const int r = rows[k], y = top + k * pitch;
                const bool here = in_rows && k == item;
                c.rect(px, y + row_h + 6, pw, 1, S_LINE);
                if (here) ring(px, y, pw, row_h);
                c.text(px + 20, y + 20, k_label[r], S_TEXT);
                if (r == R_SLOT)  // the nine slots, a box each: filled where there is a save, ringed where this one is
                    for (int i = 1; i <= 9; i++) {
                        const int bx = px + 200 + (i - 1) * 36, by = y + 14;
                        const bool used = o.slots_used >> i & 1;
                        if (i == o.save_slot) c.round_rect(bx - 3, by - 3, 34, 34, 8, S_HI);
                        c.round_rect(bx, by, 28, 28, 6, used ? C_GREEN : S_ROW);
                        const char d[2] = {(char)('0' + i), 0};
                        c.text(bx + 6, by + 6, d, used ? S_INK : S_DIM);
                    }
                char v[64];
                u32 colour;
                value(r, v, sizeof v, colour);
                c.text(px + pw - 20 - text_w(v), y + 20, v, colour);
            }
            // what the chosen row is for (the first row's, while the cursor is on the sections)
            const int shown = rows[in_rows ? item : 0];
            int ly = top + (int)rows.size() * pitch + 20;
            for (const std::string &l : wrap(about(shown).c_str(), pw - 40)) {
                c.text(px + 20, ly, l.c_str(), shown == R_NEW3DS && o.new_3ds ? C_ACCENT : S_DIM);
                ly += 24;
            }
        } else {
            c.text(px + 20, top + 20, "A or + starts the game with these options.", S_DIM);
        }
        c.rect(40, 672, 1200, 1, S_LINE);
        c.tri(52, 696, 68, 686, 68, 706, S_TEXT);  // (Back: a touch here does it)
        c.text(80, 720 - 32, "Back", S_TEXT);
        const char *help = in_rows ? "Left/Right  Change      B  Back      +  Start" : "A  OK      B  Back      +  Start";
        c.text(1280 - 72 - text_w(help), 720 - 32, help, S_TEXT);
        end(true, nullptr);
    }
    front.close();
    if (gpu) {
        nx_banner_dk_close();
        remove(k_trying);
    } else {
        framebufferClose(&fb);
    }
    if (out == Result::Quit) return out;
    write_saved(game, saved, o);
    apply();
    return Result::Start;
}
Options defaults() {
    Options o{};
    o.res_handheld = 3, o.res_docked = 4, o.layout = 0, o.show_fps = false, o.soft = false, o.precise = 1, o.precise_choice = -1;
    o.gpu_effects = true, o.gpu_vs = 1, o.shader_bar = true, o.r3_layouts = layouts::all_bits();
    o.show_res = o.show_stats = false;
    o.log_level = 1;
    o.language = -1, o.language_known = false, o.languages = 0, o.console_language = -1;
    o.save_slot = 1, o.slots_used = 0;
    o.local_play = 1;
    o.one_eye = 1;
    o.new_3ds = 0;
    o.start_view = default_start_view ? 1 : 0;
    return o;
}
void save_options(const char *game, const Options &o, bool reset_screen) {
    Options ignored = o;
    Saved s = read_saved(game, ignored);
    if (reset_screen) s = Saved{};
    write_saved(game, s, o);
}
}  // namespace launch
