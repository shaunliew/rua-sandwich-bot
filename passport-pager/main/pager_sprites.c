#include "pager_sprites.h"

#include <stddef.h>
#include <string.h>

typedef const char *const sprite_t[PG_SPRITE_W];

static const struct { char key; uint32_t rgb; } PALETTE[] = {
    { 'W', 0xF4F4F4 }, { 'w', 0xC9CED6 },  // chef hat, clock face
    { 'D', 0x2E3640 },                     // outline
    { 'G', 0xA9B4C0 }, { 'g', 0x6E7A88 },  // robot metal
    { 'C', 0x4EE1FF },                     // eyes, Wi-Fi
    { 'R', 0xFF5A4E },                     // mouth, chest light
    { 'B', 0xE0A24A }, { 'b', 0x9A5E22 },  // bread, crust
    { 'L', 0x5BC45B }, { 'l', 0x2F8A3A },  // lettuce
    { 'T', 0xE8453C }, { 't', 0xB82A22 },  // tomato
    { 'M', 0xB5523B }, { 'm', 0x7A3324 },  // patty
    { 'S', 0xFFF6B0 },                     // sparkle
    { 'P', 0xDDE3EA }, { 'p', 0x8A949E },  // plate
};

// ---- Robot chef -------------------------------------------------------------
static sprite_t CHEF = {
    "....wWWWWWWw....", "...WWWWWWWWWW...", "...WWWWWWWWWW...", "....wWWWWWWw....",
    "....DDDDDDDD....", "...DGGGGGGGGD...", "...DGCCGGCCGD...", "...DGCCGGCCGD...",
    "...DGGGGGGGGD...", "...DGGgRRgGGD...", "....DDDDDDDD....", "..D.DGGGGGGD.D..",
    "..G.DGGRRGGD.G..", "..g.DGGGGGGD.g..", ".....Dg..gD.....", ".....DD..DD.....",
};
static sprite_t CHEF_BLINK = {
    "....wWWWWWWw....", "...WWWWWWWWWW...", "...WWWWWWWWWW...", "....wWWWWWWw....",
    "....DDDDDDDD....", "...DGGGGGGGGD...", "...DGGGGGGGGD...", "...DGDDGGDDGD...",
    "...DGGGGGGGGD...", "...DGGgRRgGGD...", "....DDDDDDDD....", "..D.DGGGGGGD.D..",
    "..G.DGGRRGGD.G..", "..g.DGGGGGGD.g..", ".....Dg..gD.....", ".....DD..DD.....",
};
static sprite_t CHEF_WAVE = {  // right arm up
    "....wWWWWWWw....", "...WWWWWWWWWW...", "...WWWWWWWWWW...", "....wWWWWWWw....",
    "....DDDDDDDD....", "...DGGGGGGGGD...", "...DGCCGGCCGD...", "...DGCCGGCCGD...",
    "...DGGGGGGGGD.G.", "...DGGgRRgGGD.G.", "....DDDDDDDD.g..", "..D.DGGGGGGDg...",
    "..G.DGGRRGGD....", "..g.DGGGGGGD....", ".....Dg..gD.....", ".....DD..DD.....",
};
static sprite_t CHEF_COOK = {  // arms out, stirring
    "....wWWWWWWw....", "...WWWWWWWWWW...", "...WWWWWWWWWW...", "....wWWWWWWw....",
    "....DDDDDDDD....", "...DGGGGGGGGD...", "...DGGCCGGCCD...", "...DGGCCGGCCD...",
    "...DGGGGGGGGD...", "...DGGgRRgGGD...", "....DDDDDDDD....", "....DGGGGGGD....",
    "..GgDGGRRGGDgG..", "....DGGGGGGD....", ".....Dg..gD.....", ".....DD..DD.....",
};
static sprite_t CHEF_TAP = {  // looking aside, tapping a foot
    "....wWWWWWWw....", "...WWWWWWWWWW...", "...WWWWWWWWWW...", "....wWWWWWWw....",
    "....DDDDDDDD....", "...DGGGGGGGGD...", "...DGGCCGGCCD...", "...DGGCCGGCCD...",
    "...DGGGGGGGGD...", "...DGGggggGGD...", "....DDDDDDDD....", "..D.DGGGGGGD.D..",
    "..G.DGGRRGGD.G..", "..g.DGGGGGGD.g..", ".....Dg...gD....", ".....DD...DD....",
};
static sprite_t CHEF_CHEER = {  // both arms up
    "....wWWWWWWw....", "...WWWWWWWWWW...", "...WWWWWWWWWW...", "....wWWWWWWw....",
    "....DDDDDDDD....", "...DGGGGGGGGD...", "...DGCCGGCCGD...", "...DGGGGGGGGD...",
    ".G.DGGGGGGGGD.G.", ".G.DGgRRRRgGD.G.", ".g..DDDDDDDD..g.", "...gDGGGGGGDg...",
    "....DGGRRGGD....", "....DGGGGGGD....", ".....Dg..gD.....", ".....DD..DD.....",
};
static sprite_t CHEF_SAD = {  // hat drooped, frown, arms down
    "................", "....wWWWWWWw....", "...WWWWWWWWWW...", "...wWWWWWWWWw...",
    "....DDDDDDDD....", "...DGGGGGGGGD...", "...DGGGGGGGGD...", "...DGCCGGCCGD...",
    "...DGGGGGGGGD...", "...DGGRggRGGD...", "....DDDDDDDD....", "....DGGGGGGD....",
    "...gDGGRRGGDg...", "...gDGGGGGGDg...", ".....Dg..gD.....", ".....DD..DD.....",
};
static sprite_t CHEF_SAD_TEAR = {
    "................", "....wWWWWWWw....", "...WWWWWWWWWW...", "...wWWWWWWWWw...",
    "....DDDDDDDD....", "...DGGGGGGGGD...", "...DGGGGGGGGD...", "...DGCCGGCCGD...",
    "...DGCGGGGGGD...", "...DGCRggRGGD...", "....DDDDDDDD....", "....DGGGGGGD....",
    "...gDGGRRGGDg...", "...gDGGGGGGDg...", ".....Dg..gD.....", ".....DD..DD.....",
};

