// Logging, guest memory reservation, and the address -> recompiled function dispatcher.
#ifdef __WIIU__
#include <coreinit/memdefaultheap.h>
#include <coreinit/memexpheap.h>
#include <malloc.h>
#elif defined(__SWITCH__)
#include <malloc.h>
#include <dlfcn.h>
#else
#include <sys/mman.h>
#include <dlfcn.h>
#endif
#include <unistd.h>

#include <TargetConditionals.h>

#include <setjmp.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <map>
#include <mutex>

#include "kernel.h"
#include "loader.h"
#include "rt.h"

u8 *g_mem;
int g_verbose;
static std::mutex log_mutex;
static FILE *log_file;
void (*g_fatal_hook)(const char *msg);
void watch_report();

u64 g_frame;

static std::string log_path;

#ifdef __WIIU__
// On the console a line only goes into memory here. The PC reads it over the network (rt_log_read, port/wiiu/net_console.cpp), and rt_log_sync takes it to the card once, when the
// game ends. Threads that can't wait log too, holding locks the rest of the game needs (the GPU thread's surface lines come in bursts at every scene load), and the card can
// take a long time to answer, so nothing about logging touches it while the game runs, including at start-up.
static constexpr u32 LOG_RING = 1 << 18;
static char *log_ring, *log_copy;  // from the heap, not half a megabyte more for the system's loader to set up
static u64 log_in, log_out;
static std::mutex log_card_mutex;

static void log_put(const char *s, u32 n) {
    std::lock_guard<std::mutex> lk(log_mutex);
    if (!log_ring) {
        log_ring = (char *)malloc(LOG_RING * 2);
        if (!log_ring) return;
        log_copy = log_ring + LOG_RING;
    }
    for (u32 i = 0; i < n; i++) log_ring[((u32)log_in + i) & (LOG_RING - 1)] = s[i];
    log_in += n;
}

void rt_log_open(const std::string &path) { log_path = path; }

void rt_log_sync() {
    std::lock_guard<std::mutex> card(log_card_mutex);
    u32 n;
    {
        std::lock_guard<std::mutex> lk(log_mutex);
        if (!log_ring) return;
        if (log_in - log_out > LOG_RING) log_out = log_in - LOG_RING;  // the oldest lines are gone
        n = (u32)(log_in - log_out);
        for (u32 i = 0; i < n; i++) log_copy[i] = log_ring[((u32)log_out + i) & (LOG_RING - 1)];
        log_out = log_in;
    }
    if (!n || log_path.empty()) return;
    static bool started;
    if (!started) {
        started = true;
        remove((log_path + ".prev").c_str());
        rename(log_path.c_str(), (log_path + ".prev").c_str());
    }
    if (FILE *f = fopen(log_path.c_str(), "a")) {
        fwrite(log_copy, 1, n, f);
        fclose(f);
    }
}

// What's new since *pos, for a reader with its own place in the log
u32 rt_log_read(u64 &pos, char *out, u32 max) {
    std::lock_guard<std::mutex> lk(log_mutex);
    if (!log_ring) return 0;
    if (log_in - pos > LOG_RING) pos = log_in - LOG_RING;
    const u32 n = (u32)std::min<u64>(log_in - pos, max);
    for (u32 i = 0; i < n; i++) out[i] = log_ring[((u32)pos + i) & (LOG_RING - 1)];
    pos += n;
    return n;
}

// Debug aid ("logsync" in the data folder, frontend_wiiu.cpp): every line goes to the card as it's logged, so a crash that takes the whole
// program down (Cemu, which dies on a bad guest access) still leaves the lines that led up to it. Slow; never for play.
bool g_log_each_line;

void rt_log(const char *fmt, ...) {
    char msg[2048];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof msg, fmt, ap);
    va_end(ap);
    char line[2080];
    const int n = snprintf(line, sizeof line, "%6llu %s", (unsigned long long)g_frame, msg);
    log_put(line, std::min<u32>((u32)std::max(n, 0), sizeof line - 1));
    if (g_log_each_line) rt_log_sync();
}
#else
void rt_log_open(const std::string &path) {
    std::lock_guard<std::mutex> lk(log_mutex);
    remove((path + ".prev").c_str());  // rename onto an existing file fails on the Switch (and on Windows): the last run's log was lost
    rename(path.c_str(), (path + ".prev").c_str());
    log_file = fopen(path.c_str(), "w");
    log_path = path;
}

