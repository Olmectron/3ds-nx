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
#include <dirent.h>
#include <malloc.h>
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
#include "clocks_switch.h"
#include "frontend.h"
#include "gpu_iface.h"
#include "kernel.h"
#include "launch_switch.h"
#include "layouts_switch.h"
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
    int auto_res = 0;    // auto_res = 0|1|2: the resolution a step down where the GPU can't keep the game's pace: never, handheld, docked too
    // Nothing here changes the console's clocks (the user, 2026-12-09: left to the tools that exist, sys-clk and the like; the menu had
    // an overclocking view for a day). They are read: for the menu's recommendation and for show_stats.
    bool show_res = false;    // Advanced > Show resolution: what the game is drawn at, under the frame rate
    bool show_stats = false;  // Advanced > Show clocks and load: the CPU, GPU and memory clocks and how busy each is
    int log_level = LOG_NORMAL;  // the log (rt.h): the game's own option, Advanced > Log
    bool one_eye = true;  // Advanced > One eye: the top screen's second pass left undrawn (gsp.cpp)
    int start_view = 0;   // Advanced > Start screen: 0 the game's 3D banner, 1 its icon (launch_switch.cpp)
    bool new_3ds = false;  // Advanced > New 3DS: the game is told the console is one (its C-stick and ZL/ZR); from the next start
    int local_play = 1;  // Advanced > Local play: 0 off, 1 local wireless, 2 same network (localplay_switch.cpp); from the next start
    // shader_wait = 0-4: what a draw does while its shader is made (gl_backend.cpp's gl_set_shader_wait, 2026-12-08). 0: as before
    // (uber and async_shaders decide); the rest make it on a background thread, the draw meanwhile 1: left out, 2: with the uber
    // shader or left out, 3: with the uber or a similar state's shader, 4: waited for shader_wait_ms a frame (1-100), then as 3.
    // The menu's Advanced has it too ("Shader compile"), for the session.
    int shader_wait = 0, shader_wait_ms = 4;
    // peek = a,b,...: guest words (hex addresses, up to 8) read at every VBlank, a line in the log each time one changes (500 lines at
    // most): for finding what a game or a mod keeps in memory, as the PC build's RECOMP_PEEK
    std::vector<u32> peek;
} cfg;
static int shader_wait_file;  // switch.txt's shader_wait: what "Restore default options" goes back to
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
        else if (k == "layout") cfg.layout = std::clamp(atoi(val), 0, layouts::MAX_LAYOUTS - 1);  // (held to the game's count at start)
        else if (k == "textures") cfg.textures = atoi(val) != 0;
        else if (k == "texture_mb") cfg.texture_mb = std::clamp(atoi(val), 32, 2048);
        else if (k == "mods") cfg.mods = atoi(val) != 0;
        else if (k == "shader_bar") cfg.shader_bar = atoi(val) != 0;
        else if (k == "auto_res") cfg.auto_res = std::clamp(atoi(val), 0, 2);
        else if (k == "shader_wait") cfg.shader_wait = shader_wait_file = std::clamp(atoi(val), 0, 4);
        else if (k == "shader_wait_ms") cfg.shader_wait_ms = std::clamp(atoi(val), 1, 100);
        else if (k == "peek") {
            for (char *p = strtok(val, ", "); p && cfg.peek.size() < 8; p = strtok(nullptr, ", ")) cfg.peek.push_back((u32)strtoul(p, nullptr, 16));
        } else if (k == "worker_cores") {
            cfg.worker_cores.clear();
            for (char *p = strtok(val, ", "); p; p = strtok(nullptr, ", ")) cfg.worker_cores.push_back(std::clamp(atoi(p), 0, 2));
        }
    }
    fclose(f);
}
namespace gpu {
void gl_set_scale(u32 handheld, u32 docked);  // gl_backend.cpp
void gl_set_auto_res(int mode);               // gl_backend.cpp: switch.txt's auto_res
bool gl_gpu_limited(u32 *pct, u32 *per100);   // gl_backend.cpp: the GPU is what holds the game under its pace now (measured)
int gl_cpu_limited(u32 *busy, u32 *per100);   // gl_backend.cpp: 1 the game's own code is, 2 our GPU thread is (measured), 0 neither
void gl_menu_open(bool open);                 // gl_backend.cpp: shaders waiting are made while it's open
void gl_set_effects(bool on);                 // gl_backend.cpp: frame copies into textures on the GPU, or through memory
void gl_set_shader_wait(int method, int ms);  // gl_backend.cpp: what a draw does while its shader is made (shader_wait)
void gl_log_frame();                          // gl_backend.cpp: the next frame's draws into the log
void gl_precise_position(int how);             // gl_backend.cpp: "precise" on vertex programs' positions (the game's render.txt)
void gl_reset_caches();                       // gl_backend.cpp: textures, samplers, tables and shaders made again
void gl_runtime_shaders(u32 *waiting, u32 *made);  // gl_backend.cpp: shaders made during the game: waiting, made so far
void gl_depth_clamp(bool on);                 // gl_backend.cpp: depth past the near and far planes clamped, not clipped (the menu's)
void gl_compare_vertex(bool on);              // gl_backend.cpp: each vertex program's GPU result beside the CPU's, in the log
int gl_test_mode();  // gl_backend.cpp: the test it is running, -1 none
void gl_preload_progress(u32 *done, u32 *total);  // gl_backend.cpp: the last sessions' shaders made so far, of how many
}

// The clocks really running, as the watchdog's clocks line reads them (CPU, GPU, memory, in Hz; 0 for one that can't be read)
static void console_clocks(u32 hz[3]) { clocks::read(hz); }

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

// measured for the watchdog: time the GPU thread spends on the game's command lists, and how often a guest thread wants the CPU.
// Running totals since 2026-12-08: the watchdog and switch_busy_window each take the difference since their own last reading.
static std::atomic<u64> gpu_busy_ns{0};
static std::atomic<u32> guest_samples{0}, guest_busy_samples{0};

// The same two measures for gl_backend.cpp's windows (auto_scale_step, on the GPU thread: the CPU's verdict there): since the last
// call, the GPU thread's time in command lists as % of the time passed, and the % of the hid thread's samples (234 a second) at
// which a guest thread had the CPU. A window with under half a second of samples says 0 for the guest: too few to judge by.
void switch_busy_window(u32 *render_pct, u32 *guest_pct) {
    static u64 t_last, busy_last;
    static u32 s_last, b_last;
    const u64 now = armTicksToNs(armGetSystemTick()), busy = gpu_busy_ns.load();
    const u32 s = guest_samples.load(), b = guest_busy_samples.load();
    const u64 wall = now - t_last;
    const u32 ds = s - s_last;
    *render_pct = t_last && wall ? (u32)((busy - busy_last) * 100 / wall) : 0;
    *guest_pct = ds >= 117 ? std::min<u32>((b - b_last) * 100 / ds, 100) : 0;
    t_last = now, busy_last = busy, s_last = s, b_last = b;
}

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
    clocks::release();
    rt_log_crash("std::terminate");  // (crashes only: the lines kept in memory; and every level: to the card now)
    _exit(3);
}
static void on_exit() {
    LOG("[switch] exit() was called\n");
    clocks::release();
    rt_log_sync();
}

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
// layouts_switch.h: the five every game has, then the game's own (its layouts.txt, made in the PC tool)
using layouts::Layout;
using layouts::Rect;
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

static const char *k_language_names[] = {"Japanese", "English", "French", "German", "Italian", "Spanish", "Chinese (simplified)",
                                         "Korean", "Dutch", "Portuguese", "Russian", "Chinese (traditional)"};
