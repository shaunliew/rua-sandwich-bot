#include "pager_ui.h"

#include <string.h>

#include "lvgl.h"
#include "pager_sprites.h"

#define COLOR_TEXT 0xF2F2F2
#define COLOR_DIM 0xA8B0BC
#define COLOR_ALERT 0xFF5A4E
#define COLOR_READY 0xFFB300
#define COLOR_ACCENT 0x4EE1FF
#define COLOR_INK 0x141008  // text on the flashing gold background
#define COLOR_STEP_OFF 0x2A3242
#define COLOR_COUNTER 0x8A5A32
#define COLOR_COUNTER_TOP 0xB57D4A

#define SPRITE_PX 96  // 16x16 art drawn 6x, nearest-neighbour
#define CHEF_Y 30
#define ITEM_Y (CHEF_Y + SPRITE_PX)
#define COUNTER_Y (ITEM_Y + 13 * 6)  // plate's bottom row rests on the counter
#define STEP_W 60
#define STEP_GAP 8
#define STEPS 3  // queued, making, ready
#define FRAME_MS 250

typedef struct {
    uint32_t top, bottom, accent;
} theme_t;

static const theme_t THEME_HOME = { 0x23355E, 0x0B1020, 0x4EE1FF };
static const theme_t THEME_QUEUED = { 0x1F4E79, 0x0B1020, 0x4EA8FF };
static const theme_t THEME_MAKING = { 0x6B3A16, 0x1A0E06, 0xFFA24E };
static const theme_t THEME_READY = { 0x5C4400, 0x1A1300, COLOR_READY };
static const theme_t THEME_FLASH = { COLOR_READY, COLOR_READY, COLOR_INK };
static const theme_t THEME_FAILED = { 0x5E1A1E, 0x1A0808, COLOR_ALERT };

typedef struct {
    lv_obj_t *img;
    lv_image_dsc_t dsc;
    uint32_t px[PG_SPRITE_PIXELS];
    const pg_frame_t *frames;
    uint8_t count;
    const pg_frame_t *shown;  // frame currently in px, NULL for none
} slot_t;

static lv_obj_t *s_scr, *s_title, *s_caption, *s_note, *s_hint, *s_step[STEPS];
static slot_t s_chef, s_item;
static uint32_t s_tick;
static int s_last_menu_idx = -1;

static lv_obj_t *label(const lv_font_t *font, int32_t y, uint32_t color)
{
    lv_obj_t *l = lv_label_create(s_scr);
    lv_obj_set_width(l, 224);
    lv_obj_set_style_text_font(l, font, 0);
    lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
    lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0);
    lv_label_set_long_mode(l, LV_LABEL_LONG_WRAP);
    lv_obj_align(l, LV_ALIGN_TOP_MID, 0, y);
    return l;
}

static lv_obj_t *box(int32_t x, int32_t y, int32_t w, int32_t h, uint32_t color)
{
    lv_obj_t *o = lv_obj_create(s_scr);
    lv_obj_remove_style_all(o);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, h);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(o, lv_color_hex(color), 0);
    return o;
}

static void slot_init(slot_t *s, int32_t y)
{
    s->dsc.header.magic = LV_IMAGE_HEADER_MAGIC;
    s->dsc.header.cf = LV_COLOR_FORMAT_ARGB8888;
    s->dsc.header.w = PG_SPRITE_W;
    s->dsc.header.h = PG_SPRITE_W;
    s->dsc.header.stride = PG_SPRITE_W * sizeof(uint32_t);
    s->dsc.data_size = sizeof s->px;
    s->dsc.data = (const uint8_t *)s->px;
    s->img = lv_image_create(s_scr);
    lv_obj_set_size(s->img, SPRITE_PX, SPRITE_PX);
    lv_image_set_inner_align(s->img, LV_IMAGE_ALIGN_STRETCH);
    lv_image_set_antialias(s->img, false);
    lv_obj_align(s->img, LV_ALIGN_TOP_MID, 0, y);
    lv_obj_set_hidden(s->img, true);
}

