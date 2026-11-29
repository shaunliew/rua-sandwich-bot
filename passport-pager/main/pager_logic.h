// Pager state machine: menu selection, live mid-build modifications, polling and buzzing.
// Pure C (no ESP-IDF / LVGL) so it runs in host tests.
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define PG_ID_MAX 16          /* order id: 1-15 chars + NUL */
#define PG_STEP_MAX 40        /* live backend step text */
#define PG_OFFLINE_MISSES 3   /* failed polls in a row before "offline" */
#define PG_MENU_COUNT 5       /* 5 burger presets selectable on HOME */
#define PG_MOD_COUNT 3        /* 3 quick mid-build interrupts selectable on WAITING */

typedef enum { PG_HOME, PG_SENDING, PG_WAITING, PG_READY, PG_FAILED } pg_screen_t;
typedef enum { PG_ST_QUEUED, PG_ST_MAKING, PG_ST_READY, PG_ST_INCOMPLETE } pg_status_t;
typedef enum {
    PG_EV_WIFI_UP, PG_EV_WIFI_DOWN,
    PG_EV_UP_CLICK, PG_EV_DOWN_CLICK, PG_EV_OK_CLICK, PG_EV_OK_LONG,
    PG_EV_POST_OK, PG_EV_POST_FAIL,
    PG_EV_MODIFY_OK, PG_EV_MODIFY_FAIL,
    PG_EV_POLL_STATUS, PG_EV_POLL_NOT_FOUND, PG_EV_POLL_FAIL,
} pg_event_kind_t;

typedef struct {
    pg_event_kind_t kind;
    uint32_t attempt;
    char order_id[PG_ID_MAX];
    pg_status_t status;
    char step[PG_STEP_MAX];
} pg_event_t;

typedef struct {
    pg_screen_t screen;
    uint32_t attempt;
    char order_id[PG_ID_MAX];
    pg_status_t status;
    char step[PG_STEP_MAX];
    int menu_idx;
    int mod_idx;
    int misses;
    bool wifi_up;
    bool send_failed;
    bool mod_sending;
    bool mod_sent;
    bool mod_failed;
} pager_t;

typedef enum { PG_NET_NONE, PG_NET_POST, PG_NET_TRACK, PG_NET_MODIFY, PG_NET_STOP } pg_net_cmd_t;

typedef struct {
    pg_net_cmd_t net;
    bool buzz_start;
    bool buzz_stop;
    bool chirp;
} pg_actions_t;

void pager_init(pager_t *p);
pg_actions_t pager_handle(pager_t *p, const pg_event_t *ev);
bool pager_offline(const pager_t *p);

const char *pager_menu_item(int idx);
const char *pager_menu_name(int idx);
const char *pager_mod_label(int idx);
const char *pager_mod_instruction(int idx);

// Copies the string value of top-level "key" from a complete JSON object. Rejects missing keys,
// non-string or empty values, escapes, malformed JSON and values that do not fit (no truncation).
bool pager_json_string(const char *json, const char *key, char *out, size_t out_len);
// Order ids are used in a URL path: only A-Z, a-z, 0-9, "-" and "_" are accepted.
bool pager_valid_id(const char *id);
bool pager_parse_status(const char *s, pg_status_t *out);
// Appends n bytes, keeping buf NUL-terminated. Returns false (buf unchanged) on overflow.
bool pager_buf_append(char *buf, size_t cap, size_t *len, const char *data, size_t n);