// The menu has three views: the main one, the layouts R3 goes through, and Advanced (options only for a game that misbehaves with the
// defaults). Every option is the game's own (launch_switch.cpp keeps them in sdmc:/3ds-nx/launch/<game>.txt).
enum MenuItem {
    M_RES_HANDHELD, M_RES_DOCKED, M_LAYOUT, M_R3_LAYOUTS, M_FPS, M_SHADER_BAR, M_LANGUAGE, M_SHARE, M_ADVANCED, M_RESTORE, M_CLOSE_GAME,
    M_BACK,
    M_EFFECTS, M_VSHADERS, M_PRECISE, M_LOGFRAME, M_SHADER_WAIT,
    M_LOG_LEVEL,  // the log: normal, detailed, crashes only (rt.h's rt_log_set_level)
    M_SHOW_RES, M_SHOW_STATS,  // readings under the frame rate while the game plays: the resolution; the clocks and their load
    M_LOCAL_PLAY,  // the 3DS's local wireless play: off, the console's local wireless, consoles on the same network (next start)
    M_ONE_EYE,  // a game that draws the top screen for each eye draws it once
    M_START_VIEW,  // what the screen before the game shows: the 3D banner, or the icon
    M_NEW_3DS,  // the game is told it runs on a New 3DS (next start)
    M_UP,  // back to the main view
    M_COUNT
};
constexpr int M_R3_BASE = 1000;  // M_R3_BASE + n: layout n, in or out of R3's turn (as many rows as the game has layouts)
enum MenuView { V_MAIN, V_LAYOUTS, V_ADVANCED };
static std::vector<int> k_view_items[] = {
    {M_RES_HANDHELD, M_RES_DOCKED, M_LAYOUT, M_R3_LAYOUTS, M_FPS, M_SHADER_BAR, M_LANGUAGE, M_SHARE, M_ADVANCED, M_RESTORE, M_CLOSE_GAME,
     M_BACK},
    {M_UP},  // (menu_layout_rows: a row a layout, once the game's own are read)
    {M_EFFECTS, M_VSHADERS, M_PRECISE, M_SHADER_WAIT, M_SHOW_RES, M_SHOW_STATS, M_LOG_LEVEL, M_LOGFRAME, M_LOCAL_PLAY, M_ONE_EYE, M_START_VIEW, M_NEW_3DS, M_UP},
};
// the row an item is on in a view (the row a view goes back to)
static int view_row(int view, int item) {
    const std::vector<int> &v = k_view_items[view];
    return (int)(std::find(v.begin(), v.end(), item) - v.begin()) % (int)v.size();
}
static int main_row(int item) { return view_row(V_MAIN, item); }
static void menu_layout_rows() {
    std::vector<int> &v = k_view_items[V_LAYOUTS];
    v.clear();
    for (int i = 0; i < layouts::count(); i++) v.push_back(M_R3_BASE + i);
    v.push_back(M_UP);
}
// what a view says above its rows
static const std::vector<const char *> k_view_note[] = {
    {},
    {"R3 switches the screen layout among the ones", "turned on here (this game's own choice)."},
    {"Advanced: only for a game that doesn't look or", "run right with the defaults (one not tested yet).",
     "Change one at a time; Restore default options", "in the main view undoes them all."},
};
static int menu_view;     // MenuView
static int share_mode;    // share::OFF, NETWORK or WIRELESS (the menu's; off at every start)
static bool new_3ds_started;  // what the game was told at its start (the menu's choice is the next start's)
static int local_play_started = 1;  // the local play the game started with (the menu's choice is the next start's)
namespace localplay { void set_mode(int mode); }  // localplay_switch.cpp
static bool frame_asked;  // Advanced's "Log one frame": asked for, until the menu closes
static bool restore_asked, restored;  // "Restore default options": A pressed once (A again restores); restored since the menu opened
static unsigned r3_layouts = 15;      // the layouts R3 goes through, a bit each (the game's own)
static int precise_choice = -1;       // exact vertex depth: -1 the game's own choice, 0 off, 1 on (from the next start)
static int precise_game = 1, precise_now = 1;  // the game's own choice (its render.txt), and the one this session runs with
static std::atomic<int> quit_left{0};  // + and - held: seconds left before the game closes (0: not shown)

// ---------------------------------------------------------------- the recommended clocks
// The clocks recommended for this game (the user, 2026-12-08: the recommended ones said, per game; 2026-12-09: said in a line at the
// top while the menu is open, for the player to set with a clock tool, as nothing here sets one). From what was
// measured while it played, in this session and the ones before (gl_backend.cpp's 3 s windows, kept in
// sdmc:/3ds-nx/launch/<game>.measured.txt): a CPU at 1785 MHz where the game's own code or our GPU thread held it under its pace, a GPU
// at 460 MHz and memory at 1600 handheld where the GPU did, in 1% of the windows or more and 3 at least; the system's otherwise. Never
// past the official maximums: those are the player's to choose. A game's render.txt can say its own (clock_cpu = 1785, ...; 0 the
// system's), which come first. Docked, the GPU's official maximum is the system's own clock (768 MHz), so nothing past it is said.
namespace gpu { void gl_limit_windows(u32 out[6]); }
static u32 measured_base[6];          // the sessions before this one: windows handheld, docked; GPU slow handheld, docked; game code, GPU thread
static int rec_game[clocks::COUNT] = {-1, -1, -1, -1};  // render.txt's, -1 none
static std::string measured_path() { return std::string("sdmc:/3ds-nx/launch/") + RECOMP_GAME_NAME + ".measured.txt"; }
static void measured_load() {
    if (FILE *f = fopen(measured_path().c_str(), "r")) {
        unsigned v[6];
        char line[160];
        while (fgets(line, sizeof line, f))
            if (sscanf(line, " windows = %u %u %u %u %u %u", &v[0], &v[1], &v[2], &v[3], &v[4], &v[5]) == 6)
                for (int i = 0; i < 6; i++) measured_base[i] = v[i];
        fclose(f);
    }
}
static void measured_all(u32 out[6]) {
    u32 now[6];
    gpu::gl_limit_windows(now);
    for (int i = 0; i < 6; i++) out[i] = measured_base[i] + now[i];
}
static void measured_save() {
    u32 v[6];
    measured_all(v);
    if (!v[0] && !v[1]) return;
    if (FILE *f = fopen(measured_path().c_str(), "w")) {
        fprintf(f, "# 3 s windows this game played (the in-game menu's recommended clocks): handheld, docked; the GPU the limit handheld,\n"
                   "# docked; the game's own code the limit; our GPU thread the limit\nwindows = %u %u %u %u %u %u\n",
                v[0], v[1], v[2], v[3], v[4], v[5]);
        fclose(f);
    }
}
// the recommended MHz per domain (0: the system's); *minutes: how long was measured
static void recommended(int rec[clocks::COUNT], u32 *minutes) {
    u32 w[6];
    measured_all(w);
    *minutes = (w[0] + w[1]) * 3 / 60;
    auto often = [](u32 n, u32 of) { return n >= 3 && n * 100 >= of; };
    const bool cpu = often(w[4] + w[5], w[0] + w[1]), gpu_hh = often(w[2], w[0]);
    rec[clocks::CPU] = cpu ? 1785 : 0;
    rec[clocks::GPU_HANDHELD] = gpu_hh ? 460 : 0;
    rec[clocks::GPU_DOCKED] = 0;
    rec[clocks::MEM] = gpu_hh ? 1600 : 0;
    for (int d = 0; d < clocks::COUNT; d++)
        if (rec_game[d] >= 0) rec[d] = rec_game[d];
}

static int precise_wanted() { return precise_choice < 0 ? precise_game : precise_choice; }
static std::string menu_value(int item) {
    if (item >= M_R3_BASE) return r3_layouts >> (item - M_R3_BASE) & 1 ? "On" : "Off";
    char b[64];
    switch (item) {
    case M_RES_HANDHELD:
    case M_RES_DOCKED: {  // (what holds the game under its pace, and what to do about it, is above the rows: menu_advice)
        const int s = item == M_RES_HANDHELD ? cfg.res_handheld : cfg.res_docked;
        snprintf(b, sizeof b, "%dx (%dx%d)", s, 400 * s, 240 * s);
        return b;
    }
    case M_LOG_LEVEL: {
        static const char *const k[] = {"Crashes only", "Normal", "Detailed (bug report)"};
        return k[std::clamp(cfg.log_level, 0, 2)];
    }
    case M_SHOW_RES: return cfg.show_res ? "On" : "Off";
    case M_LOCAL_PLAY: {
        static const char *const k[] = {"Off (next start)", "Local wireless (next start)", "Same network (next start)"};
        static const char *const now[] = {"Off", "Local wireless", "Same network"};
        return cfg.local_play == local_play_started ? now[std::clamp(cfg.local_play, 0, 2)] : k[std::clamp(cfg.local_play, 0, 2)];
    }
    case M_SHOW_STATS: return cfg.show_stats ? "On" : "Off";
    case M_ONE_EYE: return cfg.one_eye ? "On" : "Off";
    case M_START_VIEW: return cfg.start_view ? "Game icon" : "3D banner";
    case M_NEW_3DS: return cfg.new_3ds == new_3ds_started ? (cfg.new_3ds ? "On" : "Off") : (cfg.new_3ds ? "On (next start)" : "Off (next start)");
    case M_FPS: return cfg.show_fps ? "On" : "Off";
    case M_LAYOUT: return layouts::at(layout_index).name.c_str();
    case M_R3_LAYOUTS: {
        const int n = __builtin_popcount(r3_layouts & layouts::all_bits()), all = layouts::count();
        if (n == all) snprintf(b, sizeof b, "All %d  >", all);
        else snprintf(b, sizeof b, "%d of %d  >", n, all);
        return b;
    }
    case M_EFFECTS: return cfg.gpu_effects ? "On" : "Off (slower, exact)";
    case M_VSHADERS: return cfg.gpu_vs ? "GPU" : "CPU (slower)";
    case M_PRECISE: {
        std::string s = precise_choice < 0 ? std::string("Game's choice (") + (precise_game ? "On" : "Off") + ")"
                                           : precise_choice ? "On" : "Off";
        if ((precise_wanted() != 0) != (precise_now != 0)) s += ", at next start";
        return s;
    }
    case M_SHADER_BAR: return cfg.shader_bar ? "On" : "Off";
    case M_SHADER_WAIT: {  // (shader_wait: holds from the next draw; a test, with glitches while shaders are made)
        static const char *k[] = {"Default", "1: skip the draw", "2: general shader or skip", "3: general or similar shader", "4: wait %d ms, then 3"};
        snprintf(b, sizeof b, k[cfg.shader_wait], cfg.shader_wait_ms);
        return b;
    }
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
                                     "GPU effects", "Vertex shaders", "Exact vertex depth", "Log one frame (bug report)",
                                     "Shader compile", "Log", "Show resolution", "Show clocks and load", "Local play", "One eye (3D games)", "Start screen shows", "New 3DS (C-stick)", "Back"};
    if (item >= M_R3_BASE) return layouts::at(item - M_R3_BASE).name.c_str();
    return k[item];
}