static void slot_update(slot_t *s)
{
    const pg_frame_t *f = s->frames ? &s->frames[s_tick % s->count] : NULL;
    if (f == s->shown) return;
    if (!f || !pager_frame_render(f, s->px)) {
        lv_obj_set_hidden(s->img, true);
        s->shown = NULL;
        return;
    }
    s->shown = f;
    lv_image_set_src(s->img, &s->dsc);
    lv_obj_set_hidden(s->img, false);
    lv_obj_invalidate(s->img);
}

static void slot_play(slot_t *s, pg_scene_t scene, bool force)
{
    uint8_t count = 0;
    const pg_frame_t *frames = scene < PG_SCENE_COUNT ? pager_scene(scene, &count) : NULL;
    if (!force && s->frames == frames && s->count == count) return;
    s->frames = frames;
    s->count = count;
    if (force) s->shown = NULL;
    slot_update(s);
}

static void frame_timer(lv_timer_t *t)
{
    (void)t;
    s_tick++;
    slot_update(&s_chef);
    slot_update(&s_item);
}

void pager_ui_init(void)
{
    s_last_menu_idx = 0;
    pager_sprites_set_item(pager_menu_item(0));
    s_scr = lv_obj_create(NULL);
    lv_obj_set_scrollable(s_scr, false);
    lv_obj_set_style_bg_grad_dir(s_scr, LV_GRAD_DIR_VER, 0);
    s_title = label(&lv_font_montserrat_14, 8, COLOR_DIM);
    lv_label_set_long_mode(s_title, LV_LABEL_LONG_MODE_CLIP);
    lv_obj_t *counter = box(0, COUNTER_Y, 240, 14, COLOR_COUNTER);
    lv_obj_set_style_border_side(counter, LV_BORDER_SIDE_TOP, 0);
    lv_obj_set_style_border_width(counter, 3, 0);
    lv_obj_set_style_border_color(counter, lv_color_hex(COLOR_COUNTER_TOP), 0);
    slot_init(&s_chef, CHEF_Y);
    slot_init(&s_item, ITEM_Y);
    s_caption = label(&lv_font_montserrat_20, 228, COLOR_TEXT);
    lv_label_set_long_mode(s_caption, LV_LABEL_LONG_MODE_CLIP);
    int32_t x = (240 - STEPS * STEP_W - (STEPS - 1) * STEP_GAP) / 2;
    for (int i = 0; i < STEPS; i++) {
        s_step[i] = box(x + i * (STEP_W + STEP_GAP), 258, STEP_W, 8, COLOR_STEP_OFF);
        lv_obj_set_style_radius(s_step[i], 2, 0);
    }
    s_note = label(&lv_font_montserrat_14, 272, COLOR_ALERT);
    lv_label_set_long_mode(s_note, LV_LABEL_LONG_MODE_CLIP);
    s_hint = label(&lv_font_montserrat_14, 296, COLOR_DIM);
    lv_label_set_long_mode(s_hint, LV_LABEL_LONG_MODE_CLIP);
    lv_timer_create(frame_timer, FRAME_MS, NULL);
    lv_screen_load(s_scr);
}

static void set_text(lv_obj_t *l, const char *text)
{
    if (strcmp(lv_label_get_text(l), text) != 0) lv_label_set_text(l, text);
}

static void set_steps(int done, uint32_t accent)
{
    for (int i = 0; i < STEPS; i++) {
        lv_obj_set_hidden(s_step[i], done < 0);
        lv_obj_set_style_bg_color(s_step[i], lv_color_hex(i < done ? accent : COLOR_STEP_OFF), 0);
    }
}

