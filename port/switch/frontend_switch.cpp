// The Switch frontend: start-up, VBlank pacing, the two 3DS screens drawn into a 1280x720 framebuffer, Joy-Con / Pro Controller input,
// the touch screen as the bottom screen, the console's keyboard applet for the game's keyboard, and the HOME menu.
//
// Graphics are the runtime's software rasterizer (gpu/raster.cpp, which has NEON paths for AArch64). The game's 3DS screens come out of
// guest memory, are converted to RGBA here and scaled to the chosen layout.
//
// Files on the SD card (RECOMP_GAME_NAME is set by tools/switch/build_switch.py):
//   sdmc:/switch/3ds-nx/<game>.nro         this program, with the game's recompiled code linked in
//   sdmc:/3ds-nx/games/<game>/             exheader.bin, code.bin, romfs.bin, exefs/ (the game's files, from your own dump), and
//                                          system_archives/ (the shared font, Mii data, bad-word list, from your own 3DS)
//   sdmc:/3ds-nx/saves/<title id>/         saves and log.txt
//
// Controls: as on a 3DS (Plus = Start, Minus = Select); ZL/ZR as L/R, or as the Circle Pad Pro's when a game reads it; right stick =
// C-stick. Touch the screen where the bottom screen is drawn. L-stick press: a pointer on the bottom screen (docked play), moved by the
// left stick, ZR touches; L-stick press again gives the stick back to the game (as Toronja has it). R-stick press: the next screen
// layout (of the ones the menu chose). + and - pressed together: the options menu; held together 6 s, the game closes cleanly.
#include <switch.h>

#include <pthread.h>
#include <sys/stat.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <filesystem>
#include <typeinfo>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "audio_iface.h"
#include "frontend.h"
#include "gpu_iface.h"
#include "kernel.h"
#include "launch_switch.h"
#include "loader.h"
#include "service.h"
#include "services/services.h"
#include "settings.h"
#include "share_switch.h"
namespace xfer {
void start();  // transfer_switch.cpp: the file server
}
namespace prof {
void start();  // prof_switch.cpp: the sampling profiler
void stop();
void register_current(const char *name);
}
#include "swkbd.h"

#ifndef RECOMP_GAME_NAME
#define RECOMP_GAME_NAME "game"
#endif

using namespace std::chrono;

// libnx: an application's exit goes through the applet manager (_appletSelfExit), even from an NRO, instead of back to the Homebrew loader
extern "C" u32 __nx_applet_exit_mode = 1;

std::string g_save_base = "sdmc:/3ds-nx/saves";
char **g_argv;
std::string g_start_game;

// ---------------------------------------------------------------- cores
// Core 0: this thread (VBlank), input, audio and presenting. Core 1: guest code (one guest thread runs at a time). Core 2: the GPU thread,
// which rasterizes in software and needs a core to itself. Core 3 is the system's.
static void pin_to(int core) { svcSetThreadCoreMask(CUR_THREAD_HANDLE, core, 1u << core); }
static bool profiling;  // (cfg.profile, for the game's threads as they start)
bool switch_profiling() { return profiling; }
void switch_guest_thread_started() {
    pin_to(1);
    prof::register_current("guest");  // (always: the menu can start the profiler later)
}

// sdmc:/3ds-nx/switch.txt, "name = value" lines, read at start: settings no menu shows, and where a game's options start before it has
// its own (launch_switch.cpp keeps those per game, in sdmc:/3ds-nx/launch/<game>.txt; no menu writes switch.txt)
static struct {
    int res_handheld = 3, res_docked = 4;  // internal resolution, times the 3DS's (1-5): gl_backend.cpp's gl_set_scale
    bool show_fps = false;
    bool gpu_effects = true;  // pictures the game makes into textures (frame copies, effects) kept on the GPU; 0: through memory
    int layout = 0;                        // the screens' layout (layouts below)
    bool gl = true;      // renderer = gl|soft: the GPU through OpenGL (gl_backend.cpp), or the runtime's software rasterizer
    int preload = 0;     // preload = 0|1: the last sessions' shaders made before the game starts (a bar), or while it runs (a notice)
    int vsync = 0;       // vsync = 0|1: eglSwapBuffers doesn't wait for the display, or does (gl_backend.cpp)
    int uber = 1;        // uber = 0|1: a new fragment state compiled on the spot (a stutter), or drawn at once with the uber shader
    int gpu_vs = 1;      // gpu_vs = 0|1|2: vertex programs on the CPU, on the GPU (gl_draw), or on the GPU with each checked once
    bool async_shaders = false;   // async_shaders = 0|1: stages made on the GPU thread, one a frame (a stutter each), or on a thread of their own
    int profile = 0;             // profile = 1: where the GPU thread and the game's threads spend their time, in the log (prof_switch.cpp)
    int transfer = 0;            // transfer = 1: a file server on the network while the game runs (transfer_switch.cpp)
    int gpu_threads = 3;         // the rasterizer's threads, the GPU thread included (gpu.cpp's GPU_THREADS)
    std::vector<int> worker_cores{0, 1};  // the core of each worker after the GPU thread (core 2)
    bool textures = true;  // textures = 0|1: texture packs from sdmc:/3ds-nx/textures/<title id>/ (runtime/gpu/texpack.cpp; gl renderer only)
    int texture_mb = 256;  // texture_mb: the texture pack's decoded pictures kept in memory
    bool mods = true;      // mods = 0|1: sdmc:/3ds-nx/mods/<title id>/romfs/ files over the game's (runtime/services/fs.cpp)
    bool shader_bar = true;  // shader_bar = 0|1: a bar at the bottom while shaders are made during the game (what a stutter then is)
} cfg;
static void read_config() {
    FILE *f = fopen("sdmc:/3ds-nx/switch.txt", "r");
    if (!f) return;
    char line[256];
    while (fgets(line, sizeof line, f)) {
        char key[64], val[128];
        if (line[0] == '#' || sscanf(line, " %63[a-z_] = %127[^\r\n]", key, val) != 2) continue;
        const std::string k = key;
        if (k == "gpu_threads") cfg.gpu_threads = std::clamp(atoi(val), 1, 4);
        else if (k == "renderer") cfg.gl = strncmp(val, "soft", 4) != 0;
        else if (k == "gpu_vs") cfg.gpu_vs = std::clamp(atoi(val), 0, 2);
        else if (k == "uber") cfg.uber = std::clamp(atoi(val), 0, 1);
        else if (k == "transfer") cfg.transfer = std::clamp(atoi(val), 0, 1);
        else if (k == "save_base") g_save_base = val;  // (a test's own folder of saves, e.g. to start as a card that never ran the game)
        else if (k == "profile") cfg.profile = std::clamp(atoi(val), 0, 1);
        else if (k == "vsync") cfg.vsync = std::clamp(atoi(val), 0, 1);
        else if (k == "preload") cfg.preload = std::clamp(atoi(val), 0, 1);
        else if (k == "async_shaders") cfg.async_shaders = atoi(val) != 0;
        else if (k == "res_handheld") cfg.res_handheld = std::clamp(atoi(val), 1, 5);
        else if (k == "res_docked") cfg.res_docked = std::clamp(atoi(val), 1, 5);
        else if (k == "show_fps") cfg.show_fps = atoi(val) != 0;
        else if (k == "gpu_effects") cfg.gpu_effects = atoi(val) != 0;
        else if (k == "layout") cfg.layout = std::clamp(atoi(val), 0, 3);
        else if (k == "textures") cfg.textures = atoi(val) != 0;
        else if (k == "texture_mb") cfg.texture_mb = std::clamp(atoi(val), 32, 2048);
        else if (k == "mods") cfg.mods = atoi(val) != 0;
        else if (k == "shader_bar") cfg.shader_bar = atoi(val) != 0;
        else if (k == "worker_cores") {
            cfg.worker_cores.clear();
            for (char *p = strtok(val, ", "); p; p = strtok(nullptr, ", ")) cfg.worker_cores.push_back(std::clamp(atoi(p), 0, 2));
        }
    }
    fclose(f);
}
namespace gpu {
void gl_set_scale(u32 handheld, u32 docked);  // gl_backend.cpp
void gl_menu_open(bool open);                 // gl_backend.cpp: shaders waiting are made while it's open
void gl_set_effects(bool on);                 // gl_backend.cpp: frame copies into textures on the GPU, or through memory
void gl_log_frame();                          // gl_backend.cpp: the next frame's draws into the log
void gl_precise_position(int how);             // gl_backend.cpp: "precise" on vertex programs' positions (the game's render.txt)
void gl_reset_caches();                       // gl_backend.cpp: textures, samplers, tables and shaders made again
void gl_runtime_shaders(u32 *waiting, u32 *made);  // gl_backend.cpp: shaders made during the game: waiting, made so far
void gl_depth_clamp(bool on);                 // gl_backend.cpp: depth past the near and far planes clamped, not clipped (the menu's)
void gl_compare_vertex(bool on);              // gl_backend.cpp: each vertex program's GPU result beside the CPU's, in the log
int gl_test_mode();  // gl_backend.cpp: the test it is running, -1 none
void gl_preload_progress(u32 *done, u32 *total);  // gl_backend.cpp: the last sessions' shaders made so far, of how many
}

bool switch_gl_enabled() { return cfg.gl; }
int switch_gpu_vs_mode() { return cfg.gpu_vs; }
int switch_uber_mode() { return cfg.uber; }
int switch_vsync() { return cfg.vsync; }
int switch_preload_mode() { return cfg.preload; }
bool switch_async_shaders() { return cfg.async_shaders; }  // gl_backend.cpp asks, at its first GL work

// GPU workers (gpu.cpp's pool, which declares this at global scope): tid 1, 2, ... after the GPU thread
void switch_gpu_worker_started(u32 tid) {
    const int core = tid >= 1 && tid - 1 < cfg.worker_cores.size() ? cfg.worker_cores[tid - 1] : 0;
    pin_to(core);
    LOG("[switch] GPU worker %u on core %d\n", tid, core);
}

// higher than the rest of our threads (0x3B, libnx's default; lower is higher): sound that's late is heard
static void raise_priority() { svcSetThreadPriority(CUR_THREAD_HANDLE, 0x2C); }

// measured for the watchdog: time the GPU thread spends on the game's command lists, and how often a guest thread wants the CPU
static std::atomic<u64> gpu_busy_ns{0};
static std::atomic<u32> guest_samples{0}, guest_busy_samples{0};