// What holds the game under its pace, and what to do about it: lines above the main view's rows, only while a verdict of
// gl_backend.cpp's stands (gl_gpu_limited, gl_cpu_limited: measured over the 6 s before the menu was opened, kept while it is open).
// The user asked for a warning with the real options and one recommended, not a change behind their back (2026-12-08). The first
// line says what is the limit and the frame rate measured (frames per 100 VBlanks, as frames a second), the second the clocks really
// running (console_clocks, the watchdog's clocks line), then the options, the recommended one first, chosen by rule:
// - The GPU. Handheld, under 460 MHz: the GPU at 460 with a clock tool first, as it costs no picture (measured: one game at 3x,
//   65% of the time waiting in the swap at 307 MHz); then the resolution a step down. In every other case the resolution a step
//   down first, then a clock tool past the maximum. 460.8 MHz handheld and 768 MHz docked are the console's own
//   maximums (its performance configurations); nothing changes a clock unless the player chooses it there, and
//   anything past those is said to be at their own risk, with no value named: none was measured here.
// - The game's own code. The resolution does not help and no row of the menu takes work off the game's core (vertex programs on
//   the CPU, frame copies through memory and shader compiles are all the GPU thread's): a CPU overclock, up to 1785 MHz, the
//   console's own maximum (what its loading mode runs at), is the one option.
// - Our GPU thread. The rows that really load it, when they are off their defaults: Advanced's vertex shaders on the CPU and GPU
//   effects off (both run on that thread); then the CPU overclock. Design choice, not yet measured on the console: how much each gives.
// On the Switch 2 the clocks and sysmodules above don't apply: the resolution and the menu's own rows only.
// The lines fit the panel: 52 characters.
static std::vector<std::string> menu_advice() {
    std::vector<std::string> a;
    u32 pct = 0, per100 = 0, busy = 0;
    const bool gpu_lim = gpu::gl_gpu_limited(&pct, &per100);
    const int cpu_lim = gpu_lim ? 0 : gpu::gl_cpu_limited(&busy, &per100);
    if (!gpu_lim && !cpu_lim) return a;
    const bool docked = appletGetOperationMode() == AppletOperationMode_Console;
    const int s = docked ? cfg.res_docked : cfg.res_handheld;
    const u32 fps = per100 * 60 / 100;
    char b[96];
    int n = 0;
    bool rec_given = false;
    // an option, of one or two lines; the first that may be recommended is
    auto opt = [&](const std::string &l1, const char *l2 = nullptr, bool may_rec = true) {
        const bool rec = may_rec && !rec_given;
        rec_given |= rec;
        a.push_back("  " + std::to_string(++n) + ". " + l1 + (rec && !l2 ? " (recommended)" : ""));
        if (l2) a.push_back(std::string("     ") + l2 + (rec ? " (recommended)" : ""));
    };
    auto res_step = [&] {
        snprintf(b, sizeof b, "Resolution %dx -> %dx", s, s - 1);
        if (s > 1) opt(b);
    };
#ifndef __SWITCH2__
    u32 hz[3];
    console_clocks(hz);
    const u32 cpu_mhz = hz[0] / 1000000, gpu_mhz = hz[1] / 1000000;
    auto cpu_overclock = [&] {
        if (!cpu_mhz || cpu_mhz < 1780) opt("A clock tool (sys-clk): CPU 1785 MHz,", "the official maximum");
    };
#endif
    if (gpu_lim) {
        snprintf(b, sizeof b, "! The GPU is the limit here (about %u fps).", fps);
        a.push_back(b);
#ifdef __SWITCH2__
        res_step();
#else
        if (gpu_mhz) {
            snprintf(b, sizeof b, "  GPU %u MHz, CPU %u MHz, %s.", gpu_mhz, cpu_mhz, docked ? "docked" : "handheld");
            a.push_back(b);
        }
        if (docked) {
            res_step();
            if (gpu_mhz && gpu_mhz < 760) opt("A clock tool (sys-clk): GPU docked 768 MHz", "(it runs under that now)");
            else opt("A clock tool: GPU docked past 768 MHz,", "the official maximum: at your own risk", false);
        } else if (gpu_mhz && gpu_mhz < 455) {
            opt("A clock tool (sys-clk): GPU handheld 460", "MHz, the official maximum");
            res_step();
        } else {
            res_step();
            opt("A clock tool: GPU handheld past 460 MHz,", "the official maximum: at your own risk", false);
        }
#endif
        if (s <= 1) a.push_back("  The resolution is already 1x.");
    } else if (cpu_lim == 1) {
        a.push_back("! The game's own code is the limit here:");
        snprintf(b, sizeof b, "  its CPU core %u%% busy, about %u fps.", busy, fps);
        a.push_back(b);
#ifdef __SWITCH2__
        a.push_back("  A lower resolution won't help.");
#else
        if (cpu_mhz) snprintf(b, sizeof b, "  CPU %u MHz. A lower resolution won't help.", cpu_mhz);
        else snprintf(b, sizeof b, "  A lower resolution won't help.");
        a.push_back(b);
        cpu_overclock();
        if (!n) a.push_back("  The CPU is at its official maximum already.");
#endif
        a.push_back("  No menu option takes work off that core.");
    } else {
        a.push_back("! Our render thread is the limit here:");
#ifdef __SWITCH2__
        snprintf(b, sizeof b, "  %u%% busy, about %u fps.", busy, fps);
#else
        if (cpu_mhz) snprintf(b, sizeof b, "  %u%% busy, about %u fps. CPU %u MHz.", busy, fps, cpu_mhz);
        else snprintf(b, sizeof b, "  %u%% busy, about %u fps.", busy, fps);
#endif
        a.push_back(b);
        if (!cfg.gpu_vs) opt("Advanced > Vertex shaders: GPU");
        if (!cfg.gpu_effects) opt("Advanced > GPU effects: On");
#ifndef __SWITCH2__
        cpu_overclock();
#endif
        if (!n) a.push_back("  No option here lightens that thread.");
    }
    return a;
}
static std::atomic<bool> advice_shown{false};  // the menu shows advice now: redrawn once a second, as the clocks it quotes may change
static std::string advice_logged;              // the advice last written to the log (menu_m held); empty again when the menu closes

// The shaders made while the game plays (cfg.shader_bar): a bar at the bottom while they are, which is what a stutter then is. deko3d's
// compile thread has a queue (made of made plus waiting since this burst began); OpenGL makes each on the spot, so its bar shows the
// count made in this burst and stays a moment after the last. overlay_tick keeps these; the preload's own count (top right) comes first.
static u32 bar_made, bar_total;   // in this burst: made, and made plus waiting (0: none waiting, a count only)
static bool bar_shown;
// Advanced > Show clocks and load (the user, 2026-12-09: the speeds the game runs at, CPU, GPU and memory, and how much of each is in
// use; small, yet readable). Read once a second by overlay_tick:
// - the clocks, as clocks_switch.cpp reads them (0 where the console doesn't say: the line then has no MHz);
// - the CPU's load: the busier of the game's own threads and our GPU thread, each on a core of its own (what holds a game back is
//   one core, not their mean);
// - the GPU's: the driver's own figure, tenths of a percent (nvhost-ctrl-gpu's PMU load, what Status Monitor reads). Switch 1 only;
// - the memory's: what the program has in use of what it was given, where the system's count tells (see below).
extern "C" char *fake_heap_start, *fake_heap_end;  // (libnx: the heap malloc is given)
static std::atomic<u32> stat_hz[3], stat_cpu{0}, stat_gpu{~0u}, stat_mem{0};  // (stat_gpu ~0: not known)
static void stats_update() {
    static u64 t_last, busy_last;
    static u32 s_last, b_last;
    const u64 now = armTicksToNs(armGetSystemTick()), busy = gpu_busy_ns.load();
    const u32 sm = guest_samples.load(), bs = guest_busy_samples.load();
    const u64 wall = now - t_last;
    const u32 render = t_last && wall ? (u32)((busy - busy_last) * 100 / wall) : 0;
    const u32 guest = sm != s_last ? (bs - b_last) * 100 / (sm - s_last) : 0;
    t_last = now, busy_last = busy, s_last = sm, b_last = bs;
    stat_cpu = std::min<u32>(100, std::max(render, guest));
    u32 hz[3] = {};
    clocks::read(hz);
    for (int i = 0; i < 3; i++) stat_hz[i] = hz[i];
    // (The system's count of what the program uses has the whole heap in it, taken at the start: 99% always. So that count less the
    // heap, plus the part of the heap malloc has handed out.)
    u64 used = 0, total = 0;
    svcGetInfo(&used, InfoType_UsedMemorySize, CUR_PROCESS_HANDLE, 0);
    svcGetInfo(&total, InfoType_TotalMemorySize, CUR_PROCESS_HANDLE, 0);
    const u64 heap = (u64)(fake_heap_end - fake_heap_start), arena = mallinfo().arena;
    if (used >= heap && arena <= heap) used = used - heap + arena;
    // (97% and up: the program holds all its memory from the start, as on the Switch 2, where malloc has no heap of libnx's to
    // subtract; that says nothing of what is in use, so no figure is shown)
    const u32 mem = total ? (u32)(used * 100 / total) : ~0u;
    stat_mem = mem >= 97 ? ~0u : mem;
#ifndef __SWITCH2__
    static int state;  // 0 not tried, 1 open, 2 refused
    static u32 fd;
    if (!state) state = R_SUCCEEDED(nvOpen(&fd, "/dev/nvhost-ctrl-gpu")) ? 1 : 2;
    u32 load = 0;
    stat_gpu = state == 1 && R_SUCCEEDED(nvIoctl(fd, 0x80044715, &load)) ? std::min<u32>(100, load / 10) : ~0u;
#endif
}