// ---- Burger layers, bottom row on row 11 (just above the plate) -------------
static sprite_t PLATE = {
    "................", "................", "................", "................",
    "................", "................", "................", "................",
    "................", "................", "................", "................",
    ".PPPPPPPPPPPPPP.", "..pppppppppppp..", "................", "................",
};
static sprite_t BUN_BOTTOM = {  // 2 rows
    "................", "................", "................", "................",
    "................", "................", "................", "................",
    "................", "................", "..bBBBBBBBBBBb..", "...bbbbbbbbbb...",
    "................", "................", "................", "................",
};
static sprite_t PATTY = {  // 2 rows
    "................", "................", "................", "................",
    "................", "................", "................", "................",
    "................", "................", "..mMMMMMMMMMMm..", "..MmMMMmMMMmMM..",
    "................", "................", "................", "................",
};
static sprite_t LETTUCE = {  // 1 row
    "................", "................", "................", "................",
    "................", "................", "................", "................",
    "................", "................", "................", ".LLlLLLlLLLlLLL.",
    "................", "................", "................", "................",
};
static sprite_t TOMATO = {  // 1 row
    "................", "................", "................", "................",
    "................", "................", "................", "................",
    "................", "................", "................", "..tTTTTTTTTTTt..",
    "................", "................", "................", "................",
};
static sprite_t BUN_TOP = {  // 3 rows, sesame seeds
    "................", "................", "................", "................",
    "................", "................", "................", "................",
    "................", "....bBBWBBBb....", "...bBWBBBBWBb...", "..bBBBBBBBBBBb..",
    "................", "................", "................", "................",
};
static sprite_t ARM = {  // piston from the ceiling, gripper bar row 13, claws rows 14-15
    ".......Gg.......", ".......Gg.......", ".......Gg.......", "......DDDD......",
    ".......Gg.......", ".......Gg.......", ".......Gg.......", ".......Gg.......",
    "......DDDD......", ".......Gg.......", ".......Gg.......", ".......Gg.......",
    "......DRRD......", "..gGGGGGGGGGGg..", "..G..........G..", "..g..........g..",
};
static sprite_t SPARKLE_A = {
    ".S...........S..", "SSS.........SSS.", ".S...........S..", "................",
    "................", "................", "................", "................",
    "................", "................", "................", "................",
    "................", "................", "................", "................",
};
static sprite_t SPARKLE_B = {
    "......S.........", ".............S..", "................", "................",
    "..............S.", "................", "................", "S...............",
    "................", "................", "..............S.", ".S..............",
    "................", "................", "................", "................",
};
static sprite_t DROPPED = {  // slices fallen off the plate
    "................", "................", "................", "................",
    "................", "................", "................", "..........bbb...",
    ".........bBBBb..", "...bbb....bBBBb.", "..bBBBb.LL.bBBb.", "..bBBBbMmML.bb..",
    ".PPPPPPPPPPPPPP.", "..pppppppppppp..", "................", "................",
};

