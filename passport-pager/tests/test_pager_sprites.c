#include <assert.h>
#include <stdbool.h>
#include <stdio.h>

#include "pager_sprites.h"

#define LETTUCE 0xFF5BC45Bu
#define TOMATO 0xFFE8453Cu
#define PATTY 0xFFB5523Bu
#define BREAD 0xFFE0A24Au
#define ARM_METAL 0xFFA9B4C0u

static int count_color(const uint32_t *px, uint32_t argb)
{
    int n = 0;
    for (int i = 0; i < PG_SPRITE_PIXELS; i++) n += px[i] == argb;
    return n;
}

static void test_every_sprite_renders(void)
{
    uint32_t px[PG_SPRITE_PIXELS];
    for (int id = 0; id < PG_SPRITE_COUNT; id++) {
        if (!pager_sprite_render((pg_sprite_id_t)id, px)) {
            fprintf(stderr, "sprite %d is malformed\n", id);
            assert(0);
        }
        int opaque = 0;
        for (int i = 0; i < PG_SPRITE_PIXELS; i++) opaque += (px[i] >> 24) == 0xFF;
        assert(opaque > 0);  // no blank sprites
    }
}

static void test_transparent_and_opaque_pixels(void)
{
    uint32_t px[PG_SPRITE_PIXELS];
    assert(pager_sprite_render(SPR_CHEF, px));
    assert(px[0] == 0);                      // top-left corner is '.'
    assert((px[6 * 16 + 5] >> 24) == 0xFF);  // an eye pixel is opaque
}

static void test_unknown_id_rejected(void)
{
    uint32_t px[PG_SPRITE_PIXELS];
    assert(!pager_sprite_render(PG_SPRITE_COUNT, px));
    pg_frame_t bad = { 1, { { PG_SPRITE_COUNT, 0 } } };
    assert(!pager_frame_render(&bad, px));
    uint8_t n = 9;
    assert(pager_scene(PG_SCENE_COUNT, &n) == NULL);
}

static void test_every_scene_renders(void)
{
    uint32_t px[PG_SPRITE_PIXELS];
    for (int s = 0; s < PG_SCENE_COUNT; s++) {
        uint8_t n = 0;
        const pg_frame_t *f = pager_scene((pg_scene_t)s, &n);
        assert(f && n > 0);
        for (int i = 0; i < n; i++) {
            if (!pager_frame_render(&f[i], px)) {
                fprintf(stderr, "scene %d frame %d is malformed\n", s, i);
                assert(0);
            }
        }
    }
}

static void test_shift_clips_inside_the_tile(void)
{
    uint32_t px[PG_SPRITE_PIXELS];
    pg_frame_t gone = { 2, { { SPR_ARM, -16 }, { SPR_PLATE, 16 } } };
    assert(pager_frame_render(&gone, px));
    for (int i = 0; i < PG_SPRITE_PIXELS; i++) assert(px[i] == 0);
    pg_frame_t up = { 1, { { SPR_ARM, -15 } } };  // only the arm's last row is left, at row 0
    assert(pager_frame_render(&up, px));
    for (int i = PG_SPRITE_W; i < PG_SPRITE_PIXELS; i++) assert(px[i] == 0);
}

static void final_frame(const char *item, uint32_t *px)
{
    uint8_t n;
    pager_sprites_set_item(item);
    const pg_frame_t *f = pager_scene(SC_SANDWICH, &n);
    assert(n == 1 && pager_frame_render(&f[0], px));
}

static void test_menu_items_show_their_layers(void)
{
    uint32_t px[PG_SPRITE_PIXELS];
    assert(pager_sprites_set_item("classic-burger"));
    final_frame("classic-burger", px);
    assert(count_color(px, PATTY) > 0 && count_color(px, LETTUCE) > 0);
    assert(count_color(px, TOMATO) == 0);
    assert(pager_sprites_set_item("tomato-burger"));
    final_frame("tomato-burger", px);
    assert(count_color(px, PATTY) > 0 && count_color(px, TOMATO) > 0);
    assert(count_color(px, LETTUCE) == 0);
    assert(pager_sprites_set_item("the-works"));
    final_frame("the-works", px);
    assert(count_color(px, PATTY) > 0 && count_color(px, LETTUCE) > 0 && count_color(px, TOMATO) > 0);
    final_frame("plain-burger", px);
    assert(count_color(px, PATTY) > 0 && count_color(px, LETTUCE) == 0 && count_color(px, TOMATO) == 0);
    final_frame("veggie", px);
    assert(count_color(px, PATTY) == 0 && count_color(px, LETTUCE) > 0 && count_color(px, TOMATO) > 0);
    assert(!pager_sprites_set_item("cheese-toastie"));  // old menu: falls back to classic art
    final_frame("cheese-toastie", px);
    assert(count_color(px, PATTY) > 0 && count_color(px, LETTUCE) > 0);
}

