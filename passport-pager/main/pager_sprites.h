// 16x16 pixel-art sprites and the animations built from them, stored as text rows (one char per
// pixel). Pure C (no ESP-IDF / LVGL) so the art and animations are checked by host tests.
#pragma once

#include <stdbool.h>
#include <stdint.h>

#define PG_SPRITE_W 16
#define PG_SPRITE_PIXELS (PG_SPRITE_W * PG_SPRITE_W)
#define PG_FRAME_PARTS 8

typedef enum {
    SPR_CHEF, SPR_CHEF_BLINK, SPR_CHEF_WAVE, SPR_CHEF_COOK, SPR_CHEF_TAP, SPR_CHEF_CHEER,
    SPR_CHEF_SAD, SPR_CHEF_SAD_TEAR,
    // Burger layers, each drawn with its bottom row on row 11, just above the plate.
    SPR_PLATE, SPR_BUN_BOTTOM, SPR_PATTY, SPR_LETTUCE, SPR_TOMATO, SPR_BUN_TOP,
    SPR_ARM,  // gantry arm; its gripper bar is on row 13, claws on rows 14-15
    SPR_SPARKLE_A, SPR_SPARKLE_B, SPR_CLOCK_A, SPR_CLOCK_B, SPR_WIFI1, SPR_WIFI2, SPR_WIFI3,
    SPR_DROPPED,
    PG_SPRITE_COUNT,
} pg_sprite_id_t;

// One frame = sprites drawn in order, each shifted dy rows (negative = up), clipped to 16x16.
typedef struct {
    uint8_t id;
    int8_t dy;
} pg_part_t;

typedef struct {
    uint8_t count;
    pg_part_t parts[PG_FRAME_PARTS];
} pg_frame_t;

typedef enum {
    SC_CHEF_IDLE, SC_CHEF_WAVE, SC_CHEF_TAP, SC_CHEF_COOK, SC_CHEF_CHEER, SC_CHEF_SAD,
    SC_SANDWICH, SC_SIGNAL, SC_NO_SIGNAL, SC_CLOCK, SC_BUILD, SC_READY, SC_DROPPED,
    PG_SCENE_COUNT,
} pg_scene_t;

// Writes the sprite as ARGB8888 pixels (0xAARRGGBB; '.' is fully transparent).
// Returns false for an unknown id, a row that is not 16 chars, or a char not in the palette.
bool pager_sprite_render(pg_sprite_id_t id, uint32_t out[PG_SPRITE_PIXELS]);
// Clears out, then draws the frame's parts. Returns false if any part fails to render.
bool pager_frame_render(const pg_frame_t *f, uint32_t out[PG_SPRITE_PIXELS]);
// Picks the layers SC_BUILD, SC_SANDWICH and SC_READY show, from a backend menu id
// ("classic-burger", "tomato-burger", "the-works", "veggie", "plain-burger").
// Unknown ids show the classic burger and return false.
bool pager_sprites_set_item(const char *item);
// Frames of an animation, played one per tick and looped. NULL for an unknown scene.
const pg_frame_t *pager_scene(pg_scene_t scene, uint8_t *count);