void pager_ui_render(const pager_t *p, bool flash_phase)
{
    bool sprite_changed = false;
    if (p->menu_idx != s_last_menu_idx) {
        s_last_menu_idx = p->menu_idx;
        pager_sprites_set_item(pager_menu_item(p->menu_idx));
        sprite_changed = true;
    }

    char title_buf[32] = "SANDWICH PAGER";
    char note_buf[48] = "";
    const char *title = title_buf, *caption = "", *note = note_buf, *hint = "";
    pg_scene_t chef = SC_CHEF_IDLE, item = SC_SANDWICH;
    const theme_t *theme = &THEME_HOME;
    uint32_t fg = COLOR_TEXT, dim = COLOR_DIM, note_color = COLOR_ALERT;
    int steps = -1;

    switch (p->screen) {
    case PG_HOME:
        lv_snprintf(title_buf, sizeof title_buf, "MENU %d/%d", p->menu_idx + 1, PG_MENU_COUNT);
        if (p->wifi_up) {
            caption = pager_menu_name(p->menu_idx);
            hint = "UP/DN: pick  OK: order";
        } else {
            item = SC_SIGNAL;
            caption = "Joining Wi-Fi";
        }
        if (p->send_failed) note = "Couldn't send. Try again.";
        break;
    case PG_SENDING:
        chef = SC_CHEF_WAVE;
        item = SC_SIGNAL;
        caption = "Sending...";
        hint = "Hold OK: back";
        steps = 0;
        break;
    case PG_WAITING:
        lv_snprintf(title_buf, sizeof title_buf, "ORDER %s", p->order_id);
        if (p->status == PG_ST_MAKING) {
            chef = SC_CHEF_COOK;
            item = SC_BUILD;
            caption = p->step[0] ? p->step : "Making...";
            theme = &THEME_MAKING;
            steps = 2;
        } else {
            chef = SC_CHEF_TAP;
            item = SC_CLOCK;
            caption = "Queued";
            theme = &THEME_QUEUED;
            steps = 1;
        }
        if (pager_offline(p)) {
            item = SC_NO_SIGNAL;
            note = p->wifi_up ? "Offline - retrying" : "No Wi-Fi - reconnecting";
        } else if (p->mod_sending) {
            note = "Stopping & updating...";
            note_color = COLOR_ACCENT;
        } else if (p->mod_failed) {
            note = "Update failed - retry";
        } else {
            lv_snprintf(note_buf, sizeof note_buf, "OK: %s", pager_mod_label(p->mod_idx));
            note_color = COLOR_ACCENT;
        }
        hint = "UP/DN: edit  Hold OK: back";
        break;
    case PG_READY:
        lv_snprintf(title_buf, sizeof title_buf, "ORDER %s", p->order_id);
        chef = SC_CHEF_CHEER;
        item = SC_READY;
        caption = "READY! Pick it up";
        hint = "OK: done";
        theme = flash_phase ? &THEME_FLASH : &THEME_READY;
        fg = flash_phase ? COLOR_INK : COLOR_READY;
        dim = flash_phase ? COLOR_INK : COLOR_DIM;
        steps = 3;
        break;
    case PG_FAILED:
        lv_snprintf(title_buf, sizeof title_buf, "ORDER %s", p->order_id);
        chef = SC_CHEF_SAD;
        item = SC_DROPPED;
        caption = "Order failed";
        hint = "OK: home";
        theme = &THEME_FAILED;
        fg = COLOR_ALERT;
        break;
    }
    lv_obj_set_style_bg_color(s_scr, lv_color_hex(theme->top), 0);
    lv_obj_set_style_bg_grad_color(s_scr, lv_color_hex(theme->bottom), 0);
    lv_obj_set_style_text_color(s_caption, lv_color_hex(fg), 0);
    lv_obj_set_style_text_color(s_title, lv_color_hex(dim), 0);
    lv_obj_set_style_text_color(s_note, lv_color_hex(note_color), 0);
    lv_obj_set_style_text_color(s_hint, lv_color_hex(dim), 0);
    set_steps(steps, theme->accent);
    slot_play(&s_chef, chef, false);
    slot_play(&s_item, item, sprite_changed);
    set_text(s_title, title);
    set_text(s_caption, caption);
    set_text(s_note, note);
    set_text(s_hint, hint);
}

void pager_ui_show_error(const char *text)
{
    if (!s_scr) pager_ui_init();
    lv_obj_set_style_bg_color(s_scr, lv_color_hex(THEME_FAILED.top), 0);
    lv_obj_set_style_bg_grad_color(s_scr, lv_color_hex(THEME_FAILED.bottom), 0);
    set_steps(-1, 0);
    slot_play(&s_chef, SC_CHEF_SAD, false);
    slot_play(&s_item, PG_SCENE_COUNT, false);
    set_text(s_title, "SANDWICH PAGER");
    set_text(s_caption, "Startup failed");
    set_text(s_note, text);
    set_text(s_hint, "");
}