void rt_log_sync() {
    std::lock_guard<std::mutex> lk(log_mutex);
    if (!log_file) return;
    fclose(log_file);
    log_file = fopen(log_path.c_str(), "a");
}

// The log as it is now, for a reader while the game runs (the Switch's file server): the card won't open a file a second time while
// it's open for writing, so it's closed, read and opened again, the lines of other threads waiting meanwhile. False: not this path.
bool rt_log_read_whole(const std::string &path, std::string &out) {
    std::lock_guard<std::mutex> lk(log_mutex);
    if (path != log_path || !log_file) return false;
    fclose(log_file);
    out.clear();
    if (FILE *f = fopen(log_path.c_str(), "rb")) {
        char buf[65536];
        for (size_t n; (n = fread(buf, 1, sizeof buf, f)) > 0;) out.append(buf, n);
        fclose(f);
    }
    log_file = fopen(log_path.c_str(), "a");
    return true;
}

void rt_log(const char *fmt, ...) {
    std::lock_guard<std::mutex> lk(log_mutex);
    char msg[2048];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof msg, fmt, ap);
    va_end(ap);
    fprintf(stderr, "%6llu %s", (unsigned long long)g_frame, msg);
    fflush(stderr);
    if (log_file) {
        fprintf(log_file, "%6llu %s", (unsigned long long)g_frame, msg);
        fflush(log_file);
#ifdef __SWITCH__
        // libnx commits a file's writes to the card only on fsync or close: a game closed from HOME kept none. At most every 250 ms (each
        // one holds this lock while the card writes); a FATAL syncs at once, the lines before it with it
        static auto last_sync = std::chrono::steady_clock::now() - std::chrono::seconds(1);
        const auto now = std::chrono::steady_clock::now();
        if (now - last_sync >= std::chrono::milliseconds(250)) {
            fsync(fileno(log_file));
            last_sync = now;
        }
#endif
    }
}
#endif

// For a hang report: whether a thread holds the log's lock right now
bool rt_log_busy() {
    const bool got = log_mutex.try_lock();
    if (got) log_mutex.unlock();
    return !got;
}

void rt_fatal(const char *fmt, ...) {
    char msg[2048];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof msg, fmt, ap);
    va_end(ap);
#ifdef __WIIU__
    rt_log("FATAL: %s", msg);
#else
    {
        std::lock_guard<std::mutex> lk(log_mutex);
        fprintf(stderr, "FATAL: %s", msg);
        fflush(stderr);
        if (log_file) {
            fprintf(log_file, "%6llu FATAL: %s", (unsigned long long)g_frame, msg);
            fflush(log_file);
#ifdef __SWITCH__
            fsync(fileno(log_file));
#endif
        }
    }
#endif
    watch_report();  // (RECOMP_WATCH) who touched the watched page before the failure
    if (g_fatal_hook) g_fatal_hook(msg);
    _exit(1);
}

std::string read_cstr(u32 a, size_t max) {
    std::string s;
    for (size_t i = 0; i < max; i++) {
        char ch = (char)g_mem[gaddr(a + i)];  // (clamped: ldr:ro reads module names through the game's pointers)
        if (!ch) break;
        s += ch;
    }
    return s;
}

