// The screen layouts: where the 3DS's two screens go in the console's 1280x720 picture. The five every game has, then the game's
// own, made in the PC tool's Layouts section and sent with the game as <game folder>/layouts.txt:
//
//     layout = My layout          a new layout starts; its name (ASCII, 24 characters at most)
//     top = 0 120 800 480         a top screen: x y width height, in 1280x720 pixels
//     bottom = 800 180 480 360    a bottom screen; either may be there more than once, or not at all
//     top = 0 0 400 240 60        a fifth number: the screen's opacity in per cent (10 to 100; 100 without it). The screens are
//                                 drawn in the order they are written, so one less than opaque shows those before it through
//
// A screen drawn more than once costs one more textured rectangle each: nothing that shows in the frame rate.
#pragma once
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

namespace layouts {

struct Rect {
    int x, y, w, h;
    bool contains(int px, int py) const { return w > 0 && px >= x && py >= y && px < x + w && py < y + h; }
};
struct Item {
    int screen;  // 0 top, 1 bottom
    Rect r;
    int opacity = 100;  // per cent
};
struct Layout {
    std::string name;
    std::vector<Item> items;
    // the bottom screen a point is on, for the touch screen (the one drawn last is on top); null: none
    const Rect *bottom_at(int px, int py) const {
        for (size_t i = items.size(); i-- > 0;)
            if (items[i].screen == 1 && items[i].r.contains(px, py)) return &items[i].r;
        return nullptr;
    }
    // the largest bottom screen, where the stick's pointer is drawn; null: the layout has none
    const Rect *bottom() const {
        const Rect *best = nullptr;
        for (const Item &it : items)
            if (it.screen == 1 && (!best || it.r.w > best->w)) best = &it.r;
        return best;
    }
};

constexpr int BUILT_IN = 5;
constexpr int MAX_LAYOUTS = 17;  // the five and twelve of the game's own (a bit each in the options' r3_layouts; a menu row each)
constexpr int MAX_ITEMS = 8;

// 1280x720: the top screen is 400x240, the bottom 320x240
inline std::vector<Layout> &table() {
    static std::vector<Layout> t = {
        {"Side by side", {{0, {0, 120, 800, 480}}, {1, {800, 180, 480, 360}}}},
        {"Large top", {{0, {0, 72, 960, 576}}, {1, {960, 240, 320, 240}}}},
        {"Large bottom", {{0, {0, 0, 320, 192}}, {1, {320, 0, 960, 720}}}},
        {"Top only", {{0, {40, 0, 1200, 720}}}},
        {"Bottom only", {{1, {160, 0, 960, 720}}}},
    };
    return t;
}
inline int count() { return (int)table().size(); }
inline const Layout &at(int i) { return table()[(size_t)std::clamp(i, 0, count() - 1)]; }
inline unsigned all_bits() { return count() >= 32 ? ~0u : (1u << count()) - 1; }

// The game's own layouts, after the five. Returns how many were added; a line it can't read is skipped and said in `problems`.
inline int load(const std::string &game_dir, std::string *problems = nullptr) {
    std::vector<Layout> &t = table();
    t.resize(BUILT_IN);
    FILE *f = fopen((game_dir + "/layouts.txt").c_str(), "r");
    if (!f) return 0;
    char line[256];
    int n = 0;
    while (fgets(line, sizeof line, f)) {
        char *p = line;
        while (*p == ' ' || *p == '\t') p++;
        if (*p == '#' || *p == '\r' || *p == '\n' || !*p) continue;
        char key[16] = "", val[128] = "";
        if (sscanf(p, " %15[a-z] = %127[^\r\n]", key, val) != 2) continue;
        if (!strcmp(key, "layout")) {
            if ((int)t.size() >= MAX_LAYOUTS) break;
            std::string name;
            for (const char *c = val; *c && name.size() < 24; c++) name += (*c >= 32 && *c < 127) ? *c : '?';
            while (!name.empty() && name.back() == ' ') name.pop_back();
            if (name.empty()) name = "Layout " + std::to_string(t.size() - BUILT_IN + 1);
            t.push_back({name, {}});
            n++;
        } else if ((!strcmp(key, "top") || !strcmp(key, "bottom")) && (int)t.size() > BUILT_IN) {
            Rect r{};
            Layout &l = t.back();
            int opacity = 100;
            if (sscanf(val, "%d %d %d %d %d", &r.x, &r.y, &r.w, &r.h, &opacity) >= 4 && r.w >= 16 && r.h >= 12 && r.x >= 0 && r.y >= 0 &&
                r.x + r.w <= 1280 && r.y + r.h <= 720 && (int)l.items.size() < MAX_ITEMS)
                l.items.push_back({key[0] == 'b' ? 1 : 0, r, std::clamp(opacity, 10, 100)});
            else if (problems)
                *problems += "\"" + l.name + "\": a screen outside the picture or too many, left out; ";
        }
    }
    fclose(f);
    // a layout with no screen at all would be a black picture with no way to see the menu's effect: dropped
    for (size_t i = t.size(); i-- > (size_t)BUILT_IN;)
        if (t[i].items.empty()) {
            if (problems) *problems += "\"" + t[i].name + "\": no screens, left out; ";
            t.erase(t.begin() + (long)i);
            n--;
        }
    return n;
}

}  // namespace layouts