// ---- Clock (queued) ---------------------------------------------------------
static sprite_t CLOCK_A = {  // 3 o'clock
    "................", ".....DDDDDD.....", "...DDWWWWWWDD...", "..DWWWWDWWWWWD..",
    "..DWWWWDWWWWWD..", ".DWWWWWDWWWWWWD.", ".DWWWWWDWWWWWWD.", ".DWWWWWDDDDWWWD.",
    ".DWWWWWWWWWWWWD.", ".DWWWWWWWWWWWWD.", "..DWWWWWWWWWWD..", "..DWWWWWWWWWWD..",
    "...DDWWWWWWDD...", ".....DDDDDD.....", "................", "................",
};
static sprite_t CLOCK_B = {  // quarter past 3
    "................", ".....DDDDDD.....", "...DDWWWWWWDD...", "..DWWWWWWWWWWD..",
    "..DWWWWWWWWWWD..", ".DWWWWWWWWWWWWD.", ".DWWWWWWWWWWWWD.", ".DWWWWWDDDDWWWD.",
    ".DWWWWWDWWWWWWD.", ".DWWWWWDWWWWWWD.", "..DWWWWDWWWWWD..", "..DWWWWWWWWWWD..",
    "...DDWWWWWWDD...", ".....DDDDDD.....", "................", "................",
};

// ---- Wi-Fi signal (joining / sending / offline) -----------------------------
static sprite_t WIFI1 = {
    "................", "................", "................", "................",
    "................", "................", "................", "................",
    "................", "................", "................", "................",
    "................", ".......CC.......", ".......CC.......", "................",
};
static sprite_t WIFI2 = {
    "................", "................", "................", "................",
    "................", "................", "................", "................",
    "................", "................", "......CCCC......", ".....C....C.....",
    "................", ".......CC.......", ".......CC.......", "................",
};
static sprite_t WIFI3 = {
    "................", "................", "....CCCCCCCC....", "..CC........CC..",
    ".C............C.", "................", ".....CCCCCC.....", "...CC......CC...",
    "................", "................", "......CCCC......", ".....C....C.....",
    "................", ".......CC.......", ".......CC.......", "................",
};

static const char *const *const SPRITES[PG_SPRITE_COUNT] = {
    [SPR_CHEF] = CHEF, [SPR_CHEF_BLINK] = CHEF_BLINK, [SPR_CHEF_WAVE] = CHEF_WAVE,
    [SPR_CHEF_COOK] = CHEF_COOK, [SPR_CHEF_TAP] = CHEF_TAP, [SPR_CHEF_CHEER] = CHEF_CHEER,
    [SPR_CHEF_SAD] = CHEF_SAD, [SPR_CHEF_SAD_TEAR] = CHEF_SAD_TEAR,
    [SPR_PLATE] = PLATE, [SPR_BUN_BOTTOM] = BUN_BOTTOM, [SPR_PATTY] = PATTY,
    [SPR_LETTUCE] = LETTUCE, [SPR_TOMATO] = TOMATO, [SPR_BUN_TOP] = BUN_TOP, [SPR_ARM] = ARM,
    [SPR_SPARKLE_A] = SPARKLE_A,
    [SPR_SPARKLE_B] = SPARKLE_B,
    [SPR_CLOCK_A] = CLOCK_A, [SPR_CLOCK_B] = CLOCK_B,
    [SPR_WIFI1] = WIFI1, [SPR_WIFI2] = WIFI2, [SPR_WIFI3] = WIFI3, [SPR_DROPPED] = DROPPED,
};

static bool pixel(char c, uint32_t *out)
{
    if (c == '.') {
        *out = 0;
        return true;
    }
    for (size_t i = 0; i < sizeof PALETTE / sizeof PALETTE[0]; i++) {
        if (PALETTE[i].key == c) {
            *out = 0xFF000000u | PALETTE[i].rgb;
            return true;
        }
    }
    return false;
}