// threads of our own with a stack size we choose (libnx's default pthread stack is small for the rasterizer)
template <class F>
static void spawn(F fn, size_t stack, int core) {
    struct Box {
        F fn;
        int core;
    };
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setstacksize(&attr, stack);
    pthread_t pt;
    auto *box = new Box{fn, core};
    pthread_create(&pt, &attr, [](void *p) -> void * {
        auto *b = (Box *)p;
        pin_to(b->core);
        b->fn();
        delete b;
        return nullptr;
    }, box);
    pthread_detach(pt);
    pthread_attr_destroy(&attr);
}

// the console's time zone, for loader.cpp's local clock
long switch_utc_offset() {
    TimeCalendarTime cal;
    TimeCalendarAdditionalInfo info;
    u64 now = 0;
    if (R_FAILED(timeGetCurrentTime(TimeType_UserSystemClock, &now))) return 0;
    if (R_FAILED(timeToCalendarTimeWithMyRule(now, &cal, &info))) return 0;
    return info.offset;
}

// ---------------------------------------------------------------- the GPU thread
static std::mutex gpu_m;
static std::condition_variable gpu_cv;
static bool gpu_wake;

namespace kernel {
void frontend_wake() {
    {
        std::lock_guard<std::mutex> lk(gpu_m);
        gpu_wake = true;
    }
    gpu_cv.notify_one();
}
}  // namespace kernel
void frontend_live_text(const std::string &) {}
void frontend_live_key(const std::string &) {}
u32 host_mask(const char *) { return 0; }
void watch_report() {}

static void log_memory(const char *when) {
    LOG("[switch] guest memory at %p to %p\n", (void *)g_mem, (void *)(g_mem + 0x20010000u));  // (to place a crash report's addresses)
    u64 total = 0, used = 0;
    svcGetInfo(&total, InfoType_TotalMemorySize, CUR_PROCESS_HANDLE, 0);
    svcGetInfo(&used, InfoType_UsedMemorySize, CUR_PROCESS_HANDLE, 0);
    LOG("[switch] memory %s: %llu MB used of %llu MB\n", when, (unsigned long long)(used >> 20), (unsigned long long)(total >> 20));
}

// what ended the program, in the log: an exception nobody caught, or a call to exit()
static void on_terminate() {
    std::string what = "no exception";
    if (auto e = std::current_exception()) {
        try {
            std::rethrow_exception(e);
        } catch (const std::exception &x) {
            what = std::string(typeid(x).name()) + ": " + x.what();
        } catch (...) {
            what = "an exception that isn't a std::exception";
        }
    }
    LOG("[switch] std::terminate: %s\n", what.c_str());
    _exit(3);
}
static void on_exit() { LOG("[switch] exit() was called\n"); }

void frontend_init() {
    log_memory("before the GPU");
    LOG("[switch] start: GPU (gpu::init)\n");
    gpu::init();
    LOG("[switch] start: audio (audio::init)\n");
    audio::init();
    log_memory("after audio");
}

static void gl_present_if_due();  // below: with the GPU renderer, this thread also draws the screens (it holds the GL context)
static bool gl_presents;          // that renderer is on: no present_thread

// Closing: _exit closes vi and nvservices while this thread may still present (eglSwapBuffers) or draw: game K, busy to the last,
// closed with an Atmosphere fatal error 2349-0004 (libnx's binder) at each + and - (2026-12-03); game Z3, idle then, didn't. So it
// stops first, between command lists (gpu_park, gpu_parked).
static std::atomic<bool> gpu_park{false}, gpu_parked{false};

static void gpu_thread() {
    for (;;) {
        if (gpu_park) {
            gpu_parked = true;
            for (;;) svcSleepThread(1000000000ull);
        }
        {
            std::unique_lock<std::mutex> lk(gpu_m);
            gpu_cv.wait_for(lk, milliseconds(2), [] { return gpu_wake; });
            gpu_wake = false;
        }
        const u64 t0 = armTicksToNs(armGetSystemTick());
        kernel::gsp_process_gx();
        gpu_busy_ns += armTicksToNs(armGetSystemTick()) - t0;
        if (gl_presents) gl_present_if_due();
    }
}

// ---------------------------------------------------------------- screen layouts
struct Rect {
    int x, y, w, h;
    bool contains(int px, int py) const { return w > 0 && px >= x && py >= y && px < x + w && py < y + h; }
};
struct Layout {
    const char *name;
    Rect top, bottom;
};
// 1280x720: the top screen is 400x240, the bottom 320x240
static const Layout layouts[] = {
    {"side by side", {0, 120, 800, 480}, {800, 180, 480, 360}},
    {"large top", {0, 72, 960, 576}, {960, 240, 320, 240}},
    {"large bottom", {0, 0, 320, 192}, {320, 0, 960, 720}},
    {"top only", {40, 0, 1200, 720}, {0, 0, 0, 0}},
};
constexpr int NLAYOUTS = sizeof layouts / sizeof *layouts;
static std::atomic<int> layout_index{0};

// the pointer, in bottom-screen pixels, while it's on (L3, docked play): shown until pointer_until (~0 while on, 0 off)
static std::atomic<int> pointer_x{160}, pointer_y{120};
static std::atomic<u64> pointer_until{0};
static bool pointer_on;           // (the hid thread's)
static float pointer_fx = 160, pointer_fy = 120;

// ---------------------------------------------------------------- input
static u32 map_buttons(u64 h, bool z_too) {
    u32 b = 0;
    if (h & HidNpadButton_A) b |= BTN_A;
    if (h & HidNpadButton_B) b |= BTN_B;
    if (h & HidNpadButton_Minus) b |= BTN_SELECT;
    if (h & HidNpadButton_Plus) b |= BTN_START;
    if (h & HidNpadButton_Right) b |= BTN_RIGHT;
    if (h & HidNpadButton_Left) b |= BTN_LEFT;
    if (h & HidNpadButton_Up) b |= BTN_UP;
    if (h & HidNpadButton_Down) b |= BTN_DOWN;
    if (h & (HidNpadButton_R | (z_too ? HidNpadButton_ZR : 0))) b |= BTN_R;
    if (h & (HidNpadButton_L | (z_too ? HidNpadButton_ZL : 0))) b |= BTN_L;
    if (h & HidNpadButton_X) b |= BTN_X;
    if (h & HidNpadButton_Y) b |= BTN_Y;
    return b;
}

static s16 stick_axis(s32 v, float scale) {
    if (std::abs(v) < 3000) return 0;  // dead zone
    return (s16)std::clamp((int)lroundf(v * scale / JOYSTICK_MAX), -(int)scale, (int)scale);
}

// The game's keyboard: the console's own keyboard applet, which blocks, on a thread of its own
static std::atomic<bool> kb_busy{false};
static void keyboard_thread(swkbd::Request req) {
    SwkbdConfig kbd;
    char out[512] = {};
    bool ok = false;
    if (R_SUCCEEDED(swkbdCreate(&kbd, 0))) {
        swkbdConfigMakePresetDefault(&kbd);
        if (req.numpad) swkbdConfigSetType(&kbd, SwkbdType_NumPad);
        if (req.password) swkbdConfigMakePresetPassword(&kbd);
        if (!req.initial.empty()) swkbdConfigSetInitialText(&kbd, req.initial.c_str());
        if (!req.hint.empty()) swkbdConfigSetGuideText(&kbd, req.hint.c_str());
        if (!req.ok.empty()) swkbdConfigSetOkButtonText(&kbd, req.ok.c_str());
        if (req.max_len > 0) swkbdConfigSetStringLenMax(&kbd, (u32)req.max_len);
        ok = R_SUCCEEDED(swkbdShow(&kbd, out, sizeof out));
        swkbdClose(&kbd);
    }
    // a keyboard the game can't cancel gets back what it started with
    if (!ok && !req.can_cancel) swkbd::finish(req.initial, true);
    else swkbd::finish(ok ? std::string(out) : std::string(), ok);
    kb_busy = false;
}

static std::atomic<bool> quit_requested{false};  // + and - held: the VBlank loop ends and the game closes
// Closing: _exit closes hid (libnx's __appExit) while the controllers' thread still reads it, and padUpdate then aborts in a closed
// shared memory: an Atmosphere fatal error at each close with + and - (2026-12-03). That thread stops first (hid_stop, hid_stopped).
static std::atomic<bool> hid_stop{false}, hid_stopped{false};

// ---------------------------------------------------------------- the overlay: an options menu (+ and -) and the frame rate
// Drawn into a 1280x720 picture of its own, a pixel r | g << 8 | b << 16 | a << 24 (alpha 0: the game shows through), in libnx's console
// font (16x16, a bit a pixel), and laid over the screens: by gl_backend.cpp's gl_present, or blended into the framebuffer by present_thread.
// The 3DS has no stick buttons, so L3 (the pointer) and R3 (the next layout) are free in every game.
extern "C" const u8 default_font_bin[];
static u32 overlay_px[1280 * 720];
static int ov_x0 = 1280, ov_y0 = 720, ov_x1 = 0, ov_y1 = 0;  // what of it isn't clear
static std::atomic<bool> overlay_dirty{true};
static std::mutex menu_m;
static bool menu_open;
static int menu_sel;
static std::atomic<u32> fps_shown{0};

static void ov_rect(int x, int y, int w, int h, u32 c) {
    for (int j = std::max(0, y); j < std::min(720, y + h); j++)
        for (int i = std::max(0, x); i < std::min(1280, x + w); i++) overlay_px[j * 1280 + i] = c;
    ov_x0 = std::min(ov_x0, std::max(0, x)), ov_y0 = std::min(ov_y0, std::max(0, y));
    ov_x1 = std::max(ov_x1, std::min(1280, x + w)), ov_y1 = std::max(ov_y1, std::min(720, y + h));
}
static void ov_text(int x, int y, const char *s, u32 c) {
    // the text's box counts in what the next picture clears too (a line wider than the menu's panel left "close" on screen after it)
    const int n = (int)strlen(s);
    ov_x0 = std::min(ov_x0, std::max(0, x)), ov_y0 = std::min(ov_y0, std::max(0, y));
    ov_x1 = std::max(ov_x1, std::min(1280, x + 16 * n)), ov_y1 = std::max(ov_y1, std::min(720, y + 16));
    for (; *s; s++, x += 16) {
        const u16 *g = (const u16 *)default_font_bin + 16 * (u8)*s;
        for (int j = 0; j < 16; j++)
            for (int i = 0; i < 16; i++)
                if (g[j] & (0x8000 >> i) && x + i >= 0 && x + i < 1280 && y + j >= 0 && y + j < 720) overlay_px[(y + j) * 1280 + x + i] = c;
    }
}
static constexpr u32 OV_PANEL = 0xd8201810u, OV_TEXT = 0xffe8e8e8u, OV_DIM = 0xff909090u, OV_HI = 0xff40c8ffu, OV_BAR = 0xe0603020u;