namespace mem {
static u32 hle_next = HLE_BASE;

void init() {
#ifdef __WIIU__
    // The old-3DS address map fits under 0x20000000, so a flat 512 MB block stands in for the 64-bit hosts' 4 GiB reservation.
    g_mem = (u8 *)MEMAllocFromDefaultHeapEx(0x20010000, 0x10000);
    if (!g_mem) FATAL("cannot allocate guest memory\n");
    memset(g_mem, 0, 0x20010000);
    return;
#endif
#ifdef __SWITCH__
    // No lazily committed reservations on the Switch: the old-3DS map fits under 0x20000000, so a flat 512 MB block, as on the Wii U.
    // An application (title takeover) has about 3.2 GB; the album applet's ~440 MB can't hold it (port/switch/frontend_switch.cpp checks).
    g_mem = (u8 *)memalign(0x10000, 0x20010000);
    if (!g_mem) FATAL("cannot allocate guest memory (start the game from a title, not the album: hold R while opening one)\n");
    memset(g_mem, 0, 0x20010000);
    return;
#endif
    // 4 GiB for the guest address space plus a guard so unaligned accesses at the top stay mapped
    size_t size = (1ull << 32) + 0x10000;
#if !defined(__WIIU__) && !defined(__SWITCH__)
    void *p = mmap(nullptr, size, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON | MAP_NORESERVE, -1, 0);
    if (p == MAP_FAILED)
        FATAL(TARGET_OS_IOS ? "cannot reserve guest memory (an iPhone or iPad needs the app signed with the Extended "
                              "Virtual Addressing capability)\n"
                            : "cannot reserve guest memory\n");
    g_mem = (u8 *)p;
#endif
}

u32 paddr_to_vaddr(u32 pa) {
    if (pa >= FCRAM_PADDR && pa < FCRAM_PADDR + LINEAR_SIZE) return pa - FCRAM_PADDR + LINEAR_BASE;
    if (pa >= VRAM_PADDR && pa < VRAM_PADDR + VRAM_SIZE) return pa - VRAM_PADDR + VRAM_BASE;
    if (pa >= DSP_PADDR && pa < DSP_PADDR + DSP_SIZE) return pa - DSP_PADDR + DSP_BASE;
    return 0;
}

u8 *paddr_ptr(u32 pa) {
    u32 va = paddr_to_vaddr(pa);
    return va ? g_mem + va : nullptr;
}

u32 vaddr_to_paddr(u32 va) {
    if (va >= LINEAR_BASE && va < LINEAR_BASE + LINEAR_SIZE) return va - LINEAR_BASE + FCRAM_PADDR;
    if (va >= VRAM_BASE && va < VRAM_BASE + VRAM_SIZE) return va - VRAM_BASE + VRAM_PADDR;
    if (va >= DSP_BASE && va < DSP_BASE + DSP_SIZE) return va - DSP_BASE + DSP_PADDR;
    return 0;
}

u32 hle_alloc(u32 size, u32 align) {
    u32 a = (hle_next + align - 1) & ~(align - 1);
    hle_next = a + ((size + 0xFFF) & ~0xFFFu);
    if (hle_next > HLE_BASE + HLE_SIZE) FATAL("HLE memory exhausted\n");
    memset(g_mem + a, 0, size);
    return a;
}

#ifdef __WIIU__
// The block is 512 MB of real memory whatever the game maps of it, and what the title's heap had left held every texture, every guest thread's
// stack and the shader compiler. With that full, a 4 MB texture or one more thread ended the game: "out of memory for a 4194304 byte texture"
// in game M7 and "no memory for a guest thread" in game P (two testers' consoles, 2026-11-11 and 12). Between the end of its
// program and 0x08000000, where its heap starts, a game can map nothing on a 3DS but its modules (kernel.cpp leaves their region out for a
// game that has any), and kernel.cpp lets it map nothing here: that stretch, about 100 MB of the block, is a heap for the host's largest needs.
static MEMHeapHandle lent_heap;
static u32 lent_from, lent_to;

void lend(u32 from, u32 to) {
    if (lent_heap || to < from + (8 << 20)) return;
    lent_heap = MEMCreateExpHeapEx(g_mem + from, to - from, MEM_HEAP_FLAG_USE_LOCK);  // the GPU's thread and the game's threads both ask
    if (lent_heap) lent_from = from, lent_to = to;
}

bool lent(u32 addr, u32 size) { return lent_heap && addr < lent_to && addr + size > lent_from; }

void *host_alloc(u32 align, u32 size) {
    void *p = lent_heap ? MEMAllocFromExpHeapEx(lent_heap, size, (int)align) : nullptr;
    return p ? p : memalign(align, size);
}

void host_free(void *p) {
    if (lent_heap && (u8 *)p >= g_mem + lent_from && (u8 *)p < g_mem + lent_to) MEMFreeToExpHeap(lent_heap, p);
    else free(p);
}
#endif
}  // namespace mem

// ---------------------------------------------------------------- dispatch
#ifdef RECOMP_MODULES  // several games in one app: the chosen game's module gives its table (set_game_code)
static const GuestEntry *guest_entries;
static u32 guest_entry_count;
void set_game_code(const GuestEntry *entries, u32 count) {
    guest_entries = entries;
    guest_entry_count = count;
}
#else
extern "C" const GuestEntry guest_entries[];
extern "C" const u32 guest_entry_count;
#endif

const GuestEntry *dispatch_lookup(u32 addr) {
    u32 lo = 0, hi = guest_entry_count;
    while (lo < hi) {
        u32 mid = (lo + hi) / 2;
        if (guest_entries[mid].addr < addr) lo = mid + 1;
        else hi = mid;
    }
    if (lo < guest_entry_count && guest_entries[lo].addr == addr) return &guest_entries[lo];
    return nullptr;
}