bool pager_sprite_render(pg_sprite_id_t id, uint32_t out[PG_SPRITE_PIXELS])
{
    if ((unsigned)id >= PG_SPRITE_COUNT || !SPRITES[id]) return false;
    for (int y = 0; y < PG_SPRITE_W; y++) {
        const char *row = SPRITES[id][y];
        if (!row || strlen(row) != PG_SPRITE_W) return false;
        for (int x = 0; x < PG_SPRITE_W; x++) {
            if (!pixel(row[x], &out[y * PG_SPRITE_W + x])) return false;
        }
    }
    return true;
}

bool pager_frame_render(const pg_frame_t *f, uint32_t out[PG_SPRITE_PIXELS])
{
    static uint32_t part[PG_SPRITE_PIXELS];  // callers serialized by the LVGL lock; keeps the stack small
    memset(out, 0, PG_SPRITE_PIXELS * sizeof out[0]);
    if (f->count > PG_FRAME_PARTS) return false;
    for (int i = 0; i < f->count; i++) {
        if (!pager_sprite_render((pg_sprite_id_t)f->parts[i].id, part)) return false;
        for (int y = 0; y < PG_SPRITE_W; y++) {
            int ty = y + f->parts[i].dy;
            if (ty < 0 || ty >= PG_SPRITE_W) continue;
            for (int x = 0; x < PG_SPRITE_W; x++) {
                uint32_t c = part[y * PG_SPRITE_W + x];
                if (c) out[ty * PG_SPRITE_W + x] = c;
            }
        }
    }
    return true;
}

// ---- Animations ---------------------------------------------------------------
#define P(id, dy) { (id), (dy) }
#define FRAME(...) { sizeof((pg_part_t[]){ __VA_ARGS__ }) / sizeof(pg_part_t), { __VA_ARGS__ } }
#define ONE(id) FRAME(P(id, 0))
#define LIFT 3  // rows the arm carries a layer above its resting place
#define PARK 2  // gripper row when the arm waits above the stack

static const pg_frame_t A_CHEF_IDLE[] = {
    ONE(SPR_CHEF), ONE(SPR_CHEF), ONE(SPR_CHEF), ONE(SPR_CHEF),
    ONE(SPR_CHEF), ONE(SPR_CHEF), ONE(SPR_CHEF), ONE(SPR_CHEF_BLINK),
};
static const pg_frame_t A_CHEF_WAVE[] = { ONE(SPR_CHEF_WAVE), ONE(SPR_CHEF) };
static const pg_frame_t A_CHEF_TAP[] = { ONE(SPR_CHEF), ONE(SPR_CHEF_TAP) };
static const pg_frame_t A_CHEF_COOK[] = { ONE(SPR_CHEF), ONE(SPR_CHEF_COOK) };
static const pg_frame_t A_CHEF_CHEER[] = { ONE(SPR_CHEF_CHEER), ONE(SPR_CHEF) };
static const pg_frame_t A_CHEF_SAD[] = {
    ONE(SPR_CHEF_SAD), ONE(SPR_CHEF_SAD), ONE(SPR_CHEF_SAD), ONE(SPR_CHEF_SAD_TEAR),
};
static const pg_frame_t A_SIGNAL[] = {
    ONE(SPR_WIFI1), ONE(SPR_WIFI2), ONE(SPR_WIFI3), ONE(SPR_WIFI3),
};
static const pg_frame_t A_NO_SIGNAL[] = { ONE(SPR_WIFI1), ONE(SPR_WIFI1), { 0 }, { 0 } };
static const pg_frame_t A_CLOCK[] = {
    ONE(SPR_CLOCK_A), ONE(SPR_CLOCK_A), ONE(SPR_CLOCK_B), ONE(SPR_CLOCK_B),
};
static const pg_frame_t A_DROPPED_SCENE[] = { ONE(SPR_DROPPED) };

#define SCENE(a) { (a), sizeof(a) / sizeof((a)[0]) }
static const struct { const pg_frame_t *frames; uint8_t count; } SCENES[PG_SCENE_COUNT] = {
    [SC_CHEF_IDLE] = SCENE(A_CHEF_IDLE), [SC_CHEF_WAVE] = SCENE(A_CHEF_WAVE),
    [SC_CHEF_TAP] = SCENE(A_CHEF_TAP), [SC_CHEF_COOK] = SCENE(A_CHEF_COOK),
    [SC_CHEF_CHEER] = SCENE(A_CHEF_CHEER), [SC_CHEF_SAD] = SCENE(A_CHEF_SAD),
    [SC_SIGNAL] = SCENE(A_SIGNAL),
    [SC_NO_SIGNAL] = SCENE(A_NO_SIGNAL), [SC_CLOCK] = SCENE(A_CLOCK),
    [SC_DROPPED] = SCENE(A_DROPPED_SCENE),
};