static const char *k_layout_names[] = {"Side by side", "Large top", "Large bottom", "Top only"};
static const char *k_language_names[] = {"Japanese", "English", "French", "German", "Italian", "Spanish", "Chinese (simplified)",
                                         "Korean", "Dutch", "Portuguese", "Russian", "Chinese (traditional)"};
// The menu has three views: the main one, the layouts R3 goes through, and Advanced (options only for a game that misbehaves with the
// defaults). Every option is the game's own (launch_switch.cpp keeps them in sdmc:/3ds-nx/launch/<game>.txt).
enum MenuItem {
    M_RES_HANDHELD, M_RES_DOCKED, M_LAYOUT, M_R3_LAYOUTS, M_FPS, M_SHADER_BAR, M_LANGUAGE, M_SHARE, M_ADVANCED, M_RESTORE, M_CLOSE_GAME,
    M_BACK,
    M_R3_0, M_R3_1, M_R3_2, M_R3_3,  // a layout each, in or out of R3's turn
    M_EFFECTS, M_VSHADERS, M_PRECISE, M_LOGFRAME,
    M_UP,  // back to the main view
    M_COUNT
};
enum MenuView { V_MAIN, V_LAYOUTS, V_ADVANCED };
static const std::vector<int> k_view_items[] = {
    {M_RES_HANDHELD, M_RES_DOCKED, M_LAYOUT, M_R3_LAYOUTS, M_FPS, M_SHADER_BAR, M_LANGUAGE, M_SHARE, M_ADVANCED, M_RESTORE, M_CLOSE_GAME,
     M_BACK},
    {M_R3_0, M_R3_1, M_R3_2, M_R3_3, M_UP},
    {M_EFFECTS, M_VSHADERS, M_PRECISE, M_LOGFRAME, M_UP},
};
// what a view says above its rows
static const std::vector<const char *> k_view_note[] = {
    {},
    {"R3 switches the screen layout among the ones", "turned on here (this game's own choice)."},
    {"Advanced: only for a game that doesn't look or", "run right with the defaults (one not tested yet).",
     "Change one at a time; Restore default options", "in the main view undoes them all."},
};
static int menu_view;     // MenuView
static int share_mode;    // share::OFF, NETWORK or WIRELESS (the menu's; off at every start)
static bool frame_asked;  // Advanced's "Log one frame": asked for, until the menu closes
static bool restore_asked, restored;  // "Restore default options": A pressed once (A again restores); restored since the menu opened
static unsigned r3_layouts = 15;      // the layouts R3 goes through, a bit each (the game's own)
static int precise_choice = -1;       // exact vertex depth: -1 the game's own choice, 0 off, 1 on (from the next start)
static int precise_game = 1, precise_now = 1;  // the game's own choice (its render.txt), and the one this session runs with
static std::atomic<int> quit_left{0};  // + and - held: seconds left before the game closes (0: not shown)

static int precise_wanted() { return precise_choice < 0 ? precise_game : precise_choice; }
static std::string menu_value(int item) {
    char b[64];
    switch (item) {
    case M_RES_HANDHELD: snprintf(b, sizeof b, "%dx (%dx%d)", cfg.res_handheld, 400 * cfg.res_handheld, 240 * cfg.res_handheld); return b;
    case M_RES_DOCKED: snprintf(b, sizeof b, "%dx (%dx%d)", cfg.res_docked, 400 * cfg.res_docked, 240 * cfg.res_docked); return b;
    case M_FPS: return cfg.show_fps ? "On" : "Off";
    case M_LAYOUT: return k_layout_names[layout_index.load() % NLAYOUTS];
    case M_R3_LAYOUTS: {
        const int n = __builtin_popcount(r3_layouts & 15);
        snprintf(b, sizeof b, n == 4 ? "All 4  >" : "%d of 4  >", n);
        return b;
    }
    case M_R3_0: case M_R3_1: case M_R3_2: case M_R3_3: return r3_layouts >> (item - M_R3_0) & 1 ? "On" : "Off";
    case M_EFFECTS: return cfg.gpu_effects ? "On" : "Off (slower, exact)";
    case M_VSHADERS: return cfg.gpu_vs ? "GPU" : "CPU (slower)";
    case M_PRECISE: {
        std::string s = precise_choice < 0 ? std::string("Game's choice (") + (precise_game ? "On" : "Off") + ")"
                                           : precise_choice ? "On" : "Off";
        if ((precise_wanted() != 0) != (precise_now != 0)) s += ", at next start";
        return s;
    }
    case M_SHADER_BAR: return cfg.shader_bar ? "On" : "Off";
    case M_ADVANCED: return ">";
    case M_RESTORE: return restore_asked ? "press A again" : restored ? "done" : "press A";
    case M_LOGFRAME: return frame_asked ? "asked" : "press A";
    case M_SHARE: {
        static const char *k_mode[] = {"Off", "Wi-Fi network", "Local wireless"};
        static const char *k_state[] = {"", " (waiting for toronja-link)", " (connected)", " (couldn't start)"};
        return std::string(k_mode[share_mode]) + (share_mode ? k_state[share::state() & 3] : "");
    }
    case M_LANGUAGE: {
        const int l = g_settings.language;
        std::string s = l < 0 || l > 11 ? "Console's" : k_language_names[l];
        if (l != kernel::cfg_language()) s += " (at next start)";
        return s;
    }
    default: return "";
    }
}
static const char *menu_label(int item) {
    static const char *k[M_COUNT] = {"Resolution (handheld)", "Resolution (docked)", "Screen layout", "Layouts on R3", "Show FPS",
                                     "Shader compile bar", "Game language", "Share screens", "Advanced options", "Restore default options",
                                     "Close the game", "Back to the game",
                                     "Side by side", "Large top", "Large bottom", "Top only",
                                     "GPU effects", "Vertex shaders", "Exact vertex depth", "Log one frame (bug report)",
                                     "Back"};
    return k[item];
}

// The shaders made while the game plays (cfg.shader_bar): a bar at the bottom while they are, which is what a stutter then is. deko3d's
// compile thread has a queue (made of made plus waiting since this burst began); OpenGL makes each on the spot, so its bar shows the
// count made in this burst and stays a moment after the last. overlay_tick keeps these; the preload's own count (top right) comes first.
static u32 bar_made, bar_total;   // in this burst: made, and made plus waiting (0: none waiting, a count only)
static bool bar_shown;
// the picture, again: the menu if it's open, the frame rate if it's asked for
static void build_overlay() {
    for (int j = ov_y0; j < ov_y1; j++) memset(&overlay_px[j * 1280 + ov_x0], 0, (ov_x1 - ov_x0) * 4);
    ov_x0 = 1280, ov_y0 = 720, ov_x1 = 0, ov_y1 = 0;
    if (cfg.show_fps) {
        char b[24];
        if (gpu::gl_test_mode() >= 0) snprintf(b, sizeof b, "%u FPS  TEST %d", fps_shown.load(), gpu::gl_test_mode());
        else snprintf(b, sizeof b, "%u FPS", fps_shown.load());
        ov_rect(8, 8, (int)strlen(b) * 16 + 16, 24, 0xa0000000u);
        ov_text(16, 12, b, fps_shown >= 29 ? 0xff60ff60u : fps_shown >= 20 ? 0xff60ffffu : 0xff6060ffu);
    }
    {  // the shaders being made in the background: a count in the top right corner while it lasts
        u32 done = 0, total = 0;
        gpu::gl_preload_progress(&done, &total);
        if (total && done < total) {
            char b[40];
            snprintf(b, sizeof b, "Shaders %u/%u", done, total);
            const int tw = (int)strlen(b) * 16 + 16;
            ov_rect(1280 - 8 - tw, 8, tw, 24, 0xa0000000u);
            ov_text(1280 - tw, 12, b, 0xffe8e8e8u);
        }
    }
    if (bar_shown) {  // the shaders being made during the game: a bar at the bottom
        char b[48];
        if (bar_total) snprintf(b, sizeof b, "Compiling shaders %u/%u", bar_made, bar_total);
        else snprintf(b, sizeof b, "Compiling shaders: %u", bar_made);
        const int tw = (int)strlen(b) * 16, bw = 240, w = tw + bw + 48, x = (1280 - w) / 2, y = 720 - 8 - 28;
        ov_rect(x, y, w, 28, 0xa0000000u);
        ov_text(x + 12, y + 6, b, 0xffe8e8e8u);
        const int bx = x + 12 + tw + 24, fill = bar_total ? (int)((u64)bw * std::min(bar_made, bar_total) / bar_total) : bw;
        ov_rect(bx, y + 10, bw, 8, 0xff404040u);
        ov_rect(bx, y + 10, fill, 8, bar_total ? 0xff40c0ffu : 0xff808080u);
    }
    std::lock_guard<std::mutex> lk(menu_m);
    if (menu_open) {
        // A row is one line, its label left and its value right, while both fit; else two, the value under the label (a long value
        // once ran over its label). A value wider than the panel is cut.
        const int w = 880, pad = 24, max_chars = (w - 2 * pad) / 16;
        const std::vector<int> &items = k_view_items[menu_view];
        const std::vector<const char *> &note = k_view_note[menu_view];
        std::vector<std::string> values;
        std::vector<int> heights;
        int h = 56 + (int)note.size() * 20 + (note.empty() ? 0 : 12) + 44;
        for (int it : items) {
            std::string v = menu_value(it);
            if ((int)v.size() > max_chars) v = v.substr(0, max_chars - 1) + "~";
            const bool two = !v.empty() && 16 * ((int)strlen(menu_label(it)) + 2 + (int)v.size()) > w - 2 * pad;
            values.push_back(v), heights.push_back(two ? 54 : 34), h += heights.back();
        }
        const int x = (1280 - w) / 2, y = std::max(0, (720 - h) / 2);
        ov_rect(x, y, w, h, OV_PANEL);
        ov_rect(x, y, w, 40, OV_BAR);
        static const char *k_view_name[] = {"3ds-nx", "3ds-nx: layouts on R3", "3ds-nx: advanced"};
        ov_text(x + 20, y + 12, k_view_name[menu_view], OV_TEXT);
        if (menu_view == V_MAIN) {
            char title[96];
            snprintf(title, sizeof title, "%.30s", g_game.name.c_str());
            ov_text(x + w - 20 - 16 * (int)strlen(title), y + 12, title, OV_DIM);
        }
        int ry = y + 56;
        for (const char *l : note) ov_text(x + pad, ry, l, OV_DIM), ry += 20;
        if (!note.empty()) ry += 12;
        for (size_t i = 0; i < items.size(); i++) {
            const bool sel = (int)i == menu_sel;
            if (sel) ov_rect(x + 8, ry - 6, w - 16, heights[i] - 4, 0xff503818u);
            ov_text(x + pad, ry, menu_label(items[i]), sel ? OV_HI : OV_TEXT);
            const std::string &v = values[i];
            if (!v.empty()) ov_text(x + w - pad - 16 * (int)v.size(), ry + (heights[i] > 34 ? 20 : 0), v.c_str(), sel ? OV_HI : OV_DIM);
            ry += heights[i];
        }
        ov_text(x + pad, y + h - 32, menu_view == V_MAIN ? "Up/Down choose  Left/Right/A change  B close" : "Up/Down choose  Left/Right/A change  B back",
                OV_DIM);
    }
    if (const int left = quit_left) {  // + and - held: the count before the game closes, over everything
        char b[64];
        snprintf(b, sizeof b, "Closing the game in %d s (keep holding + and -)", left);
        const int w = (int)strlen(b) * 16 + 40, x = (1280 - w) / 2, y = 720 - 120;
        ov_rect(x, y, w, 44, 0xf0102080u);
        ov_text(x + 20, y + 14, b, 0xffffffffu);
    }
}