u32 function_start(u32 addr) {  // (entries are sorted; a function's own start has entry 0)
    u32 lo = 0, hi = guest_entry_count;
    while (lo < hi) {
        u32 mid = (lo + hi) / 2;
        if (guest_entries[mid].addr <= addr) lo = mid + 1;
        else hi = mid;
    }
    while (lo > 0 && guest_entries[lo - 1].entry != 0) lo--;
    return lo > 0 ? guest_entries[lo - 1].addr & ~1u : 0;
}

#define DCACHE 8192
#ifdef __WIIU__  // no thread-local storage in an RPX; shared is safe, as one guest thread runs at a time
static struct { u32 addr; const GuestEntry *e; } dcache[DCACHE];
#else
static thread_local struct { u32 addr; const GuestEntry *e; } dcache[DCACHE];
#endif

static const GuestEntry *lazy_lookup(u32 addr);

u64 rt_lookups, rt_lookup_misses;  // for kstats_report

static const GuestEntry *lookup_cached(u32 addr) {
    rt_lookups++;
    auto &slot = dcache[(addr >> 2) & (DCACHE - 1)];
    if (slot.e && slot.addr == addr) return slot.e;
    rt_lookup_misses++;
    static u32 pretend_missing = getenv("RECOMP_TEST_LAZY") ? (u32)strtoul(getenv("RECOMP_TEST_LAZY"), nullptr, 16) : 0;
    const GuestEntry *e = addr == pretend_missing ? nullptr : dispatch_lookup(addr);
    if (!e && !(addr & 1) && addr != pretend_missing) e = dispatch_lookup(addr | 1);  // a Thumb target reached without bit 0
    if (!e) e = lazy_lookup(addr);
    slot.addr = addr;
    slot.e = e;
    return e;
}

// ---- lazy recompilation: code the static analysis missed is recompiled into a dylib on first use
static std::mutex lazy_m;
static std::map<u32, GuestEntry> lazy_map;

static const GuestEntry *lazy_lookup(u32 addr) {
    std::lock_guard<std::mutex> lk(lazy_m);
    auto it = lazy_map.find(addr);
    return it == lazy_map.end() ? nullptr : &it->second;
}

static bool lazy_compile(u32 addr) {
#ifdef _WIN32
    // tools/win/build3ds.py leaves this in the run's folder: it makes lazy/lazy_<address>.dll there, built against the program's own exports
    char hexaddr[16], dll[64];
    snprintf(hexaddr, sizeof hexaddr, "%x", addr);
    snprintf(dll, sizeof dll, "lazy\\lazy_%x.dll", addr);
    LOG("[lazy] recompiling missing code at %08x\n", addr);
    if (system((std::string(".\\lazy.cmd ") + hexaddr).c_str()) != 0) return false;
    void *h = dlopen(dll, RTLD_NOW);
    if (!h) {
        LOG("[lazy] dlopen: %s\n", dlerror());
        return false;
    }
    auto ents = (const GuestEntry *)dlsym(h, "guest_lazy_entries");
    auto count = (const u32 *)dlsym(h, "guest_lazy_count");
    if (!ents || !count) return false;
    std::lock_guard<std::mutex> lk(lazy_m);
    for (u32 i = 0; i < *count; i++) lazy_map[ents[i].addr] = ents[i];
    return true;
#elif defined(RECOMP_SOURCE_DIR) && !TARGET_OS_IOS && !defined(RECOMP_MODULES)  // (iOS has no compiler to run)
    std::string root = RECOMP_SOURCE_DIR;
    std::string game = RECOMP_GAME;
    char gamedir[4096];
    if (!realpath(g_game.dir.c_str(), gamedir)) return false;
    char base[256];
    snprintf(base, sizeof base, "%s/build/lazy/lazy_%08x", root.c_str(), addr);
    char hexaddr[16];
    snprintf(hexaddr, sizeof hexaddr, "%x", addr);
    std::string cmd = "mkdir -p '" + root + "/build/lazy' && cd '" + root + "' && $( [ -x .venv/bin/python ] && echo .venv/bin/python || echo python3 ) -m tools.recomp.gen '" +
                      gamedir + "' generated/" + game + " --lazy " + hexaddr + " --lazy-out " + base +
                      ".c > /dev/null && clang -O1 -w -ffp-contract=off -fno-strict-aliasing -shared -fPIC "
                      "-undefined dynamic_lookup -Iruntime -Igenerated/" + game + " " + base + ".c -o " + base + ".dylib";
    LOG("[lazy] recompiling missing code at %08x\n", addr);
    if (system(cmd.c_str()) != 0) return false;
    void *h = dlopen((std::string(base) + ".dylib").c_str(), RTLD_NOW);
    if (!h) {
        LOG("[lazy] dlopen: %s\n", dlerror());
        return false;
    }
    auto ents = (const GuestEntry *)dlsym(h, "guest_lazy_entries");
    auto count = (const u32 *)dlsym(h, "guest_lazy_count");
    if (!ents || !count) return false;
    std::lock_guard<std::mutex> lk(lazy_m);
    for (u32 i = 0; i < *count; i++) lazy_map[ents[i].addr] = ents[i];
    return true;
#else
    (void)addr;
    return false;
#endif
}