// Every row from the top of the stack down to the plate has food in the centre column.
static void assert_no_gaps(const uint32_t *px)
{
    int top = 0;
    while (top < 12 && px[top * PG_SPRITE_W + 8] == 0) top++;
    assert(top < 12);
    for (int y = top; y < 12; y++) assert(px[y * PG_SPRITE_W + 8] != 0);
}

static void test_layers_stack_without_gaps(void)
{
    const char *items[] = { "classic-burger", "tomato-burger", "the-works", "veggie", "plain-burger" };
    uint32_t px[PG_SPRITE_PIXELS];
    for (size_t i = 0; i < sizeof items / sizeof items[0]; i++) {
        final_frame(items[i], px);
        assert_no_gaps(px);
    }
}

static void test_ready_shows_the_burger(void)
{
    uint8_t n;
    uint32_t px[PG_SPRITE_PIXELS];
    pager_sprites_set_item("the-works");
    const pg_frame_t *f = pager_scene(SC_READY, &n);
    assert(n == 2);
    for (int i = 0; i < n; i++) {
        assert(pager_frame_render(&f[i], px));
        assert(count_color(px, PATTY) > 0 && count_color(px, LETTUCE) > 0 && count_color(px, TOMATO) > 0);
    }
}

static void test_arm_builds_every_item(void)
{
    const struct { const char *item; int layers; bool patty, lettuce, tomato; } items[] = {
        { "classic-burger", 4, true, true, false },
        { "tomato-burger", 4, true, false, true },
        { "the-works", 5, true, true, true },
        { "veggie", 4, false, true, true },
        { "plain-burger", 3, true, false, false },
    };
    uint32_t px[PG_SPRITE_PIXELS];
    for (size_t k = 0; k < sizeof items / sizeof items[0]; k++) {
        uint8_t n;
        pager_sprites_set_item(items[k].item);
        const pg_frame_t *f = pager_scene(SC_BUILD, &n);
        assert(n == 1 + 3 * items[k].layers + 2);  // park, 3 moves per layer, rest
        assert(pager_frame_render(&f[0], px));
        assert(count_color(px, BREAD) == 0);  // starts on an empty plate
        for (int i = 0; i < n; i++) {
            assert(pager_frame_render(&f[i], px));
            assert(count_color(px, ARM_METAL) > 0);  // the arm is on screen in every frame
        }
        assert(pager_frame_render(&f[n - 1], px));  // ends with the finished burger
        assert(count_color(px, BREAD) > 0);
        assert((count_color(px, PATTY) > 0) == items[k].patty);
        assert((count_color(px, LETTUCE) > 0) == items[k].lettuce);
        assert((count_color(px, TOMATO) > 0) == items[k].tomato);
        f = pager_scene(SC_READY, &n);
        for (int i = 0; i < n; i++) {
            assert(pager_frame_render(&f[i], px));
            assert((count_color(px, PATTY) > 0) == items[k].patty);
            assert((count_color(px, LETTUCE) > 0) == items[k].lettuce);
            assert((count_color(px, TOMATO) > 0) == items[k].tomato);
        }
    }
}

int main(void)
{
    test_every_sprite_renders();
    test_transparent_and_opaque_pixels();
    test_unknown_id_rejected();
    test_every_scene_renders();
    test_shift_clips_inside_the_tile();
    test_menu_items_show_their_layers();
    test_layers_stack_without_gaps();
    test_ready_shows_the_burger();
    test_arm_builds_every_item();
    puts("pager_sprites: PASS");
    return 0;
}