// the game's options into its own file (launch_switch.cpp's), when the menu closes
static void save_game_options() {
    launch::Options o = launch::defaults();
    o.res_handheld = cfg.res_handheld, o.res_docked = cfg.res_docked, o.layout = cfg.layout, o.show_fps = cfg.show_fps, o.soft = !cfg.gl;
    o.precise_choice = precise_choice, o.gpu_effects = cfg.gpu_effects, o.gpu_vs = cfg.gpu_vs ? 1 : 0, o.shader_bar = cfg.shader_bar;
    o.r3_layouts = r3_layouts;
    launch::save_options(RECOMP_GAME_NAME, o, restored);  // (restored: the renderer and the screen before the game too)
}

// every option of the game back to its default: what launch::defaults() says, the language the console's
static void restore_defaults() {
    const launch::Options d = launch::defaults();
    cfg.res_handheld = d.res_handheld, cfg.res_docked = d.res_docked;
    gpu::gl_set_scale(cfg.res_handheld, cfg.res_docked);
    cfg.layout = d.layout, layout_index = d.layout;
    cfg.show_fps = d.show_fps, cfg.shader_bar = d.shader_bar;
    cfg.gpu_effects = d.gpu_effects, gpu::gl_set_effects(cfg.gpu_effects);
    cfg.gpu_vs = d.gpu_vs;
    r3_layouts = d.r3_layouts;
    precise_choice = d.precise_choice;
    if (g_settings.language != -1) g_settings.language = -1, settings_save();
}

// one press while the menu is open (the hid thread). toggle: + and - pressed together (they close it too). true when it closed
static bool menu_input(u64 down, bool toggle) {
    std::lock_guard<std::mutex> lk(menu_m);
    const std::vector<int> &items = k_view_items[menu_view];
    const int n = (int)items.size();
    const int step = down & HidNpadButton_Left ? -1 : (down & (HidNpadButton_Right | HidNpadButton_A)) ? 1 : 0;
    if (down & (HidNpadButton_Up | HidNpadButton_Down)) restore_asked = false;
    if (down & HidNpadButton_Up) menu_sel = (menu_sel + n - 1) % n;
    if (down & HidNpadButton_Down) menu_sel = (menu_sel + 1) % n;
    bool close = toggle;
    auto go = [&](int view, int sel) { menu_view = view, menu_sel = sel, restore_asked = false; };
    if ((down & HidNpadButton_B) && !close) {  // B: a view back to the main one, the main one closes
        if (menu_view == V_MAIN) close = true;
        else go(V_MAIN, menu_view == V_LAYOUTS ? 3 : 8);  // (the row it was opened from)
    } else if (step && !close) {
        const int it = items[menu_sel];
        switch (it) {
        case M_RES_HANDHELD: cfg.res_handheld = (cfg.res_handheld + step + 4) % 5 + 1; gpu::gl_set_scale(cfg.res_handheld, cfg.res_docked); break;
        case M_RES_DOCKED: cfg.res_docked = (cfg.res_docked + step + 4) % 5 + 1; gpu::gl_set_scale(cfg.res_handheld, cfg.res_docked); break;
        case M_FPS: cfg.show_fps = !cfg.show_fps; break;
        case M_LAYOUT: layout_index = (layout_index + NLAYOUTS + step) % NLAYOUTS; cfg.layout = layout_index; break;
        case M_R3_LAYOUTS: if (down & (HidNpadButton_A | HidNpadButton_Right)) go(V_LAYOUTS, 0); break;
        case M_R3_0: case M_R3_1: case M_R3_2: case M_R3_3: {
            const unsigned bit = 1u << (it - M_R3_0);
            if ((r3_layouts & ~bit) & 15) r3_layouts ^= bit;  // (one at least stays on)
            break;
        }
        case M_VSHADERS: cfg.gpu_vs = cfg.gpu_vs ? 0 : 1; break;  // switch_gpu_vs_mode() reads it at each draw
        case M_PRECISE: {  // game's choice, on, off; from the next start (gl_precise_position is read before the first shader)
            static const int k_order[] = {-1, 1, 0};
            int at = 0;
            while (at < 2 && k_order[at] != precise_choice) at++;
            precise_choice = k_order[(at + step + 3) % 3];
            break;
        }
        case M_SHADER_BAR: cfg.shader_bar = !cfg.shader_bar; break;
        case M_ADVANCED: if (down & (HidNpadButton_A | HidNpadButton_Right)) go(V_ADVANCED, 0); break;
        case M_RESTORE:
            if (down & HidNpadButton_A) {
                if (restore_asked) restore_defaults(), restored = true, restore_asked = false;
                else restore_asked = true;
            }
            break;
        case M_LOGFRAME:  // the first frame drawn after the menu closes, every draw of it, in the game's log.txt
            if (down & HidNpadButton_A) gpu::gl_log_frame(), frame_asked = true;
            break;
        case M_EFFECTS:
            cfg.gpu_effects = !cfg.gpu_effects;
            gpu::gl_set_effects(cfg.gpu_effects);
            break;
        case M_LANGUAGE: {  // the console's, then each the game has (its regions'), in turn
            const u32 offered = kernel::cfg_languages();
            int l = g_settings.language;
            for (int k = 0; k < 13; k++) {
                l += step;
                if (l < -1) l = 11;
                if (l > 11) l = -1;
                if (l == -1 || (offered >> l & 1)) break;
            }
            g_settings.language = l;
            settings_save();  // the game's settings.ini: it takes the language at its next start
            break;
        }
        case M_SHARE:  // (the network thread makes the link: a local wireless network takes the console off its Wi-Fi meanwhile)
            share_mode = (share_mode + 3 + step) % 3;
            if (share_mode) share::start(share_mode);
            else share::stop();
            break;
        case M_CLOSE_GAME:
            if (down & HidNpadButton_A) quit_requested = true;
            break;
        case M_BACK:
            if (down & HidNpadButton_A) close = true;
            break;
        case M_UP:
            if (down & HidNpadButton_A) go(V_MAIN, menu_view == V_LAYOUTS ? 3 : 8);
            break;
        }
    }
    if (close) {
        menu_open = false;
        frame_asked = restore_asked = false;
        cfg.layout = layout_index;  // (R3's last choice too: the layout shown is the one kept)
        save_game_options();
        restored = false;
        LOG("[switch] menu closed: resolution %dx handheld, %dx docked; fps %d; layout %d (R3 %x); gpu effects %d; vertex shaders %s; "
            "language %d; exact vertex depth %d; shader bar %d\n", cfg.res_handheld, cfg.res_docked, (int)cfg.show_fps, cfg.layout, r3_layouts,
            (int)cfg.gpu_effects, cfg.gpu_vs ? "GPU" : "CPU", g_settings.language, precise_choice, (int)cfg.shader_bar);
    }
    overlay_dirty = true;
    return close;
}

// the frame rate, once a second (the GPU thread's or present_thread's presenting asks)
static bool overlay_tick() {  // true: the overlay's picture changed
    static u64 last_frame;
    static u32 last_swaps;
    if (g_frame >= last_frame + 60) {
        const u32 sw = kernel::gsp_swaps(0);
        fps_shown = (u32)((sw - last_swaps) * 60 / std::max<u64>(1, g_frame - last_frame));
        last_swaps = sw;
        last_frame = g_frame;
        if (cfg.show_fps) overlay_dirty = true;
    }
    {  // the shader count: redrawn twice a second while it runs, once more when it ends; and the console's fast-load mode for as long
        // (the system's own loading-screen mode, CPU at 1785 MHz: the compiling is this thread's, and a third shorter with it), off after
        static u32 shown = ~0u;
        static u64 last;
        static bool boosting;
        u32 done = 0, total = 0;
        gpu::gl_preload_progress(&done, &total);
        const bool running = total && done < total;
        if (done != shown && (g_frame >= last + 30 || !running)) {
            shown = done;
            last = g_frame;
            overlay_dirty = true;
        }
        if (running != boosting) {
            boosting = running;
            appletSetCpuBoostMode(running ? ApmCpuBoostMode_FastLoad : ApmCpuBoostMode_Normal);
        }
        // the shaders made during the game (after the preload): a burst begins with the first made or waiting, and ends a second after
        // the last, with none waiting
        static u32 base_made, last_made = ~0u, last_waiting;
        static u64 last_change, last_drawn;
        u32 waiting = 0, made = 0;
        gpu::gl_runtime_shaders(&waiting, &made);
        if (last_made == ~0u || running) last_made = made, base_made = made;  // (the preload's are its count's)
        const bool changed = made != last_made || waiting != last_waiting;
        if (changed) {
            if (!bar_shown && cfg.shader_bar && !running) base_made = last_made, bar_shown = true;
            last_made = made, last_waiting = waiting, last_change = g_frame;
        }
        if (bar_shown) {
            bar_made = made - base_made;
            bar_total = waiting ? bar_made + waiting : 0;
            if (!cfg.shader_bar || (!waiting && g_frame >= last_change + 60)) bar_shown = false, base_made = made, overlay_dirty = true;
            else if (changed && g_frame >= last_drawn + 15) last_drawn = g_frame, overlay_dirty = true;
        }
    }
    if (!overlay_dirty.exchange(false)) return false;
    build_overlay();
    return true;
}
static bool overlay_visible() { return ov_x1 > ov_x0; }