static const GuestEntry *dispatch_miss(CPU *c) {
    u32 addr = c->pc;
    if (auto e = lazy_lookup(addr)) return e;
    // in the game's own folder (the next build reads it from there), and in the shared one older tools read
    const std::string own = kernel::save_root() + "/missing_functions.txt";
    for (const std::string &path : {own, g_save_base + "/missing_functions.txt"}) {
        if (FILE *f = fopen(path.c_str(), "a")) {
            fprintf(f, "0x%08x\n", addr);
            fclose(f);
        }
    }
    LOG("[lazy] no code at %08x (lr=%08x)\n", addr, c->r[14]);
    if (addr < mem::CODE_BASE)  // a null (or near-null) function pointer: nothing to recompile
        FATAL("jump to %08x (lr=%08x sp=%08x r0=%08x r1=%08x r2=%08x r3=%08x r4=%08x)\n", addr, c->r[14], c->r[13],
              c->r[0], c->r[1], c->r[2], c->r[3], c->r[4]);
    if (lazy_compile(addr) || ((addr & 1) && lazy_compile(addr & ~1u))) {
        if (auto e = lazy_lookup(addr)) return e;
    }
    FATAL("no recompiled code at 0x%08x (lr=%08x sp=%08x r0-r12 %08x %08x %08x %08x %08x %08x %08x %08x %08x %08x %08x %08x %08x); added to %s\n",
          addr, c->r[14], c->r[13], c->r[0], c->r[1], c->r[2], c->r[3], c->r[4], c->r[5], c->r[6], c->r[7], c->r[8], c->r[9], c->r[10], c->r[11], c->r[12],
          own.c_str());
}

static int trace_left = -1;
static void trace(CPU *c, const char *why) {
    if (trace_left < 0) {
        const char *t = getenv("RECOMP_TRACE");
        trace_left = t ? atoi(t) : 0;
    }
    if (trace_left > 0) {
        trace_left--;
        LOG("[trace] %s %08x r0=%08x r1=%08x r4=%08x r5=%08x sp=%08x lr=%08x\n", why, c->pc, c->r[0], c->r[1], c->r[4],
            c->r[5], c->r[13], c->r[14]);
    }
}

constexpr int kHooks = 4;
static struct {
    u32 addr;
    void (*fn)(CPU *);
} hooks[kHooks];
static std::atomic<int> hook_count;
constexpr u32 CALL_RETURN = 0xFFFF0004u;  // where rt_guest_call's function returns to

void rt_add_dispatch_hook(u32 addr, void (*hook)(CPU *c)) {
    const int n = hook_count;
    if (n == kHooks) FATAL("more than %d dispatch hooks\n", kHooks);
    hooks[n] = {addr, hook};
    hook_count = n + 1;  // (published once the entry is in)
}

u32 rt_guest_call(CPU *c, u32 fn, u32 a0, u32 a1, u32 a2, u32 a3) {
    const CPU saved = *c;
    c->r[0] = a0, c->r[1] = a1, c->r[2] = a2, c->r[3] = a3;
    c->r[14] = CALL_RETURN;
    c->pc = fn;
    while (c->pc != CALL_RETURN) {
        const GuestEntry *e = lookup_cached(c->pc);
        if (!e) e = dispatch_miss(c);
        e->fn(c, e->entry);
    }
    const u32 r = c->r[0];
    *c = saved;
    return r;
}