// ---- Burger built from the ordered item's layers ----------------------------
#define MAX_LAYERS 5
#define ARM_BAR_ROW 13  // gripper bar row inside the ARM sprite

static const struct {
    const char *item;
    uint8_t count;
    uint8_t layers[MAX_LAYERS];
} RECIPES[] = {  // matches the backend menu (sandwich_bot/menu.py)
    { "classic-burger", 4, { SPR_BUN_BOTTOM, SPR_PATTY, SPR_LETTUCE, SPR_BUN_TOP } },
    { "tomato-burger", 4, { SPR_BUN_BOTTOM, SPR_PATTY, SPR_TOMATO, SPR_BUN_TOP } },
    { "the-works", 5, { SPR_BUN_BOTTOM, SPR_PATTY, SPR_LETTUCE, SPR_TOMATO, SPR_BUN_TOP } },
    { "veggie", 4, { SPR_BUN_BOTTOM, SPR_LETTUCE, SPR_TOMATO, SPR_BUN_TOP } },
    { "plain-burger", 3, { SPR_BUN_BOTTOM, SPR_PATTY, SPR_BUN_TOP } },
};

static pg_frame_t s_build[1 + 3 * MAX_LAYERS + 2], s_sandwich[1], s_ready[2];
static uint8_t s_build_count;

static int thickness(uint8_t id)
{
    if (id == SPR_BUN_TOP) return 3;
    if (id == SPR_LETTUCE || id == SPR_TOMATO) return 1;
    return 2;
}

static void add(pg_frame_t *f, uint8_t id, int dy)
{
    f->parts[f->count++] = (pg_part_t){ id, (int8_t)dy };
}

// Arm frame with the gripper bar one row above a layer whose top row is top_row.
static pg_frame_t with_arm(pg_frame_t f, int top_row)
{
    add(&f, SPR_ARM, top_row - 1 - ARM_BAR_ROW);
    return f;
}

bool pager_sprites_set_item(const char *item)
{
    size_t r = 0;
    bool known = false;
    for (size_t i = 0; item && i < sizeof RECIPES / sizeof RECIPES[0]; i++) {
        if (strcmp(item, RECIPES[i].item) == 0) {
            r = i;
            known = true;
        }
    }
    pg_frame_t stack = { 0 }, bounced = { 0 };
    add(&stack, SPR_PLATE, 0);
    add(&bounced, SPR_PLATE, 0);
    uint8_t n = 0;
    s_build[n++] = with_arm(stack, PARK);
    int below = 0;  // rows already stacked
    for (int i = 0; i < RECIPES[r].count; i++) {
        uint8_t id = RECIPES[r].layers[i];
        int dy = -below;
        int top = 12 - thickness(id) + dy;  // resting top row
        pg_frame_t carry = stack, place = stack;
        add(&carry, id, dy - LIFT);
        add(&place, id, dy);
        s_build[n++] = with_arm(carry, top - LIFT);
        s_build[n++] = with_arm(place, top);
        add(&stack, id, dy);
        add(&bounced, id, dy - 2);
        s_build[n++] = with_arm(stack, top - LIFT);
        below += thickness(id);
    }
    s_build[n++] = with_arm(stack, PARK);
    s_build[n++] = with_arm(stack, PARK);
    s_build_count = n;
    s_sandwich[0] = stack;
    s_ready[0] = stack;
    add(&s_ready[0], SPR_SPARKLE_A, 0);
    s_ready[1] = bounced;
    add(&s_ready[1], SPR_SPARKLE_B, 0);
    return known;
}

const pg_frame_t *pager_scene(pg_scene_t scene, uint8_t *count)
{
    if ((unsigned)scene >= PG_SCENE_COUNT) return NULL;
    if (!s_build_count) pager_sprites_set_item(NULL);
    if (scene == SC_BUILD || scene == SC_SANDWICH || scene == SC_READY) {
        *count = scene == SC_BUILD ? s_build_count : scene == SC_SANDWICH ? 1 : 2;
        return scene == SC_BUILD ? s_build : scene == SC_SANDWICH ? s_sandwich : s_ready;
    }
    *count = SCENES[scene].count;
    return SCENES[scene].frames;
}