// present_thread's: the overlay blended into the framebuffer, where it isn't clear
static void blend_overlay(u32 *px, u32 stride) {
    for (int j = ov_y0; j < ov_y1; j++)
        for (int i = ov_x0; i < ov_x1; i++) {
            const u32 o = overlay_px[j * 1280 + i], a = o >> 24;
            if (!a) continue;
            u32 &d = px[j * stride + i];
            u32 r = 0;
            for (int k = 0; k < 24; k += 8) r |= ((((o >> k) & 255) * a + ((d >> k) & 255) * (255 - a)) / 255) << k;
            d = r | 0xff000000u;
        }
}


static void hid_thread() {
    PadState pad;
    padInitializeAny(&pad);  // handheld, or the first controller
    hidInitializeTouchScreen();
    HidSixAxisSensorHandle six[3];
    hidGetSixAxisSensorHandles(&six[0], 1, HidNpadIdType_Handheld, HidNpadStyleTag_NpadHandheld);
    hidGetSixAxisSensorHandles(&six[1], 2, HidNpadIdType_No1, HidNpadStyleTag_NpadJoyDual);
    for (auto &h : six) hidStartSixAxisSensor(h);
#ifdef __SWITCH2__
    // A Joy-Con 2 slid on a table as a mouse (libounce's PadPointer, over hid's Nmouse): the bottom screen touched where it points, with
    // L/ZL or R/ZR held. A console or system that has no Nmouse just has no such pointer.
    static PadPointer mouse;
    const Result mouse_rc = padPointerInitialize(&mouse, 1280, 720);
    if (R_FAILED(mouse_rc)) LOG("[switch] no Joy-Con mouse (%x): touch and the L3 pointer only\n", mouse_rc);
#endif

    const auto period = nanoseconds(1000000000ll / 234);
    auto next = steady_clock::now();
    unsigned kb_serial = ~0u;
    for (;;) {
        next += period;
        std::this_thread::sleep_until(next);
        if (steady_clock::now() - next > period * 8) next = steady_clock::now();
        if (hid_stop) {
            for (auto &h : six) hidStopSixAxisSensor(h);
#ifdef __SWITCH2__
            if (R_SUCCEEDED(mouse_rc)) padPointerExit(&mouse);
#endif
            hid_stopped = true;
            return;
        }
        padUpdate(&pad);
        const u64 local_held = padGetButtons(&pad);
        u64 held = local_held;
        u64 down = padGetButtonsDown(&pad);
        HidAnalogStickState ls = padGetStickPos(&pad, 0), rs = padGetStickPos(&pad, 1);
        // the receiver's pad (screen sharing), with this console's: its buttons as if pressed here, its sticks where this one's are at rest
        share::Pad remote{};
        const bool has_remote = share::remote_pad(remote);
        {
            static const u64 k_bits[16] = {HidNpadButton_A, HidNpadButton_B, HidNpadButton_X, HidNpadButton_Y, HidNpadButton_Up, HidNpadButton_Down,
                                           HidNpadButton_Left, HidNpadButton_Right, HidNpadButton_L, HidNpadButton_R, HidNpadButton_Plus,
                                           HidNpadButton_Minus, HidNpadButton_ZL, HidNpadButton_ZR, HidNpadButton_StickL, HidNpadButton_StickR};
            static u64 remote_before;
            u64 remote_held = 0;
            if (has_remote)
                for (int i = 0; i < 16; i++)
                    if (remote.buttons >> i & 1) remote_held |= k_bits[i];
            held |= remote_held;
            down |= remote_held & ~remote_before;
            remote_before = remote_held;
            if (has_remote) {
                if (abs(ls.x) < 4000 && abs(ls.y) < 4000) ls.x = remote.lx, ls.y = remote.ly;
                if (abs(rs.x) < 4000 && abs(rs.y) < 4000) rs.x = remote.rx, rs.y = remote.ry;
            }
            if (const int l = share::take_layout_request(); l >= 0) layout_index = l == 1 ? 3 : l == 2 ? 2 : cfg.layout;
            if (const int f = share::take_fps_request(); f >= 0) cfg.show_fps = f != 0, overlay_dirty = true;
            share::set_status(fps_shown, cfg.show_fps, layout_index == 3 ? 1 : layout_index == 2 ? 2 : 0);
            static int share_state;
            if (const int st = share::state(); st != share_state) share_state = st, overlay_dirty = true;  // (the menu shows it)
        }

        // + and - pressed together: the menu, opened or closed. Held together 6 s: the game closes cleanly (frontend_run's end), a count
        // on screen from the first second. Neither reaches the game while they make the combination: a + or - alone is held back its
        // first 10 ticks (43 ms, time for the other to come), and both are kept from it until they are let go.
        constexpr u64 k_pm = HidNpadButton_Plus | HidNpadButton_Minus;
        constexpr u32 k_tick_hz = 234, k_quit_ticks = 6 * k_tick_hz, k_solo_ticks = 10;
        static u32 pm_ticks, solo_ticks;
        static bool pm_before, pm_block;
        const bool pm = (local_held & k_pm) == k_pm;  // (this console's own: the receiver's comes as a menu request)
        bool toggle = share::take_menu_request() || (pm && !pm_before);
        pm_before = pm;
        if (pm) {
            pm_block = true;
            ++pm_ticks;
            const int left = pm_ticks >= k_tick_hz ? (int)((k_quit_ticks - std::min(pm_ticks, k_quit_ticks) + k_tick_hz - 1) / k_tick_hz) : 0;
            if (left != quit_left) quit_left = left, overlay_dirty = true;
            if (pm_ticks == k_quit_ticks && !quit_requested) {
                LOG("[switch] + and - held 6 s: closing\n");
                quit_requested = true;
            }
        } else {
            pm_ticks = 0;
            if (quit_left) quit_left = 0, overlay_dirty = true;
        }
        if (!(local_held & k_pm)) pm_block = false;
        solo_ticks = (local_held & k_pm) && !pm ? solo_ticks + 1 : 0;
        if (pm_block || (solo_ticks && solo_ticks <= k_solo_ticks)) held &= ~(k_pm & local_held);  // (the receiver's own + and - still pass)

        bool in_menu;
        {
            std::lock_guard<std::mutex> lk(menu_m);
            in_menu = menu_open;
            if (!in_menu && toggle) {
                menu_open = in_menu = true;
                menu_view = V_MAIN, menu_sel = 0, restore_asked = false;
                overlay_dirty = true;
                down = 0, toggle = false;
            }
        }
        if (in_menu) {  // the game gets nothing meanwhile
            menu_input(down, toggle);
            kernel::hid_extra_pad(0, 0, false, false, false);
            kernel::hid_update(0, 0, 0, false, 0, 0);
            continue;
        }
        // R3: the next screen layout of the ones the menu's "Layouts on R3" has on (kept when the menu next closes)
        if (down & HidNpadButton_StickR) {
            const int l = layout_index;
            for (int k = 1; k <= NLAYOUTS; k++)
                if (r3_layouts >> ((l + k) % NLAYOUTS) & 1) {
                    layout_index = (l + k) % NLAYOUTS;
                    break;
                }
        }

        const bool z_too = !kernel::extra_pad_connected();
        u32 buttons = map_buttons(held, z_too);
        s16 cx = stick_axis(ls.x, 156.0f), cy = stick_axis(ls.y, 156.0f);
        float rx = stick_axis(rs.x, 1000.0f) / 1000.0f, ry = stick_axis(rs.y, 1000.0f) / 1000.0f;

        // the touch screen, where the bottom screen is drawn
        bool touch = false;
        u16 tx = 0, ty = 0;
        const Layout &lay = layouts[layout_index];
        HidTouchScreenState ts{};
        if (hidGetTouchScreenStates(&ts, 1) && ts.count > 0) {
            const int px = (int)ts.touches[0].x, py = (int)ts.touches[0].y;
            if (lay.bottom.contains(px, py)) {
                touch = true;
                tx = (u16)std::clamp((px - lay.bottom.x) * 320 / lay.bottom.w, 0, 319);
                ty = (u16)std::clamp((py - lay.bottom.y) * 240 / lay.bottom.h, 0, 239);
            }
        }
#ifdef __SWITCH2__
        if (R_SUCCEEDED(mouse_rc)) {
            padPointerUpdate(&mouse, &pad);
            if (mouse.engaged && lay.bottom.contains(mouse.x, mouse.y)) {
                const int mx = std::clamp((mouse.x - lay.bottom.x) * 320 / lay.bottom.w, 0, 319);
                const int my = std::clamp((mouse.y - lay.bottom.y) * 240 / lay.bottom.h, 0, 239);
                if (!pointer_on) {  // (the cross shown where it points, for two seconds after it last moved)
                    pointer_x = mx, pointer_y = my, pointer_fx = (float)mx, pointer_fy = (float)my;
                    if (mouse.delta_x || mouse.delta_y || padPointerGetButtons(&mouse)) pointer_until = g_frame + 120;
                }
                if (!touch && (padPointerGetButtons(&mouse) & HidMouseButton_Left)) touch = true, tx = (u16)mx, ty = (u16)my;
            }
        }
#endif
        if (!touch && has_remote && remote.touching) {  // the receiver's touch, in the bottom screen's own pixels
            touch = true;
            tx = (u16)std::min<u32>(remote.tx, 319);
            ty = (u16)std::min<u32>(remote.ty, 239);
        }
        // L3: a pointer on the bottom screen (docked play, or a layout where it's small), as Toronja has it: the left stick moves it (the
        // Circle Pad rests meanwhile), ZR touches where it is. L3 again gives both back to the game.
        if (down & HidNpadButton_StickL) {
            pointer_on = !pointer_on;
            pointer_until = pointer_on ? ~0ull : 0;
            overlay_dirty = true;
            LOG("[switch] pointer %s\n", pointer_on ? "on" : "off");
        }
        const bool pointer_mode = pointer_on && lay.bottom.w;
        if (pointer_mode) {
            // 1.5 bottom screens a second at full tilt (this loop runs 234 times a second), slower near the centre for aiming
            const float lx = stick_axis(ls.x, 1000.0f) / 1000.0f, ly = stick_axis(ls.y, 1000.0f) / 1000.0f;
            const float k = 1.5f / 234.0f * (0.35f + 0.65f * std::max(std::fabs(lx), std::fabs(ly)));
            pointer_fx = std::clamp(pointer_fx + lx * 320.0f * k, 0.0f, 319.0f);
            pointer_fy = std::clamp(pointer_fy - ly * 240.0f * k, 0.0f, 239.0f);
            pointer_x = (int)pointer_fx;
            pointer_y = (int)pointer_fy;
            cx = cy = 0;
            if (z_too) buttons &= ~BTN_R;  // (ZR is the touch now, not R)
            if (!touch && (held & HidNpadButton_ZR)) {
                touch = true;
                tx = (u16)pointer_x.load();
                ty = (u16)pointer_y.load();
            }
        }

        // motion: the 3DS's accelerometer counts about 512 a g, its gyroscope about 14.375 a degree per second
        HidSixAxisSensorState ss{};
        for (auto &h : six)
            if (hidGetSixAxisSensorStates(h, &ss, 1) && (ss.acceleration.x || ss.acceleration.y || ss.acceleration.z)) {
                auto to_s16 = [](float v) { return (s16)std::clamp((int)lroundf(v), -32768, 32767); };
                // The Switch's axes into the 3DS's: one rotation R, the same for both sensors (a = R a', w = R w'), so the gyroscope and the
                // accelerometer's gravity agree (they didn't with pitch alone turned round, and game Z3, which corrects the gyroscope's drift with
                // gravity, pulled the view back to where it started). R = (-x, z, y), a proper rotation, as Toronja (Citra on the Switch,
                // github.com/Olmectron/toronja, src/citra_switch/input.cpp's ToConsoleFrame) has it, where motion works well. The one before,
                // accelerometer (x, -z, -y) and gyroscope (-x, z, y), had gravity the wrong way: left and right turned round (2026-11-22).
                const s16 accel[3] = {to_s16(-ss.acceleration.x * 512), to_s16(ss.acceleration.z * 512), to_s16(ss.acceleration.y * 512)};
                const s16 gyro[3] = {to_s16(-ss.angular_velocity.x * 360 * 14.375f), to_s16(ss.angular_velocity.z * 360 * 14.375f),
                                     to_s16(ss.angular_velocity.y * 360 * 14.375f)};
                kernel::hid_motion(accel, gyro);
                break;
            }

        swkbd::Request kb;
        if (!kb_busy && swkbd::pending(&kb) && kb.serial != kb_serial) {
            kb_serial = kb.serial;
            kb_busy = true;
            std::thread(keyboard_thread, kb).detach();
        }

        kernel::hid_extra_pad(rx, ry, (held & HidNpadButton_ZL) != 0, (held & HidNpadButton_ZR) && !pointer_mode,
                              held & HidNpadButton_R);
        kernel::hid_update(buttons, cx, cy, touch, tx, ty);
        guest_samples++;
        if (!kernel::guest_idle()) guest_busy_samples++;
    }
}