// ---- the game's own setjmp / longjmp
// A game's longjmp puts the registers back and jumps to where its setjmp returned. Here that jump reached the dispatcher from deep
// inside the calls made since, and the code after the setjmp ran again as a new call on top of them. That can't work in fast code:
// the function that called setjmp and every caller above it keep their saved registers and stack pointer in C locals, and those
// were in frames the jump never went back to (a fighting game stopped entering its fights: a jump to a data address, 2026-12-05).
// So the generated code calls the rest of the function that called setjmp through rt_jmp_tail (gen.py), which marks the place with
// the host's setjmp; when the dispatcher is asked for that return address with that stack pointer, it is the game's longjmp, and
// the host's longjmp goes back to the mark: the C frames in between are dropped, the callers above are as they were.
// A jump back to a function that has already returned (coroutines that copy their stack) finds no mark and goes the old way.
struct JumpMark {
    CPU *c;
    u32 pc, sp, lr0;
    jmp_buf env;
};
constexpr int kJumpMarks = 16;
#ifdef __WIIU__  // (no thread-local storage there; one guest thread runs at a time, and a mark names its thread's CPU)
static JumpMark jump_marks[kJumpMarks];
static int jump_mark_count;
#else
static thread_local JumpMark jump_marks[kJumpMarks];
static thread_local int jump_mark_count;
#endif

extern "C" void rt_jmp_tail(CPU *c, GuestFn rest) {
    if (jump_mark_count == kJumpMarks) {  // (deeper than any game has gone: this one's jump back goes the old way)
        rt_log("[jmp] more than %d setjmp frames at once (%08x)\n", kJumpMarks, c->pc);
        rest(c, 0x80000000u);
        return;
    }
    const int at = jump_mark_count;
    JumpMark *const m = &jump_marks[at];
    m->c = c, m->pc = c->pc, m->sp = c->r[13], m->lr0 = c->pad;
    setjmp(m->env);  // the game's longjmp comes back here from the dispatcher (jump_back), the registers put back by the game
    for (;;) {
        jump_mark_count = at + 1;  // (the marks of the frames a jump dropped go with them)
        c->pad = m->lr0;
        rest(c, 0x80000000u);
        // Returned to the caller, or the game's longjmp seen another way: fast code leaves a call that came back somewhere else by
        // returning itself, so the calls since the setjmp may all have returned up to here without the dispatcher being asked.
        if (c->pc != m->pc || c->r[13] != m->sp) break;
        static std::atomic<int> said;
        if (said < 8 && said.fetch_add(1) < 8) rt_log("[jmp] the game's longjmp to %08x (sp %08x, value %u), by returns\n", m->pc, m->sp, c->r[0]);
    }
    jump_mark_count = at;
}

static void jump_back(CPU *c) {
    for (int i = jump_mark_count - 1; i >= 0; i--) {
        JumpMark &m = jump_marks[i];
        if (m.c == c && m.pc == c->pc && m.sp == c->r[13]) {
            static std::atomic<int> said;
            if (said < 8 && said.fetch_add(1) < 8) rt_log("[jmp] the game's longjmp to %08x (sp %08x, value %u): back to its setjmp's frame\n", m.pc, m.sp, c->r[0]);
            longjmp(m.env, 1);
        }
    }
}

extern "C" void rt_dispatch(CPU *c, u32) {
    trace(c, "dispatch");
    if (__builtin_expect(jump_mark_count, 0)) jump_back(c);
    if (const int n = hook_count.load(std::memory_order_acquire); __builtin_expect(n, 0))
        for (int i = 0; i < n; i++)
            if (c->pc == hooks[i].addr) hooks[i].fn(c);
    if (__builtin_expect(c->pc == CALL_RETURN, 0)) return;  // (an indirect return from rt_guest_call's function)
    const GuestEntry *e = lookup_cached(c->pc);
    if (__builtin_expect(!e, 0)) {
        if (c->pc == EXIT_MAGIC) return;
        e = dispatch_miss(c);
    }
    e->fn(c, e->entry);
}

void run_guest(CPU *c) {
    jump_mark_count = 0;
    while (c->pc != EXIT_MAGIC) {
        trace(c, "top");
        const GuestEntry *e = lookup_cached(c->pc);
        if (!e) e = dispatch_miss(c);
        e->fn(c, e->entry);
    }
}

// Debugging: generated C with logging inserted by hand (tools/dbg_inject.py) can't call rt_log, which is C++.
extern "C" void rt_debug_log(const char *fmt, ...) {
    char buf[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    kernel::Thread *t = kernel::current_thread();
    rt_log("[t%u] %s", t ? t->id : 0, buf);
}

extern "C" void rt_undefined(CPU *c, u32 addr, u32 word) {
    FATAL("undefined instruction %08x at %08x (lr=%08x)\n", word, addr, c->r[14]);
}