// the picture, again: the menu if it's open, the frame rate and the readings if they're asked for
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
    // under the frame rate, in the same corner: the readings asked for and, while the menu is open, the clocks recommended
    int top_y = cfg.show_fps ? 34 : 8;
    auto top_line = [&](const char *t, u32 c) {
        ov_rect(8, top_y, (int)strlen(t) * 16 + 16, 22, 0x90000000u);
        ov_text(16, top_y + 3, t, c);
        top_y += 22;
    };
    if (cfg.show_res) {
        char b[32];
        const int sc = appletGetOperationMode() == AppletOperationMode_Console ? cfg.res_docked : cfg.res_handheld;
        snprintf(b, sizeof b, "%dx %dx%d", sc, 400 * sc, 240 * sc);
        top_line(b, OV_TEXT);
    }
    if (cfg.show_stats) {
        static const char *const k_name[3] = {"CPU", "GPU", "RAM"};
        const u32 pct[3] = {stat_cpu.load(), stat_gpu.load(), stat_mem.load()};
        for (int i = 0; i < 3; i++) {
            char b[40], load[8] = "";
            if (pct[i] != ~0u) snprintf(load, sizeof load, " %3u%%", pct[i]);
            if (const u32 mhz = stat_hz[i] / 1000000) snprintf(b, sizeof b, "%s %4u MHz%s", k_name[i], mhz, load);
            else if (*load) snprintf(b, sizeof b, "%s%s", k_name[i], load);
            else continue;
            top_line(b, pct[i] != ~0u && pct[i] >= 90 ? 0xff60ffffu : OV_TEXT);
        }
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
        std::vector<std::string> note(k_view_note[menu_view].begin(), k_view_note[menu_view].end());
        // The main view's advice while a verdict stands (menu_advice), and in the log once per change, so a console's log tells
        // what the user saw (2026-12-08)
        const std::vector<std::string> advice = menu_view == V_MAIN ? menu_advice() : std::vector<std::string>();
        {
            std::string &logged = advice_logged, all;
            for (const std::string &l : advice) all += (all.empty() ? "" : " | ") + l;
            if (menu_view == V_MAIN && all != logged) {
                logged = all;
                if (all.empty()) LOG("[switch] menu advice: none now (the verdict no longer stands)\n");
                else LOG("[switch] menu advice shown: %s\n", all.c_str());
            }
            advice_shown = true;  // (redrawn once a second: the clocks running now, in the advice and in the line at the top)
        }
        note.insert(note.end(), advice.begin(), advice.end());
#ifndef __SWITCH2__
        {  // The clocks recommended for this game and not running now, for the player to set with a clock tool: one line at the top
            int rec[clocks::COUNT];
            u32 minutes, hz[3];
            recommended(rec, &minutes);
            console_clocks(hz);
            const bool docked = appletGetOperationMode() == AppletOperationMode_Console;
            const int want[3] = {rec[clocks::CPU], docked ? rec[clocks::GPU_DOCKED] : rec[clocks::GPU_HANDHELD], rec[clocks::MEM]};
            static const char *const k_name[3] = {"CPU", "GPU", "RAM"};
            std::string line;
            for (int i = 0; i < 3; i++)
                if (want[i] && hz[i] && (int)(hz[i] / 1000000) + 5 < want[i])
                    line += (line.empty() ? "" : ", ") + std::string(k_name[i]) + " " + std::to_string(want[i]);
            if (!line.empty()) line = "Recommended for this game: " + line + " MHz (now " + std::to_string(hz[0] / 1000000) + ", " +
                                      std::to_string(hz[1] / 1000000) + ", " + std::to_string(hz[2] / 1000000) + ")";
            else if (minutes < 5) line = "Clocks: little measured yet, play a few minutes";
            else line = "Clocks: no change recommended for this game";
            top_line(line.c_str(), line[0] == 'R' ? OV_HI : OV_DIM);
        }
#endif
        std::vector<std::string> values;
        std::vector<int> heights;
        int h = 56 + (int)note.size() * 20 + (note.empty() ? 0 : 12) + 44;
        for (int it : items) {
            std::string v = menu_value(it);
            if ((int)v.size() > max_chars) v = v.substr(0, max_chars - 1) + "~";
            const bool two = !v.empty() && 16 * ((int)strlen(menu_label(it)) + 2 + (int)v.size()) > w - 2 * pad;
            values.push_back(v), heights.push_back(two ? 54 : 34), h += heights.back();
        }
        // (under the lines at the top left, where there is room for it)
        const int x = (1280 - w) / 2, y = std::max(0, std::min(std::max((720 - h) / 2, top_y + 6), 720 - h));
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
        for (const std::string &l : note)
            ov_text(x + pad, ry, l.c_str(), l[0] == '!' ? 0xff60ffffu : advice.empty() ? OV_DIM : OV_TEXT), ry += 20;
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

// the save slots that have a save (bit n for slot n), before the game is loaded: its program id from exheader.bin (loader.cpp reads
// it there too), and in each slot's folder (services/fs.cpp's save_data_root) a savedata/ with something in it, or an extdata/
static unsigned slots_used(const std::string &dir) {
    u64 id = 0;
    if (FILE *f = fopen((dir + "/exheader.bin").c_str(), "rb")) {
        u8 b[8];
        if (fseek(f, 0x200, SEEK_SET) == 0 && fread(b, 1, 8, f) == 8)
            for (int i = 7; i >= 0; i--) id = id << 8 | b[i];
        fclose(f);
    }
    if (!id) return 0;
    char tid[32];
    snprintf(tid, sizeof tid, "%016llx", (unsigned long long)id);
    const std::string root = g_save_base + "/" + tid;
    unsigned used = 0;
    for (int n = 1; n <= 9; n++) {
        const std::string d = n == 1 ? root : root + "/slot" + std::to_string(n);
        bool has = false;
        if (DIR *sd = opendir((d + "/savedata").c_str())) {
            while (struct dirent *e = readdir(sd))
                if (strcmp(e->d_name, ".") && strcmp(e->d_name, "..")) { has = true; break; }
            closedir(sd);
        }
        if (!has)
            if (DIR *ed = opendir((d + "/extdata").c_str())) has = true, closedir(ed);
        if (has) used |= 1u << n;
    }
    return used;
}

// the game's options into its own file (launch_switch.cpp's), when the menu closes
static void save_game_options() {
    launch::Options o = launch::defaults();
    o.res_handheld = cfg.res_handheld, o.res_docked = cfg.res_docked, o.layout = cfg.layout, o.show_fps = cfg.show_fps, o.soft = !cfg.gl;
    o.precise_choice = precise_choice, o.gpu_effects = cfg.gpu_effects, o.gpu_vs = cfg.gpu_vs ? 1 : 0, o.shader_bar = cfg.shader_bar;
    o.r3_layouts = r3_layouts;
    o.show_res = cfg.show_res, o.show_stats = cfg.show_stats;
    o.log_level = cfg.log_level;
    o.local_play = cfg.local_play;
    o.one_eye = cfg.one_eye;
    o.new_3ds = cfg.new_3ds;
    o.start_view = cfg.start_view;
    o.language = g_settings.language, o.language_known = true;
    o.save_slot = kernel::g_save_slot;
    launch::save_options(RECOMP_GAME_NAME, o, restored);  // (restored: the renderer and the screen before the game too)
    measured_save();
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
    cfg.show_res = d.show_res, cfg.show_stats = d.show_stats;
    cfg.log_level = d.log_level, rt_log_set_level(cfg.log_level);
    cfg.local_play = d.local_play;
    cfg.one_eye = d.one_eye, kernel::gsp_set_one_eye(cfg.one_eye);
    cfg.start_view = d.start_view;
    cfg.new_3ds = d.new_3ds != 0;
    r3_layouts = d.r3_layouts;
    precise_choice = d.precise_choice;
    cfg.shader_wait = shader_wait_file, gpu::gl_set_shader_wait(cfg.shader_wait, cfg.shader_wait_ms);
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
    // a view back to the one it was opened from, on the row that opened it
    auto back = [&] { go(V_MAIN, main_row(menu_view == V_LAYOUTS ? M_R3_LAYOUTS : M_ADVANCED)); };
    if ((down & HidNpadButton_B) && !close) {  // B: a view back to the one before, the main one closes
        if (menu_view == V_MAIN) close = true;
        else back();
    } else if (step && !close) {
        const int it = items[menu_sel];
        switch (it) {
        case M_RES_HANDHELD: cfg.res_handheld = (cfg.res_handheld + step + 4) % 5 + 1; gpu::gl_set_scale(cfg.res_handheld, cfg.res_docked); break;
        case M_RES_DOCKED: cfg.res_docked = (cfg.res_docked + step + 4) % 5 + 1; gpu::gl_set_scale(cfg.res_handheld, cfg.res_docked); break;
        case M_LOG_LEVEL:  // normal, detailed, crashes only; at once
            cfg.log_level = cfg.log_level == LOG_NORMAL ? (step > 0 ? LOG_DETAILED : LOG_CRASHES)
                          : cfg.log_level == LOG_DETAILED ? (step > 0 ? LOG_CRASHES : LOG_NORMAL)
                                                         : (step > 0 ? LOG_NORMAL : LOG_DETAILED);
            rt_log_set_level(cfg.log_level);
            break;
        case M_SHOW_RES: cfg.show_res = !cfg.show_res; break;
        case M_LOCAL_PLAY: cfg.local_play = (cfg.local_play + 3 + step) % 3; break;
        case M_ONE_EYE: cfg.one_eye = !cfg.one_eye, kernel::gsp_set_one_eye(cfg.one_eye); break;
        case M_START_VIEW: cfg.start_view = !cfg.start_view; break;
        case M_NEW_3DS: cfg.new_3ds = !cfg.new_3ds; break;
        case M_SHOW_STATS: cfg.show_stats = !cfg.show_stats; break;
        case M_FPS: cfg.show_fps = !cfg.show_fps; break;
        case M_LAYOUT: layout_index = (layout_index + layouts::count() + step) % layouts::count(); cfg.layout = layout_index; break;
        case M_R3_LAYOUTS: if (down & (HidNpadButton_A | HidNpadButton_Right)) go(V_LAYOUTS, 0); break;
        case M_VSHADERS: cfg.gpu_vs = cfg.gpu_vs ? 0 : 1; break;  // switch_gpu_vs_mode() reads it at each draw
        case M_PRECISE: {  // game's choice, on, off; from the next start (gl_precise_position is read before the first shader)
            static const int k_order[] = {-1, 1, 0};
            int at = 0;
            while (at < 2 && k_order[at] != precise_choice) at++;
            precise_choice = k_order[(at + step + 3) % 3];
            break;
        }
        case M_SHADER_BAR: cfg.shader_bar = !cfg.shader_bar; break;
        case M_SHADER_WAIT:  // for this session (switch.txt's shader_wait is where each start begins); the GPU thread reads it at each draw
            cfg.shader_wait = (cfg.shader_wait + 5 + step) % 5;
            gpu::gl_set_shader_wait(cfg.shader_wait, cfg.shader_wait_ms);
            break;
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
            if (down & HidNpadButton_A) back();
            break;
        default:
            if (it >= M_R3_BASE) {  // a layout in or out of R3's turn
                const unsigned bit = 1u << (it - M_R3_BASE);
                if ((r3_layouts & ~bit) & layouts::all_bits()) r3_layouts ^= bit;  // (one at least stays on)
            }
            break;
        }
    }
    if (close) {
        menu_open = false;
        frame_asked = restore_asked = false;
        advice_shown = false, advice_logged.clear();  // (shown again at the next opening, it is logged again)
        cfg.layout = layout_index;  // (R3's last choice too: the layout shown is the one kept)
        save_game_options();
        restored = false;
        LOG("[switch] menu closed: resolution %dx handheld, %dx docked; fps %d; layout %d (R3 %x); gpu effects %d; vertex shaders %s; "
            "language %d; exact vertex depth %d; shader bar %d; shader_wait %d; show resolution %d, clocks %d; log %d\n", cfg.res_handheld, cfg.res_docked, (int)cfg.show_fps,
            cfg.layout, r3_layouts, (int)cfg.gpu_effects, cfg.gpu_vs ? "GPU" : "CPU", g_settings.language, precise_choice, (int)cfg.shader_bar, cfg.shader_wait,
            (int)cfg.show_res, (int)cfg.show_stats, cfg.log_level);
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
        if (cfg.show_stats) stats_update();
        if (cfg.show_fps || cfg.show_stats || advice_shown) overlay_dirty = true;  // (the advice quotes the clocks: a change of the GPU clock row shows there)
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
            clocks::boosting(running);  // (a CPU clock this game chose: asked for again when the mode ends)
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
    // Motion as Toronja (Citra on the Switch, src/citra_switch/citra_switch.cpp's StartSixAxis and PollMotion) reads it, where it felt
    // right: the sensor of whatever is held (handheld, a Pro Controller, both Joy-Con or one), and in handheld the console's own
    // SevenSixAxis sensor first, which skips the Joy-Con's processing (an aim in game Z1 drifted slowly back on its own with
    // the handheld Joy-Con's, 2026-12-08)
    enum { kHandheld, kFullKey, kDualLeft, kDualRight, kLeft, kRight };
    HidSixAxisSensorHandle six[6];
    hidGetSixAxisSensorHandles(&six[kHandheld], 1, HidNpadIdType_Handheld, HidNpadStyleTag_NpadHandheld);
    hidGetSixAxisSensorHandles(&six[kFullKey], 1, HidNpadIdType_No1, HidNpadStyleTag_NpadFullKey);
    hidGetSixAxisSensorHandles(&six[kDualLeft], 2, HidNpadIdType_No1, HidNpadStyleTag_NpadJoyDual);
    hidGetSixAxisSensorHandles(&six[kLeft], 1, HidNpadIdType_No1, HidNpadStyleTag_NpadJoyLeft);
    hidGetSixAxisSensorHandles(&six[kRight], 1, HidNpadIdType_No1, HidNpadStyleTag_NpadJoyRight);
    for (auto &h : six) hidStartSixAxisSensor(h);
    const bool seven_init = R_SUCCEEDED(hidInitializeSevenSixAxisSensor());
    const bool seven = seven_init && R_SUCCEEDED(hidStartSevenSixAxisSensor());
    if (!seven) LOG("[switch] no SevenSixAxis sensor: motion from the controllers' sensors only\n");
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
            if (seven) hidStopSevenSixAxisSensor();
            if (seven_init) hidFinalizeSevenSixAxisSensor();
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
            share::set_status(fps_shown, cfg.show_fps, layout_index == 3 ? 1 : layout_index == 2 || layout_index == 4 ? 2 : 0);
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
            const int l = layout_index, n = layouts::count();
            for (int k = 1; k <= n; k++)
                if (r3_layouts >> ((l + k) % n) & 1) {
                    layout_index = (l + k) % n;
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
        const Layout &lay = layouts::at(layout_index);  // (any of its bottom screens takes the touch)
        HidTouchScreenState ts{};
        if (hidGetTouchScreenStates(&ts, 1) && ts.count > 0) {
            const int px = (int)ts.touches[0].x, py = (int)ts.touches[0].y;
            if (const Rect *b = lay.bottom_at(px, py)) {
                touch = true;
                tx = (u16)std::clamp((px - b->x) * 320 / b->w, 0, 319);
                ty = (u16)std::clamp((py - b->y) * 240 / b->h, 0, 239);
            }
        }
#ifdef __SWITCH2__
        if (R_SUCCEEDED(mouse_rc)) {
            padPointerUpdate(&mouse, &pad);
            if (const Rect *b = mouse.engaged ? lay.bottom_at(mouse.x, mouse.y) : nullptr) {
                const int mx = std::clamp((mouse.x - b->x) * 320 / b->w, 0, 319);
                const int my = std::clamp((mouse.y - b->y) * 240 / b->h, 0, 239);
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
        const bool pointer_mode = pointer_on && lay.bottom();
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
        // (the sensor picked as Toronja's PollMotion does; SevenSixAxis's unnamed values are acceleration then angular velocity, in
        // the same units as SixAxis's: g and turns a second)
        HidSixAxisSensorState ss{};
        bool have = false;
        const u32 styles = padGetStyleSet(&pad);
        if (seven && (styles & HidNpadStyleTag_NpadHandheld)) {
            HidSevenSixAxisSensorState s7{};
            size_t got = 0;
            if (R_SUCCEEDED(hidGetSevenSixAxisSensorStates(&s7, 1, &got)) && got &&
                (s7.unk_x18[0] || s7.unk_x18[1] || s7.unk_x18[2])) {
                ss.acceleration = {s7.unk_x18[0], s7.unk_x18[1], s7.unk_x18[2]};
                ss.angular_velocity = {s7.unk_x18[3], s7.unk_x18[4], s7.unk_x18[5]};
                have = true;
            }
        }
        auto read = [&](int k) { return hidGetSixAxisSensorStates(six[k], &ss, 1) > 0; };
        if (!have) {
            if (styles & HidNpadStyleTag_NpadHandheld) have = read(kHandheld);
            else if (styles & HidNpadStyleTag_NpadFullKey) have = read(kFullKey);
            else if (styles & HidNpadStyleTag_NpadJoyDual) {
                const u32 attr = padGetAttributes(&pad);
                have = ((attr & HidNpadAttribute_IsLeftConnected) && read(kDualLeft)) ||
                       ((attr & HidNpadAttribute_IsRightConnected) && read(kDualRight));
            } else if (styles & HidNpadStyleTag_NpadJoyLeft) have = read(kLeft);
            else if (styles & HidNpadStyleTag_NpadJoyRight) have = read(kRight);
        }
        // The receiver's motion (Toronja Link sends its console's sensor in the same units): whichever console is being moved is the
        // one that aims, and it stays the one while the hands are still for a moment, as Toronja has it (game_share.cpp, 2026-12-09:
        // the motion in the INPUT packet was read past and never used here)
        if (has_remote && remote.has_motion) {
            auto size = [](float x, float y, float z) { return sqrtf(x * x + y * y + z * z); };
            const float there = size(remote.motion[3], remote.motion[4], remote.motion[5]);
            const float here = have ? size(ss.angular_velocity.x, ss.angular_velocity.y, ss.angular_velocity.z) : 0.0f;
            static bool use_remote = false;
            if (there > 0.05f && there > here) {
                if (!use_remote) LOG("[share] motion: the receiver's controller is the one moving\n");
                use_remote = true;
            }
            else if (here > 0.05f && here > there) use_remote = false;
            if (use_remote || !have) {
                ss.acceleration = {remote.motion[0], remote.motion[1], remote.motion[2]};
                ss.angular_velocity = {remote.motion[3], remote.motion[4], remote.motion[5]};
                have = true;
            }
        }
        if (have && (ss.acceleration.x || ss.acceleration.y || ss.acceleration.z)) {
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
// (opacity, per cent: under 100 the screen is mixed with what the picture already has there)
static void blit(const u32 *src, int src_w, const Rect &r, u32 *fb, u32 fb_stride, int opacity = 100) {
    if (r.w <= 0) return;
    static std::vector<int> xs;
    xs.resize(r.w);
    for (int i = 0; i < r.w; i++) xs[i] = i * src_w / r.w;
    const u32 a = (u32)opacity * 256 / 100, ia = 256 - a;
    for (int y = 0; y < r.h; y++) {
        const u32 *row = src + (y * 240 / r.h) * src_w;
        u32 *dst = fb + (size_t)(r.y + y) * fb_stride + r.x;
        if (opacity >= 100) {
            for (int x = 0; x < r.w; x++) dst[x] = row[xs[x]];
        } else {
            for (int x = 0; x < r.w; x++) {  // (red and blue together, green apart: two multiplies a pixel)
                const u32 s = row[xs[x]], d = dst[x];
                const u32 rb = (((s & 0xff00ff) * a + (d & 0xff00ff) * ia) >> 8) & 0xff00ff;
                const u32 g = (((s & 0x00ff00) * a + (d & 0x00ff00) * ia) >> 8) & 0x00ff00;
                dst[x] = rb | g | 0xff000000u;
            }
        }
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
        const bool cleared = clears != 0;
        if (clears) {
            clears--;
            for (u32 y = 0; y < 720; y++) std::fill(px + y * stride, px + y * stride + 1280, RGBA8_MAXALPHA(0, 0, 0));
        }
        const Layout &lay = layouts::at(li);
        bool has[2] = {false, false}, mixed = false;
        for (const layouts::Item &it : lay.items) has[it.screen] = true, mixed |= it.opacity < 100;
        // (a screen less than opaque is mixed with the picture under it: that must be this frame's, not the buffer's last)
        if (mixed && !cleared)
            for (u32 y = 0; y < 720; y++) std::fill(px + y * stride, px + y * stride + 1280, RGBA8_MAXALPHA(0, 0, 0));
        if (has[0]) screen_pixels(kernel::gsp_framebuffer(0), 400, top);
        if (has[1]) {
            screen_pixels(kernel::gsp_framebuffer(1), 320, bottom);
            if (g_frame < pointer_until) {  // a small cross where the pointer is
                const int cx = pointer_x, cy = pointer_y;
                for (int d = -4; d <= 4; d++) {
                    if (cx + d >= 0 && cx + d < 320) bottom[cy * 320 + cx + d] = RGBA8_MAXALPHA(255, 40, 40);
                    if (cy + d >= 0 && cy + d < 240) bottom[(cy + d) * 320 + cx] = RGBA8_MAXALPHA(255, 40, 40);
                }
            }
        }
        for (const layouts::Item &it : lay.items) blit(it.screen ? bottom : top, it.screen ? 320 : 400, it.r, px, stride, it.opacity);
        overlay_tick();
        if (overlay_visible()) blend_overlay(px, stride);
        framebufferEnd(&fb);
        presented++;
    }
}

// The same with the GPU renderer, on the GPU thread: gl_backend.cpp draws each screen from the GPU's image of it, or converts guest
// memory when the game made the screen itself (screen_pixels)
namespace gpu {
void gl_present(const kernel::FramebufferInfo *fb, const int (*rects)[6], int nrects, const int *widths,
                void (*cpu_pixels)(const kernel::FramebufferInfo &, int, u32 *), const int *cross, const u32 *overlay, u32 overlay_version);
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
    const Layout &lay = layouts::at(layout_index);
    const kernel::FramebufferInfo fb[2] = {kernel::gsp_framebuffer(0), kernel::gsp_framebuffer(1)};
    int rects[layouts::MAX_ITEMS][6], nrects = 0;  // each: the screen, where it goes, its opacity in per cent
    for (const layouts::Item &it : lay.items)
        if (nrects < layouts::MAX_ITEMS) {
            const int r[6] = {it.screen, it.r.x, it.r.y, it.r.w, it.r.h, it.opacity};
            memcpy(rects[nrects++], r, sizeof r);
        }
    const int widths[2] = {400, 320};
    int cross[2];
    const Rect *b = pointer_on ? lay.bottom() : nullptr;
    if (b) {
        cross[0] = b->x + pointer_x * b->w / 320;
        cross[1] = b->y + pointer_y * b->h / 240;
    }
    gpu::gl_present(fb, rects, nrects, widths, screen_pixels, b ? cross : nullptr, overlay_visible() ? overlay_px : nullptr, ov_version);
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
        static u64 busy_seen;
        static u32 gs_seen, gb_seen;
        const u64 busy_all = gpu_busy_ns.load(), busy = busy_all - busy_seen;
        const u32 gs_all = guest_samples.load(), gb_all = guest_busy_samples.load(), gs = gs_all - gs_seen, gb = gb_all - gb_seen;
        busy_seen = busy_all, gs_seen = gs_all, gb_seen = gb_all;
        // (the normal level: these two every 10 s, and any 2 s under 20 frames a second; detailed: every 2 s)
        const double game_fps = (kernel::gsp_swaps(0) - last_swaps) / 2.0;
        if (rt_log_level() >= LOG_DETAILED || tick % 5 == 0 || game_fps < 20) {
            LOG("[watch] %us: game frames %.1f/s, GPU thread busy %u%%, guest threads busy %u%%, audio underruns %u\n", tick * 2, game_fps,
                (u32)(busy / 20000000), gs ? gb * 100 / gs : 0, switch_audio_underruns());
            LOG("[watch] %us: VBlanks %llu (+%llu), GPU lists %llu (+%llu), transfers %llu, presented %llu (+%llu), swaps %u/%u\n", tick * 2,
                (unsigned long long)f, (unsigned long long)(f - last_frame), (unsigned long long)l, (unsigned long long)(l - last_lists),
                (unsigned long long)kernel::gx_stats.transfers, (unsigned long long)p, (unsigned long long)(p - last_presented),
                kernel::gsp_swaps(0), kernel::gsp_swaps(1));
        }
        last_swaps = kernel::gsp_swaps(0);
        clocks::tick();  // (this game's clocks, asked for again where the console changed them)
        watch_stage = 4;
        if (tick % 5 == 0) {  // the console's clocks, heat and charge, every 10 s: game Z3 drawing twice as slowly after 13 minutes (2026-11-22)
            static bool opened;
            static bool ts_ok, psm_ok;
            if (!opened) {
                opened = true;
                ts_ok = R_SUCCEEDED(tsInitialize());
                psm_ok = R_SUCCEEDED(psmInitialize());
            }
            u32 hz[3] = {};
            console_clocks(hz);  // (the menu's advice reads them there too)
            s32 soc = 0, pcb = 0;
            if (ts_ok) tsGetTemperature(TsLocation_External, &soc), tsGetTemperature(TsLocation_Internal, &pcb);
            u32 charge = 0;
            if (psm_ok) psmGetBatteryChargePercentage(&charge);
            LOG("[watch] %us: CPU %u MHz, GPU %u MHz, memory %u MHz; SoC %d C, board %d C; battery %u%%\n", tick * 2, hz[0] / 1000000,
                hz[1] / 1000000, hz[2] / 1000000, soc, pcb, charge);
        }
        watch_stage = 5;
        // (every 5 minutes at the detailed level, and whenever the game has made no list: only the threads that haven't ended)
        if ((tick % 150 == 0 && rt_log_level() >= LOG_DETAILED) || l == last_lists) {
            LOG("[watch] threads:\n");
            kernel::dump_threads();  // (takes the kernel lock: if this is the last line, a thread holds it)
        }
        // A game stuck with its thread busy (no list for 6 s): the profiler samples where the threads are, for 20 s, once a session.
        // game M1 stopped after its third level with the game's thread at 100% in a loop the thread dump only hints at
        // (2026-12-08): tools/switch/prof_symbols.py names the places from the build's .elf
        {
            static int still, sampling;
            static bool done;
            still = l == last_lists ? still + 1 : 0;
            if (still == 3 && !done && !profiling) {
                done = true, sampling = 10;
                LOG("[watch] no GPU list for 6 s: sampling where the game's threads are for 20 s\n");
                if (rt_log_level() == LOG_CRASHES) rt_log_crash("a freeze (no GPU list for 6 s)");
                prof::start();
                // (asked for with a file on the card, sdmc:/3ds-nx/freeze-dump.txt: the game's memory as it is now, beside its log, to
                // read on the PC what the loop is walking)
                struct stat fst;
                if (stat("sdmc:/3ds-nx/freeze-dump.txt", &fst) == 0) {
                    kernel::dump_memory((kernel::save_root() + "/freeze").c_str());
                    LOG("[watch] the game's memory written to %s/freeze_<address>.bin\n", kernel::save_root().c_str());
                }
            } else if (sampling && --sampling == 0) {
                prof::stop();
                if (rt_log_level() == LOG_CRASHES) rt_log_crash("the freeze's samples");
            }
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
        if (!cfg.peek.empty()) {  // switch.txt's peek
            static u32 last[8], lines;
            for (size_t i = 0; i < cfg.peek.size() && lines < 500; i++)
                if (const u32 v = r32(cfg.peek[i]); v != last[i] || frames == 1) LOG("[peek] %08x = %08x\n", cfg.peek[i], v), last[i] = v, lines++;
        }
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
    clocks::release();  // (the system's clocks, before the HOME menu or the next program)
    measured_save();
    hid_stop = true;  // (before _exit closes hid: see hid_stop)
    gpu_park = true;  // (and vi and nvservices: see gpu_park)
    kernel::frontend_wake();
    for (int i = 0; i < 400 && !(hid_stopped && (gpu_parked || !gl_presents)); i++) svcSleepThread(5000000ull);
    if (gl_presents && !gpu_parked) LOG("[switch] the GPU thread didn't stop in 2 s: closing anyway\n");
    if (!kernel::stop_for_exit(1000)) LOG("[switch] a thread of the game was still in a host call after 1 s: closing anyway\n");
    LOG("[switch] closed\n");
    rt_log_sync();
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

// The Miis made in the console's Mii editor, for the games that ask for Miis: Mii Maker's database, the player's Mii, the Mii Selector
// (services/misc.cpp, fs.cpp, apt.cpp take them from kernel::g_host_miis; without one, the racing game says "You have no Mii").
// The console keeps them in its own format with more colours and glasses than a 3DS has; each is written here as 3DS store data
// (3dbrew's "Mii format"), the colours and glasses through the tables the console's own software uses when it writes a Mii to an
// amiibo (as open-source Switch emulators list them, core/hle/service/mii/types/raw_data.cpp). The first Mii is the player's.
// A Mii keeps the same id from one start to the next (made from the console's id for it), so a game finds again the one it saved.
static const u8 k_mii_skin[10] = {0, 1, 2, 3, 4, 5, 0, 1, 5, 5};
static const u8 k_mii_hair[100] = {
    0, 1, 2, 3, 4, 5, 6, 7, 0, 4, 3, 5, 4, 4, 6, 2, 0, 6, 4, 3, 2, 2, 7, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2,
    2, 2, 2, 2, 2, 2, 2, 4, 4, 4, 4, 4, 4, 4, 0, 0, 4, 4, 4, 4, 4, 4, 0, 0, 0, 4, 4, 4, 4, 4, 4, 5, 5, 5,
    4, 4, 4, 4, 4, 4, 4, 5, 7, 5, 7, 7, 7, 7, 7, 6, 7, 7, 7, 7, 7, 3, 7, 7, 7, 7, 7, 0, 4, 4, 4, 4};
static const u8 k_mii_eye[100] = {
    0, 2, 2, 2, 1, 3, 2, 3, 0, 1, 2, 3, 4, 5, 2, 2, 4, 2, 1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2,
    2, 2, 2, 2, 0, 0, 4, 4, 4, 4, 4, 4, 4, 1, 0, 4, 4, 4, 4, 4, 4, 4, 0, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5,
    5, 5, 5, 5, 5, 5, 5, 3, 3, 3, 3, 3, 3, 3, 3, 2, 2, 3, 3, 3, 3, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1};
static const u8 k_mii_mouth[100] = {
    4, 4, 4, 4, 4, 4, 4, 3, 4, 4, 4, 4, 4, 4, 4, 1, 4, 4, 4, 0, 1, 2, 3, 4, 4, 2, 3, 3, 4, 4, 4, 4, 1, 4,
    4, 2, 3, 3, 4, 4, 4, 4, 4, 4, 4, 3, 3, 3, 4, 4, 4, 3, 3, 3, 3, 3, 4, 4, 4, 4, 4, 3, 3, 3, 3, 4, 4, 4,
    4, 3, 3, 3, 3, 3, 3, 4, 4, 3, 3, 3, 3, 3, 3, 4, 3, 3, 3, 3, 3, 4, 0, 3, 3, 3, 3, 4, 3, 3, 3, 3};
static const u8 k_mii_glass_color[100] = {
    0, 1, 1, 1, 5, 1, 1, 4, 0, 5, 1, 1, 3, 5, 1, 2, 3, 4, 5, 4, 2, 2, 4, 4, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2,
    2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 0, 0, 0, 5, 5, 5, 5, 5, 5, 0, 5, 5,
    5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 1, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 5, 5, 5, 5, 5, 5};
static const u8 k_mii_glass_type[20] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 1, 2, 1, 3, 7, 7, 6, 7, 8, 7, 7};

static std::array<u8, 0x60> mii_as_3ds(const MiiCharInfo &c, int stock) {
    std::array<u8, 0x60> m{};
    const auto at = [](const u8 *t, size_t n, u8 i) -> u32 { return t[i < n ? i : 0]; };
    const auto put16 = [&](size_t o, u32 v) { m[o] = (u8)v, m[o + 1] = (u8)(v >> 8); };
    const auto put32 = [&](size_t o, u32 v) { put16(o, v), put16(o + 2, v >> 16); };
    u32 h = 2166136261u;  // (FNV-1a of the console's id for this Mii)
    for (u8 b : c.create_id.uuid.uuid) h = (h ^ b) * 16777619u;
    if (stock >= 0) h = 0x0570C000u + (u32)stock;  // (a stock Mii is given a new id each time it is read: its number instead)
    m[0x00] = 3;
    m[0x01] = (u8)(1 | (c.unk_x26 & 3) << 4);  // may be copied; the name's character set
    m[0x03] = 0x30;                            // made on a 3DS, as far as a game can tell (see mii_3ds)
    memcpy(&m[0x04], "3dsnxMii", 8);           // the console that made it: one made-up id for all of them
    const u32 id = 0x90000000u | (h & 0x0FFFFFFFu);  // an ordinary Mii (not a special one), then what tells it from the others
    m[0x0C] = (u8)(id >> 24), m[0x0D] = (u8)(id >> 16), m[0x0E] = (u8)(id >> 8), m[0x0F] = (u8)id;
    static const u8 mac[6] = {0x40, 0xF4, 0x07, 0x3D, 0x5E, 0x01};
    memcpy(&m[0x10], mac, 6);
    put16(0x18, (c.mii_sex & 1) | (u32)(c.mii_color & 15) << 10);  // no birthday; not a favourite
    for (int i = 0; i < 10 && c.mii_name[i]; i++) put16(0x1A + 2 * i, c.mii_name[i]), put16(0x48 + 2 * i, c.mii_name[i]);  // (its own maker)
    m[0x2E] = c.mii_height & 0x7F, m[0x2F] = c.mii_width & 0x7F;
    m[0x30] = (u8)((c.mii_face_shape & 15) << 1 | at(k_mii_skin, 10, c.mii_face_color) << 5);
    m[0x31] = (u8)((c.mii_wrinkles_style & 15) | (c.mii_makeup_style & 15) << 4);
    m[0x32] = c.mii_hair_style;
    m[0x33] = (u8)(at(k_mii_hair, 100, c.mii_hair_color) | (c.mii_has_hair_flipped & 1) << 3);
    put32(0x34, (c.mii_eye_style & 63) | at(k_mii_eye, 100, c.mii_eye_color) << 6 | (u32)(c.mii_eye_size & 15) << 9 |
                    (u32)(c.mii_eye_thickness & 7) << 13 | (u32)(c.mii_eye_angle & 31) << 16 | (u32)(c.mii_eye_pos_x & 15) << 21 |
                    (u32)(c.mii_eye_pos_y & 31) << 25);
    put32(0x38, (c.mii_eyebrow_style & 31) | at(k_mii_hair, 100, c.mii_eyebrow_color) << 5 | (u32)(c.mii_eyebrow_size & 15) << 8 |
                    (u32)(c.mii_eyebrow_thickness & 7) << 12 | (u32)(c.mii_eyebrow_angle & 15) << 16 | (u32)(c.mii_eyebrow_pos_x & 15) << 21 |
                    (u32)(c.mii_eyebrow_pos_y & 31) << 25);
    put16(0x3C, (c.mii_nose_style & 31) | (u32)(c.mii_nose_size & 15) << 5 | (u32)(c.mii_nose_pos & 31) << 9);
    put16(0x3E, (c.mii_mouth_style & 63) | at(k_mii_mouth, 100, c.mii_mouth_color) << 6 | (u32)(c.mii_mouth_size & 15) << 9 |
                    (u32)(c.mii_mouth_thickness & 7) << 13);
    put16(0x40, (c.mii_mouth_pos & 31) | (u32)(c.mii_mustache_style & 7) << 5);
    put16(0x42, (c.mii_beard_style & 7) | at(k_mii_hair, 100, c.mii_facial_hair_color) << 3 | (u32)(c.mii_mustache_size & 15) << 6 |
                    (u32)(c.mii_mustache_pos & 31) << 10);
    put16(0x44, at(k_mii_glass_type, 20, c.mii_glasses_style) | at(k_mii_glass_color, 100, c.mii_glasses_color) << 4 |
                    (u32)(c.mii_glasses_size & 15) << 7 | (u32)(c.mii_glasses_pos & 31) << 11);
    put16(0x46, (c.mii_has_mole & 1) | (u32)(c.mii_mole_size & 15) << 1 | (u32)(c.mii_mole_pos_x & 31) << 5 | (u32)(c.mii_mole_pos_y & 31) << 10);
    const u16 crc = kernel::mii_crc16(m.data(), 0x5E);
    m[0x5E] = (u8)(crc >> 8), m[0x5F] = (u8)crc;
    return m;
}

// (before the services start) kernel::g_host_miis from the console's Mii editor. Nothing read (no Mii made, or the service not to be
// had): the games get what they got before, a stand-in Mii and an empty Mii Maker.
static void read_console_miis() {
    Result rc = miiInitialize(MiiServiceType_User);
    if (R_FAILED(rc)) {
        LOG("[switch] the console's Miis: the Mii service gave %08x; games get the stand-in Mii\n", rc);
        return;
    }
    MiiDatabase db;
    bool stock = false;
    if (R_SUCCEEDED(rc = miiOpenDatabase(&db, MiiSpecialKeyCode_Normal))) {
        static MiiCharInfo infos[100];
        s32 total = 0;
        rc = miiDatabaseGet1(&db, MiiSourceFlag_Database, infos, 100, &total);
        // none made on this console: its stock Miis (the six every console has) rather than no Mii at all
        if (R_SUCCEEDED(rc) && total <= 0) stock = true, rc = miiDatabaseGet1(&db, MiiSourceFlag_Default, infos, 100, &total);
        if (R_SUCCEEDED(rc)) {
            for (s32 i = 0; i < total && i < 100; i++) kernel::g_host_miis.push_back(mii_as_3ds(infos[i], stock ? i : -1));
            if (total > 0) kernel::g_host_my_mii = 0;
        }
        miiDatabaseClose(&db);
    }
    miiExit();
    if (R_FAILED(rc)) LOG("[switch] the console's Miis: reading them gave %08x; games get the stand-in Mii\n", rc);
    else LOG("[switch] the console's Miis: %u, %s; the first is the player's\n", (unsigned)kernel::g_host_miis.size(),
             stock ? "its stock ones (none made in its Mii editor)" : "made in its Mii editor");
}

// what the screen before the game shows when the game's own file doesn't say (launch_switch.h): the builder's choice for this game
#ifndef RECOMP_START_VIEW
#define RECOMP_START_VIEW 0
#endif
int launch::default_start_view = RECOMP_START_VIEW;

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
        while (fgets(line, sizeof line, f)) {
            if (sscanf(line, " precise_position = %d", &v) == 1) precise_position = v < 0 ? 0 : v > 2 ? 1 : v;
            // the clocks this game recommends (the overclocking view's *), MHz, 0 the system's
            static const char *const k_rec[clocks::COUNT] = {" clock_cpu = %d", " clock_gpu_handheld = %d", " clock_gpu_docked = %d",
                                                             " clock_mem = %d"};
            for (int d = 0; d < clocks::COUNT; d++)
                if (sscanf(line, k_rec[d], &v) == 1) rec_game[d] = std::max(v, 0);
        }
        fclose(f);
    }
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
    std::string layout_problems;
    const int own_layouts = layouts::load(dir, &layout_problems);  // (before the options: they count the layouts)
    menu_layout_rows();
    r3_layouts = layouts::all_bits();
    launch::Options o = launch::defaults();  // (switch.txt's, for what the game's own file doesn't have yet)
    {  // the screen before the game: settings, and which renderer's NRO starts it (launch_switch.cpp)
        o.languages = kernel::regions_languages(smdh_regions(dir + EXEFS_PREFIX "icon.bin"));
        o.console_language = kernel::g_system_language;
        o.slots_used = slots_used(dir);
        // (the frame rate is shown only in a game where the player turned it on: switch.txt's show_fps, which older menus wrote for
        // every game, no longer starts a game with it on)
        o.res_handheld = cfg.res_handheld, o.res_docked = cfg.res_docked, o.layout = cfg.layout, o.soft = !cfg.gl;
        o.precise = precise_position, o.gpu_effects = cfg.gpu_effects, o.gpu_vs = cfg.gpu_vs, o.shader_bar = cfg.shader_bar;
        const launch::Result r = launch::run(RECOMP_GAME_NAME, dir.c_str(), o, argc, argv);
        boot_stage(r == launch::Result::Start ? "launch screen: start" : r == launch::Result::Leave ? "launch screen: the other renderer" : "launch screen: left");
        if (r == launch::Result::Quit) {
            __nx_applet_exit_mode = 0;  // (back to the Homebrew menu)
            exit(0);
        }
        cfg.res_handheld = o.res_handheld, cfg.res_docked = o.res_docked, cfg.layout = o.layout, cfg.show_fps = o.show_fps, cfg.gl = !o.soft;
        cfg.gpu_effects = o.gpu_effects, cfg.shader_bar = o.shader_bar;
        cfg.show_res = o.show_res, cfg.show_stats = o.show_stats;
        cfg.log_level = o.log_level;
        rt_log_set_level(cfg.log_level);  // (the lines before this were the normal level's)
        cfg.local_play = local_play_started = o.local_play;
        cfg.one_eye = o.one_eye, kernel::gsp_set_one_eye(cfg.one_eye);
        cfg.start_view = o.start_view;
        cfg.new_3ds = new_3ds_started = o.new_3ds != 0;
        kernel::set_new_3ds(cfg.new_3ds);  // (before the game asks)
        localplay::set_mode(cfg.local_play);  // (before the services start: nwm::UDS is the one with a link, or the one without)
        read_console_miis();
        if (o.gpu_vs != (cfg.gpu_vs != 0)) cfg.gpu_vs = o.gpu_vs;  // (switch.txt's 2, checked once, stays while the game says GPU)
        r3_layouts = o.r3_layouts;  // (the layout it starts in may be one R3 skips: R3 then goes to the next it has)
        precise_choice = o.precise_choice, precise_game = precise_position;
        precise_from_screen = o.precise != precise_position;
        precise_position = precise_now = o.precise;
        kernel::g_save_slot = o.save_slot;  // (the runtime's save folders: services/fs.cpp's save_data_root)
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
    gpu::gl_set_auto_res(cfg.auto_res);
    measured_load();
    gpu::gl_set_effects(cfg.gpu_effects);
    gpu::gl_set_shader_wait(cfg.shader_wait, cfg.shader_wait_ms);
    cfg.layout = std::clamp(cfg.layout, 0, layouts::count() - 1);
    layout_index = cfg.layout;
    std::set_terminate(on_terminate);
    atexit(on_exit);
    LOG("[switch] 3ds-nx: %s, from %s, applet type %d\n", g_game.name.c_str(), dir.c_str(), (int)at);
    if (own_layouts || !layout_problems.empty())
        LOG("[switch] layouts: %d of the game's own (layouts.txt) after the %d built in%s%s\n", own_layouts, layouts::BUILT_IN,
            layout_problems.empty() ? "" : "; ", layout_problems.c_str());
    {
        std::string cores;
        for (int c : cfg.worker_cores) cores += (cores.empty() ? "" : ",") + std::to_string(c);
        LOG("[switch] config: renderer %s, gpu_vs %d, gpu_threads %d, worker_cores %s (sdmc:/3ds-nx/switch.txt)\n", cfg.gl ? "gl" : "soft",
            cfg.gpu_vs, cfg.gpu_threads, cores.c_str());
    }
    gpu::gl_precise_position(precise_position);
    LOG("[switch] shader bar: %s; R3 layouts %x; shader_wait %d (%d ms)\n", cfg.shader_bar ? "on" : "off", r3_layouts, cfg.shader_wait, cfg.shader_wait_ms);
    // (said at every start: turned off once in a menu, it stayed off for a day in every game, and the battles of one ran at 23 fps
    // with nothing in the log to say why, 2026-12-08)
    LOG("[switch] frame copies into textures on the GPU: %s; resolution %dx handheld, %dx docked\n",
        cfg.gpu_effects ? "on" : "OFF (Advanced in the menu: through memory, slower)", cfg.res_handheld, cfg.res_docked);
    LOG("[switch] exact vertex depth (precise position): %s, %s\n", precise_position == 2 ? "on, another way" : precise_position ? "on" : "off",
        precise_from_screen ? "chosen in the menu (Advanced)" : "the game's own (render.txt)");
    LOG("[switch] save slot %d: %s\n", kernel::g_save_slot, kernel::save_data_root().c_str());
    LOG("[switch] start: settings\n");
    settings_load();
    // the language the screen before the game chose: the game is told it from its start (services/cfg.cpp reads settings.ini's). A
    // game file without one (written before the screen had it) takes settings.ini's, the in-game menu's choice until then
    if (o.language_known && g_settings.language != o.language) {
        g_settings.language = o.language;
        settings_save();
    } else if (!o.language_known) {
        save_game_options();
    }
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