// ---------------------------------------------------------------- audio frames
static void audio_thread() {
    raise_priority();
    const auto period = nanoseconds(1000000000ll * 160 / 32728);
    auto next = steady_clock::now();
    for (;;) {
        next += period;
        std::this_thread::sleep_until(next);
        // a long stall isn't made up for, or this thread takes all the time from the game until it has caught up
        if (steady_clock::now() - next > period * 8) next = steady_clock::now();
        kernel::dsp_tick();
    }
}

// ---------------------------------------------------------------- presenting
// One 3DS screen out of guest memory into RGBA (libnx's RGBA8 order), width x 240. The LCD's framebuffer is stored a column at a time,
// bottom to top.
static void screen_pixels(const kernel::FramebufferInfo &f, int width, u32 *out) {
    const int height = 240;
    const u32 fmt = f.format & 7;
    const int bpp = fmt == 0 ? 4 : fmt == 1 ? 3 : 2;
    const u32 stride = f.stride ? f.stride : 240 * bpp;
    const u8 *base = f.valid && f.addr_left ? gptr(f.addr_left) : nullptr;
    if (!base) {
        std::fill(out, out + width * height, RGBA8_MAXALPHA(0, 0, 0));
        return;
    }
    for (int x = 0; x < width; x++) {
        const u8 *col = base + (size_t)x * stride;
        for (int y = 0; y < height; y++) {
            const u8 *q = col + (size_t)(height - 1 - y) * bpp;
            const u16 v = (u16)(q[0] | (q[1] << 8));
            u32 r, g, b;
            switch (fmt) {
            case 0: r = q[3]; g = q[2]; b = q[1]; break;
            case 1: r = q[2]; g = q[1]; b = q[0]; break;
            case 2: r = ((v >> 11) & 31) * 255 / 31; g = ((v >> 5) & 63) * 255 / 63; b = (v & 31) * 255 / 31; break;
            case 3: r = ((v >> 11) & 31) * 255 / 31; g = ((v >> 6) & 31) * 255 / 31; b = ((v >> 1) & 31) * 255 / 31; break;
            default: r = ((v >> 12) & 15) * 17; g = ((v >> 8) & 15) * 17; b = ((v >> 4) & 15) * 17; break;
            }
            out[y * width + x] = RGBA8_MAXALPHA(r, g, b);
        }
    }
}

// nearest-neighbour scaling of a src_w x 240 picture into r
static void blit(const u32 *src, int src_w, const Rect &r, u32 *fb, u32 fb_stride) {
    if (r.w <= 0) return;
    static std::vector<int> xs;
    xs.resize(r.w);
    for (int i = 0; i < r.w; i++) xs[i] = i * src_w / r.w;
    for (int y = 0; y < r.h; y++) {
        const u32 *row = src + (y * 240 / r.h) * src_w;
        u32 *dst = fb + (size_t)(r.y + y) * fb_stride + r.x;
        for (int x = 0; x < r.w; x++) dst[x] = row[xs[x]];
    }
}

static std::atomic<u64> presented{0};  // frames handed to the screen (the watchdog's count)
static std::mutex present_m;
static std::condition_variable present_cv;
static bool present_due;

static void present_thread() {
    NWindow *win = nwindowGetDefault();
    Framebuffer fb;
    framebufferCreate(&fb, win, 1280, 720, PIXEL_FORMAT_RGBA_8888, 2);
    framebufferMakeLinear(&fb);
    static u32 top[400 * 240], bottom[320 * 240];
    int last_layout = -1, clears = 0;
    u64 last_key = ~0ull;
    for (;;) {
        {
            std::unique_lock<std::mutex> lk(present_m);
            present_cv.wait(lk, [] { return present_due; });
            present_due = false;
        }
        // Only when there's something new: a buffer the game swapped in, a new layout, the pointer. The game draws 15-30 frames a second;
        // converting and scaling both screens at every VBlank took most of a core for nothing. The screen keeps the last frame meanwhile.
        const bool pointer_on = g_frame < pointer_until;
        const u64 key = (u64)(kernel::gsp_swaps(0) & 0xffffff) | (u64)(kernel::gsp_swaps(1) & 0xffffff) << 24 | (u64)layout_index.load() << 48 |
                        (pointer_on ? (u64)(1 + pointer_x * 240 + pointer_y) << 52 : 0);
        // (and at least every 6 VBlanks: a game that draws into the buffer it shows never swaps)
        static u64 last_drawn;
        if (key == last_key && !clears && layout_index == last_layout && g_frame - last_drawn < 6) continue;
        last_key = key;
        last_drawn = g_frame;
        u32 stride = 0;
        u32 *px = (u32 *)framebufferBegin(&fb, &stride);  // waits for a free buffer: VSync
        stride /= 4;
        const int li = layout_index;
        if (li != last_layout) {
            last_layout = li;
            clears = 2;  // both buffers
        }
        if (clears) {
            clears--;
            for (u32 y = 0; y < 720; y++) std::fill(px + y * stride, px + y * stride + 1280, RGBA8_MAXALPHA(0, 0, 0));
        }
        const Layout &lay = layouts[li];
        screen_pixels(kernel::gsp_framebuffer(0), 400, top);
        blit(top, 400, lay.top, px, stride);
        if (lay.bottom.w) {
            screen_pixels(kernel::gsp_framebuffer(1), 320, bottom);
            if (g_frame < pointer_until) {  // a small cross where the pointer is
                const int cx = pointer_x, cy = pointer_y;
                for (int d = -4; d <= 4; d++) {
                    if (cx + d >= 0 && cx + d < 320) bottom[cy * 320 + cx + d] = RGBA8_MAXALPHA(255, 40, 40);
                    if (cy + d >= 0 && cy + d < 240) bottom[(cy + d) * 320 + cx] = RGBA8_MAXALPHA(255, 40, 40);
                }
            }
            blit(bottom, 320, lay.bottom, px, stride);
        }
        overlay_tick();
        if (overlay_visible()) blend_overlay(px, stride);
        framebufferEnd(&fb);
        presented++;
    }
}

// The same with the GPU renderer, on the GPU thread: gl_backend.cpp draws each screen from the GPU's image of it, or converts guest
// memory when the game made the screen itself (screen_pixels)
namespace gpu {
void gl_present(const kernel::FramebufferInfo *fb, const int (*rects)[4], const int *widths, void (*cpu_pixels)(const kernel::FramebufferInfo &, int, u32 *),
                const int *cross, const u32 *overlay, u32 overlay_version);
bool metal_active();
}
static std::atomic<bool> gl_present_due{false};
static void gl_present_if_due() {
    if (!gl_present_due.exchange(false)) return;
    // (the frame rate stayed as the menu last left it: overlay_tick cleared the flag this read, so the new picture was never uploaded)
    static u32 ov_version;
    if (overlay_tick()) ov_version++;
    {
        std::lock_guard<std::mutex> lk(menu_m);
        gpu::gl_menu_open(menu_open);
    }
    const bool pointer_on = g_frame < pointer_until;
    const u64 key = (u64)(kernel::gsp_swaps(0) & 0xffffff) | (u64)(kernel::gsp_swaps(1) & 0xffffff) << 24 | (u64)layout_index.load() << 48 |
                    (pointer_on ? (u64)(1 + pointer_x * 240 + pointer_y) << 52 : 0);
    static u64 last_key = ~0ull, last_drawn;
    static u32 last_ov = ~0u;
    if (key == last_key && ov_version == last_ov && g_frame - last_drawn < 6) return;
    last_key = key;
    last_ov = ov_version;
    last_drawn = g_frame;
    const Layout &lay = layouts[layout_index];
    const kernel::FramebufferInfo fb[2] = {kernel::gsp_framebuffer(0), kernel::gsp_framebuffer(1)};
    const int rects[2][4] = {{lay.top.x, lay.top.y, lay.top.w, lay.top.h}, {lay.bottom.x, lay.bottom.y, lay.bottom.w, lay.bottom.h}};
    const int widths[2] = {400, 320};
    int cross[2];
    if (pointer_on && lay.bottom.w) {
        cross[0] = lay.bottom.x + pointer_x * lay.bottom.w / 320;
        cross[1] = lay.bottom.y + pointer_y * lay.bottom.h / 240;
    }
    gpu::gl_present(fb, rects, widths, screen_pixels, pointer_on && lay.bottom.w ? cross : nullptr, overlay_visible() ? overlay_px : nullptr, ov_version);
    presented++;
}

// ---------------------------------------------------------------- errors
// A fatal error shows the console's own error dialog, with the message and where the log is
static void show_fatal(const char *msg) {
    ErrorApplicationConfig c;
    const std::string full = std::string(msg) + "\nLog: " + kernel::save_root() + "/log.txt";
    if (R_SUCCEEDED(errorApplicationCreate(&c, "The game stopped.", full.c_str()))) errorApplicationShow(&c);
}

// before the game is loaded: the console's text screen, until + is pressed
[[noreturn]] static void early_error(const char *msg) {
    consoleInit(nullptr);
    PadState pad;
    padInitializeAny(&pad);
    printf("\n  3ds-nx\n\n  %s\n\n  Press + to leave.\n", msg);
    while (appletMainLoop()) {
        padUpdate(&pad);
        if (padGetButtonsDown(&pad) & HidNpadButton_Plus) break;
        consoleUpdate(nullptr);
    }
    consoleExit(nullptr);
    exit(1);
}

// ---------------------------------------------------------------- the watchdog: what the game is doing, in the log
// Every 2 s a line of counters; every 10 s, and whenever no frame has been presented for a while, where each guest thread is. A hang shows
// in log.txt without a debugger: the log is flushed line by line, so it survives closing the game from the HOME menu.
extern "C" void switch_reap_threads();  // stubs.cpp: frees detached threads that have ended
u32 switch_audio_underruns();           // audio_switch.cpp: buffers that ran out of sound, since the last call

// Where the watchdog is (watch_stage) and how many rounds it has made (watch_beat), for hang_thread
static std::atomic<int> watch_stage{0};
static std::atomic<u64> watch_beat{0};
static const char *const k_watch_stages[] = {"sleeping", "freeing ended threads", "checking the spare memory", "the counters line",
                                             "the clocks line", "the threads list (takes the kernel lock)"};

// A watchdog that stops is a hang the log can't show (game P game P's log ended mid-game, 2026-11-22: the watchdog's next line never
// came). This thread takes no lock: after 8 s without a round of the watchdog's it writes sdmc:/3ds-nx/hang.txt itself, with where the
// watchdog stopped, who holds the kernel's and the log's locks, and each guest thread's state; once a hang, again if another comes.
static void hang_thread() {
    u64 last = 0, same = 0;
    bool reported = false;
    for (;;) {
        std::this_thread::sleep_for(seconds(1));
        const u64 b = watch_beat.load();
        if (b != last) {
            last = b, same = 0, reported = false;
            continue;
        }
        if (++same < 8 || reported) continue;
        reported = true;
        static char text[16384];
        const int st = watch_stage.load();
        int at = snprintf(text, sizeof text, "3ds-nx hang report: the watchdog has made no round for %llu s, stopped at: %s\n"
                          "game VBlanks %llu, frames presented %llu; the log's lock: %s\n", (unsigned long long)same,
                          st >= 0 && st < 6 ? k_watch_stages[st] : "?", (unsigned long long)g_frame,
                          (unsigned long long)presented.load(), rt_log_busy() ? "held" : "free");
        if (at > 0 && at < (int)sizeof text) kernel::describe_hang(text + at, sizeof text - at);
        if (FILE *f = fopen("sdmc:/3ds-nx/hang.txt", "w")) {
            fputs(text, f);
            fflush(f);
            fsync(fileno(f));
            fclose(f);
        }
    }
}

static void watchdog_thread() {
    u64 last_frame = 0, last_lists = 0, last_presented = 0;
    u32 last_swaps = 0;
    for (u32 tick = 1;; tick++) {
        watch_stage = 0;
        watch_beat++;
        std::this_thread::sleep_for(seconds(2));
        watch_stage = 1;
        switch_reap_threads();
        watch_stage = 2;
        {  // the game's accesses above its 512 MB (cpu.h's GADDR) land in g_mem's spare 32 KB: reported, then cleared
            static int reported;
            u64 *spare = (u64 *)(g_mem + 0x20000000u);
            for (u32 i = 0; i < 0x8010 / 8; i++)
                if (spare[i]) {
                    if (reported++ < 8)
                        LOG("[watch] the game wrote above its memory (0x20000000 or more): at spare +%x, %016llx\n", i * 8,
                            (unsigned long long)spare[i]);
                    memset(spare, 0, 0x8010);
                    break;
                }
        }
        watch_stage = 3;
        const u64 f = g_frame, l = kernel::gx_stats.cmdlists, p = presented;
        const u64 busy = gpu_busy_ns.exchange(0);
        const u32 gs = guest_samples.exchange(0), gb = guest_busy_samples.exchange(0);
        LOG("[watch] %us: game frames %.1f/s, GPU thread busy %u%%, guest threads busy %u%%, audio underruns %u\n", tick * 2,
            (kernel::gsp_swaps(0) - last_swaps) / 2.0, (u32)(busy / 20000000), gs ? gb * 100 / gs : 0, switch_audio_underruns());
        last_swaps = kernel::gsp_swaps(0);
        LOG("[watch] %us: VBlanks %llu (+%llu), GPU lists %llu (+%llu), transfers %llu, presented %llu (+%llu), swaps %u/%u\n", tick * 2,
            (unsigned long long)f, (unsigned long long)(f - last_frame), (unsigned long long)l, (unsigned long long)(l - last_lists),
            (unsigned long long)kernel::gx_stats.transfers, (unsigned long long)p, (unsigned long long)(p - last_presented), kernel::gsp_swaps(0),
            kernel::gsp_swaps(1));
        watch_stage = 4;
        if (tick % 5 == 0) {  // the console's clocks, heat and charge, every 10 s: game Z3 drawing twice as slowly after 13 minutes (2026-11-22)
            static bool opened;
            static ClkrstSession ck[3];
            static bool ck_ok[3], ts_ok, psm_ok;
            if (!opened) {
                opened = true;
                static const PcvModuleId mods[3] = {PcvModuleId_CpuBus, PcvModuleId_GPU, PcvModuleId_EMC};
                if (R_SUCCEEDED(clkrstInitialize()))
                    for (int i = 0; i < 3; i++) ck_ok[i] = R_SUCCEEDED(clkrstOpenSession(&ck[i], mods[i], 3));
                ts_ok = R_SUCCEEDED(tsInitialize());
                psm_ok = R_SUCCEEDED(psmInitialize());
            }
            u32 hz[3] = {};
            for (int i = 0; i < 3; i++)
                if (ck_ok[i]) clkrstGetClockRate(&ck[i], &hz[i]);
            s32 soc = 0, pcb = 0;
            if (ts_ok) tsGetTemperature(TsLocation_External, &soc), tsGetTemperature(TsLocation_Internal, &pcb);
            u32 charge = 0;
            if (psm_ok) psmGetBatteryChargePercentage(&charge);
            LOG("[watch] %us: CPU %u MHz, GPU %u MHz, memory %u MHz; SoC %d C, board %d C; battery %u%%\n", tick * 2, hz[0] / 1000000,
                hz[1] / 1000000, hz[2] / 1000000, soc, pcb, charge);
        }
        watch_stage = 5;
        if (tick % 150 == 0 || l == last_lists) {  // (every 5 minutes, and whenever the game has made no list: only the threads that haven't ended)
            LOG("[watch] threads:\n");
            kernel::dump_threads();  // (takes the kernel lock: if this is the last line, a thread holds it)
        }
        last_frame = f;
        last_lists = l;
        last_presented = p;
    }
}

// ---------------------------------------------------------------- the main loop: VBlank at the 3DS's 59.83 Hz
void frontend_run() {
    spawn(watchdog_thread, 256 << 10, 0);
    spawn(hang_thread, 64 << 10, 0);
    spawn(gpu_thread, 4 << 20, 2);
    spawn(hid_thread, 256 << 10, 0);
    spawn(audio_thread, 256 << 10, 0);
    // the GPU renderer owns the window and draws the screens on the GPU thread; the software one leaves it to present_thread
    gl_presents = gpu::metal_active();
    if (!gl_presents) spawn(present_thread, 256 << 10, 0);
    appletSetMediaPlaybackState(true);  // no screen dimming while playing
    const auto frame = nanoseconds(16715000ll);
    auto next_vblank = steady_clock::now() + frame;
    auto next_time = steady_clock::now();
    u64 frames = 0;
    while (appletMainLoop() && !quit_requested) {
        std::this_thread::sleep_until(next_vblank);
        if (steady_clock::now() - next_vblank > frame * 8) next_vblank = steady_clock::now();
        kernel::gsp_vblank();
        g_frame = ++frames;
        if (steady_clock::now() >= next_time) {
            update_shared_page_time();
            next_time = steady_clock::now() + seconds(1);
        }
        {
            std::lock_guard<std::mutex> lk(present_m);
            present_due = true;
        }
        present_cv.notify_one();
        if (gl_presents) {
            gl_present_due = true;
            kernel::frontend_wake();  // the GPU thread presents between command lists
        }
        next_vblank += frame;
    }
    // Closing: the HOME menu's "close", or + and - held (quit_requested). What the game wrote is on the card already (fs.cpp writes
    // through), and so is every log line (core.cpp syncs each); the threads' places go in the log last, for the next look at it.
    LOG("[switch] closing (%s) at VBlank %llu\n", quit_requested ? "+ and - held" : "from the HOME menu", (unsigned long long)g_frame);
    if (quit_requested) kernel::dump_threads();
    audoutStopAudioOut();
    appletSetMediaPlaybackState(false);
    appletSetCpuBoostMode(ApmCpuBoostMode_Normal);  // (the loading bar's, if the game closed during it)
    hid_stop = true;  // (before _exit closes hid: see hid_stop)
    gpu_park = true;  // (and vi and nvservices: see gpu_park)
    kernel::frontend_wake();
    for (int i = 0; i < 400 && !(hid_stopped && (gpu_parked || !gl_presents)); i++) svcSleepThread(5000000ull);
    if (gl_presents && !gpu_parked) LOG("[switch] the GPU thread didn't stop in 2 s: closing anyway\n");
    if (!kernel::stop_for_exit(1000)) LOG("[switch] a thread of the game was still in a host call after 1 s: closing anyway\n");
    LOG("[switch] closed\n");
    fflush(nullptr);
    // The whole process, not just this program: the Homebrew loader would take back a process where the game's threads still run. With
    // __nx_applet_exit_mode 1 (below) libnx ends it through the applet manager's own exit, as a game does: svcExitProcess alone left the
    // console reporting an error (2026-11-21). _exit, not exit: no static destructors while the game's threads still use them.
    _exit(0);
}

// sdmc:/3ds-nx/boot.txt: how far start-up got, opened and closed at each step so it reaches the card whatever happens next (it is there
// before log.txt is, and names the build, so it also shows which NRO ran)
static void boot_stage(const char *what, bool first = false) {
    mkdir("sdmc:/3ds-nx", 0777);
    if (FILE *f = fopen("sdmc:/3ds-nx/boot.txt", first ? "w" : "a")) {
        fprintf(f, "%s\n", what);
        fclose(f);
    }
}

static bool is_dir(const std::string &p) {
    struct stat st;
    return stat(p.c_str(), &st) == 0 && S_ISDIR(st.st_mode);
}

int main(int argc, char **argv) {
    g_argv = argv;
    boot_stage("3ds-nx " RECOMP_GAME_NAME ", built " __DATE__ " " __TIME__, true);
    // any of eight controllers (padInitializeAny reads them all as one): with one player only, a second controller beside the
    // console's own Joy-Con is put aside by the system, its HOME too
    padConfigureInput(8, HidNpadStyleSet_NpadStandard);
    // The 512 MB of guest memory and the game's threads need an application's memory: the album applet has about 440 MB
    const AppletType at = appletGetAppletType();
    boot_stage(("applet type " + std::to_string((int)at)).c_str());
    if (at != AppletType_Application && at != AppletType_SystemApplication)
        early_error("This needs the console's full memory. Start it from a game's icon\n  while holding R (title takeover), not from the album.");

    std::string dir = "sdmc:/3ds-nx/games/" RECOMP_GAME_NAME;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        if (a == "-v") g_verbose = 1;
        else if (a == "-vv") g_verbose = 2;
        else if (a == "--launched") continue;  // (launch_switch.cpp: the other renderer's screen chose this one)
        else dir = a;
    }
    if (!is_dir(dir)) early_error(("The game's files aren't on the SD card. Put them in\n  " + dir + "\n  (exheader.bin, code.bin, romfs.bin, exefs/).").c_str());

    // The rasterizer's worker pool: one worker beside the GPU thread (gpu.cpp counts the GPU thread as the first of GPU_THREADS)
    read_config();
    // The game's own render settings (tools/switch/build_switch.py copies games/<game>/render.txt there): "precise_position = 0" turns
    // off "precise" on vertex positions (dk_vertex_text.h's dk_precise), for a game whose far-plane clear it clips away. The in-game
    // menu's Advanced can choose otherwise (its "Exact vertex depth", kept per game, from the next start).
    int precise_position = 1;  // 0 off, 1 on, 2 exact another way (dk_vertex_text.h's dk_precise)
    bool precise_from_screen = false;
    if (FILE *f = fopen((dir + "/render.txt").c_str(), "r")) {
        char line[128];
        int v;
        while (fgets(line, sizeof line, f))
            if (sscanf(line, " precise_position = %d", &v) == 1) precise_position = v < 0 ? 0 : v > 2 ? 1 : v;
        fclose(f);
    }
    {  // the screen before the game: settings, and which renderer's NRO starts it (launch_switch.cpp)
        launch::Options o = launch::defaults();  // (switch.txt's, for what the game's own file doesn't have yet)
        o.res_handheld = cfg.res_handheld, o.res_docked = cfg.res_docked, o.layout = cfg.layout, o.show_fps = cfg.show_fps, o.soft = !cfg.gl;
        o.precise = precise_position, o.gpu_effects = cfg.gpu_effects, o.gpu_vs = cfg.gpu_vs, o.shader_bar = cfg.shader_bar;
        const launch::Result r = launch::run(RECOMP_GAME_NAME, o, argc, argv);
        boot_stage(r == launch::Result::Start ? "launch screen: start" : r == launch::Result::Leave ? "launch screen: the other renderer" : "launch screen: left");
        if (r == launch::Result::Quit) {
            __nx_applet_exit_mode = 0;  // (back to the Homebrew menu)
            exit(0);
        }
        cfg.res_handheld = o.res_handheld, cfg.res_docked = o.res_docked, cfg.layout = o.layout, cfg.show_fps = o.show_fps, cfg.gl = !o.soft;
        cfg.gpu_effects = o.gpu_effects, cfg.shader_bar = o.shader_bar;
        if (o.gpu_vs != (cfg.gpu_vs != 0)) cfg.gpu_vs = o.gpu_vs;  // (switch.txt's 2, checked once, stays while the game says GPU)
        r3_layouts = o.r3_layouts;  // (the layout it starts in may be one R3 skips: R3 then goes to the next it has)
        precise_choice = o.precise_choice, precise_game = precise_position;
        precise_from_screen = o.precise != precise_position;
        precise_position = precise_now = o.precise;
        if (r == launch::Result::Leave) exit(0);
    }
    setenv("GPU_THREADS", std::to_string(cfg.gpu_threads).c_str(), 0);
    // texture packs (Citra/Azahar/Toronja layout, also under load/) and RomFS mods: the runtime looks for the game's folder once
    if (cfg.textures && cfg.gl) {
        setenv("RECOMP_TEXTURE_DIRS", "sdmc:/3ds-nx/textures;sdmc:/3ds-nx/load/textures", 0);
        setenv("RECOMP_TEXTURE_MB", std::to_string(cfg.texture_mb).c_str(), 0);
    }
    if (cfg.mods) setenv("RECOMP_MODS_DIR", "sdmc:/3ds-nx/mods", 0);
    // vertex programs on the CPU: vertex.cpp would try Metal's compute kernels (metal_vs_kernel) with a GPU backend active
    setenv("GPU_CPU_VS", "1", 0);
    pin_to(0);
    boot_stage("guest memory");
    mem::init();
    boot_stage("loading the game");
    load_game(dir);
    boot_stage(("save folder " + kernel::save_root()).c_str());
    std::filesystem::create_directories(kernel::save_root());
    rt_log_open(kernel::save_root() + "/log.txt");
    boot_stage("log open: the rest is in log.txt");
    if (cfg.transfer) xfer::start();
    if (cfg.profile) profiling = true, prof::start();
    g_fatal_hook = show_fatal;
    gpu::gl_set_scale(cfg.res_handheld, cfg.res_docked);
    gpu::gl_set_effects(cfg.gpu_effects);
    layout_index = cfg.layout;
    // the console's language, for a game that has it (services/cfg.cpp: the game's settings.ini, set from the menu, comes first)
    if (R_SUCCEEDED(setInitialize())) {
        u64 code = 0;
        SetLanguage lang;
        if (R_SUCCEEDED(setGetSystemLanguage(&code)) && R_SUCCEEDED(setMakeLanguage(code, &lang))) {
            static const s8 k_3ds[SetLanguage_Total] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 1, 2, 5, 6, 11, 9};
            kernel::g_system_language = lang < SetLanguage_Total ? k_3ds[lang] : -1;
        }
        setExit();
    }
    std::set_terminate(on_terminate);
    atexit(on_exit);
    LOG("[switch] 3ds-nx: %s, from %s, applet type %d\n", g_game.name.c_str(), dir.c_str(), (int)at);
    {
        std::string cores;
        for (int c : cfg.worker_cores) cores += (cores.empty() ? "" : ",") + std::to_string(c);
        LOG("[switch] config: renderer %s, gpu_vs %d, gpu_threads %d, worker_cores %s (sdmc:/3ds-nx/switch.txt)\n", cfg.gl ? "gl" : "soft",
            cfg.gpu_vs, cfg.gpu_threads, cores.c_str());
    }
    gpu::gl_precise_position(precise_position);
    LOG("[switch] shader bar: %s; R3 layouts %x\n", cfg.shader_bar ? "on" : "off", r3_layouts);
    LOG("[switch] exact vertex depth (precise position): %s, %s\n", precise_position == 2 ? "on, another way" : precise_position ? "on" : "off",
        precise_from_screen ? "chosen in the menu (Advanced)" : "the game's own (render.txt)");
    LOG("[switch] start: settings\n");
    settings_load();
    LOG("[switch] start: services\n");
    kernel::init_services();
    LOG("[switch] start: GPU and audio\n");
    try {
        frontend_init();
    } catch (const std::exception &x) {
        LOG("[switch] frontend_init threw %s: %s\n", typeid(x).name(), x.what());
        throw;
    }
    LOG("[switch] start: the game's first thread at %08x, stack %x, priority %d\n", g_game.text_addr, g_game.stack_size, g_game.priority);
    kernel::BootInfo bi{g_game.text_addr, g_game.stack_size, g_game.priority, g_game.program_id};
    kernel::start(bi);
    LOG("[switch] start: VBlank loop\n");
    frontend_run();
    return 0;
}
