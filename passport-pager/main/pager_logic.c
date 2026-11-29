#include "pager_logic.h"

#include <string.h>

static const struct {
    const char *id;
    const char *name;
} MENU[PG_MENU_COUNT] = {
    { "classic-burger", "Classic Burger" },
    { "tomato-burger", "Tomato Burger" },
    { "the-works", "The Works" },
    { "veggie", "Veggie" },
    { "plain-burger", "Plain Burger" },
};

static const struct {
    const char *label;
    const char *instruction;
} MODS[PG_MOD_COUNT] = {
    { "Swap Lettuce->Tomato", "Stop! Remove lettuce and add tomato instead" },
    { "Add Tomato", "Add tomato to the burger" },
    { "Remove Top Layer", "Remove the top layer from the burger" },
};

static int wrap_idx(int idx, int delta, int count)
{
    int r = (idx + delta) % count;
    return r < 0 ? r + count : r;
}

const char *pager_menu_item(int idx)
{
    return MENU[wrap_idx(idx, 0, PG_MENU_COUNT)].id;
}

const char *pager_menu_name(int idx)
{
    return MENU[wrap_idx(idx, 0, PG_MENU_COUNT)].name;
}

const char *pager_mod_label(int idx)
{
    return MODS[wrap_idx(idx, 0, PG_MOD_COUNT)].label;
}

const char *pager_mod_instruction(int idx)
{
    return MODS[wrap_idx(idx, 0, PG_MOD_COUNT)].instruction;
}

void pager_init(pager_t *p)
{
    memset(p, 0, sizeof *p);
    p->screen = PG_HOME;
}

bool pager_offline(const pager_t *p)
{
    return !p->wifi_up || p->misses >= PG_OFFLINE_MISSES;
}

// Leaving for HOME bumps the attempt so any in-flight POST/poll/modify reply is ignored.
static void go_home(pager_t *p, pg_actions_t *a)
{
    if (p->screen == PG_SENDING || p->screen == PG_WAITING) a->net = PG_NET_STOP;
    if (p->screen == PG_READY) a->buzz_stop = true;
    p->attempt++;
    p->screen = PG_HOME;
    p->order_id[0] = '\0';
    p->step[0] = '\0';
    p->misses = 0;
    p->mod_sending = false;
    p->mod_sent = false;
    p->mod_failed = false;
}

static bool is_current_order(const pager_t *p, const pg_event_t *ev)
{
    return p->screen == PG_WAITING && ev->attempt == p->attempt &&
           strcmp(ev->order_id, p->order_id) == 0;
}

static void handle_poll(pager_t *p, const pg_event_t *ev, pg_actions_t *a)
{
    if (!is_current_order(p, ev)) return;
    if (ev->kind == PG_EV_POLL_FAIL) {
        p->misses++;
        return;
    }
    p->misses = 0;
    if (ev->kind == PG_EV_POLL_NOT_FOUND || ev->status == PG_ST_INCOMPLETE) {
        p->screen = PG_FAILED;
        p->mod_sending = false;
        a->net = PG_NET_STOP;
        return;
    }
    p->status = ev->status;
    if (ev->step[0]) {
        memcpy(p->step, ev->step, PG_STEP_MAX);
        p->step[PG_STEP_MAX - 1] = '\0';
    }
    if (ev->status == PG_ST_READY) {
        p->screen = PG_READY;
        p->mod_sending = false;
        a->net = PG_NET_STOP;
        a->buzz_start = true;
    }
}

pg_actions_t pager_handle(pager_t *p, const pg_event_t *ev)
{
    pg_actions_t a = { .net = PG_NET_NONE };
    switch (ev->kind) {
    case PG_EV_WIFI_UP:
        p->wifi_up = true;
        break;
    case PG_EV_WIFI_DOWN:
        p->wifi_up = false;
        if (p->misses < PG_OFFLINE_MISSES) p->misses = PG_OFFLINE_MISSES;
        break;
    case PG_EV_UP_CLICK:
        if (p->screen == PG_HOME) {
            p->menu_idx = wrap_idx(p->menu_idx, -1, PG_MENU_COUNT);
            p->send_failed = false;
        } else if (p->screen == PG_WAITING && !p->mod_sending) {
            p->mod_idx = wrap_idx(p->mod_idx, -1, PG_MOD_COUNT);
            p->mod_failed = false;
        }
        break;
    case PG_EV_DOWN_CLICK:
        if (p->screen == PG_HOME) {
            p->menu_idx = wrap_idx(p->menu_idx, 1, PG_MENU_COUNT);
            p->send_failed = false;
        } else if (p->screen == PG_WAITING && !p->mod_sending) {
            p->mod_idx = wrap_idx(p->mod_idx, 1, PG_MOD_COUNT);
            p->mod_failed = false;
        }
        break;
    case PG_EV_OK_CLICK:
        if (p->screen == PG_HOME && p->wifi_up) {
            p->attempt++;
            p->screen = PG_SENDING;
            p->send_failed = false;
            a.net = PG_NET_POST;
        } else if (p->screen == PG_WAITING && p->wifi_up && !p->mod_sending) {
            p->mod_sending = true;
            p->mod_sent = false;
            p->mod_failed = false;
            a.net = PG_NET_MODIFY;
            a.chirp = true;
        } else if (p->screen == PG_READY || p->screen == PG_FAILED) {
            go_home(p, &a);
        }
        break;
    case PG_EV_OK_LONG:
        if (p->screen != PG_HOME) go_home(p, &a);
        break;
    case PG_EV_POST_OK:
        if (p->screen != PG_SENDING || ev->attempt != p->attempt) break;
        memcpy(p->order_id, ev->order_id, PG_ID_MAX);
        p->order_id[PG_ID_MAX - 1] = '\0';
        p->status = PG_ST_QUEUED;
        p->step[0] = '\0';
        p->misses = 0;
        p->mod_idx = 0;
        p->mod_sending = false;
        p->mod_sent = false;
        p->mod_failed = false;
        p->screen = PG_WAITING;
        a.net = PG_NET_TRACK;
        break;
    case PG_EV_POST_FAIL:
        if (p->screen != PG_SENDING || ev->attempt != p->attempt) break;
        p->screen = PG_HOME;
        p->send_failed = true;
        break;
    case PG_EV_MODIFY_OK:
        if (!is_current_order(p, ev)) break;
        p->mod_sending = false;
        p->mod_sent = true;
        p->mod_failed = false;
        break;
    case PG_EV_MODIFY_FAIL:
        if (!is_current_order(p, ev)) break;
        p->mod_sending = false;
        p->mod_failed = true;
        break;
    case PG_EV_POLL_STATUS:
    case PG_EV_POLL_NOT_FOUND:
    case PG_EV_POLL_FAIL:
        handle_poll(p, ev, &a);
        break;
    }
    return a;
}

static const char *skip_spaces(const char *s)
{
    while (*s == ' ' || *s == '\t' || *s == '\n' || *s == '\r') s++;
    return s;
}

// Scans a JSON string body (just after its opening quote). Returns the char after the closing
// quote, or NULL if unterminated; *escaped tells whether it held a backslash escape.
static const char *scan_string(const char *s, bool *escaped)
{
    *escaped = false;
    for (; *s; s++) {
        if (*s == '\\') {
            *escaped = true;
            if (!*++s) return NULL;
        } else if (*s == '"') {
            return s + 1;
        }
    }
    return NULL;
}

// Copies a string value (s points at its opening quote) into out.
static const char *copy_value(const char *s, char *out, size_t out_len, bool *ok)
{
    *ok = false;
    if (*s != '"') return NULL;
    bool escaped;
    const char *end = scan_string(s + 1, &escaped);
    if (!end) return NULL;
    size_t n = (size_t)(end - 1 - (s + 1));
    if (escaped || n == 0 || n >= out_len) return NULL;
    memcpy(out, s + 1, n);
    out[n] = '\0';
    *ok = true;
    return end;
}

bool pager_json_string(const char *json, const char *key, char *out, size_t out_len)
{
    const char *s = skip_spaces(json);
    if (*s != '{' || out_len == 0) return false;
    int depth = 0;
    bool want_key = false, found = false;
    while (*s) {
        char c = *s;
        if (c == '"') {
            bool escaped;
            const char *start = s + 1, *end = scan_string(start, &escaped);
            if (!end) return false;
            s = end;
            if (depth != 1 || !want_key) continue;
            want_key = false;
            s = skip_spaces(s);
            if (*s != ':') return false;
            size_t n = (size_t)(end - 1 - start);
            if (!found && !escaped && n == strlen(key) && memcmp(start, key, n) == 0) {
                s = copy_value(skip_spaces(s + 1), out, out_len, &found);
                if (!found) return false;
                continue;
            }
            s++;
            continue;
        }
        if (c == '{' || c == '[') {
            depth++;
            if (depth == 1) want_key = true;
        } else if (c == '}' || c == ']') {
            if (--depth == 0) return found && *skip_spaces(s + 1) == '\0';
        } else if (c == ',' && depth == 1) {
            want_key = true;
        }
        s++;
    }
    return false;  // unterminated object
}

bool pager_valid_id(const char *id)
{
    if (!id[0]) return false;
    for (const char *c = id; *c; c++) {
        bool ok = (*c >= 'A' && *c <= 'Z') || (*c >= 'a' && *c <= 'z') ||
                  (*c >= '0' && *c <= '9') || *c == '-' || *c == '_';
        if (!ok) return false;
    }
    return true;
}

bool pager_parse_status(const char *s, pg_status_t *out)
{
    static const struct { const char *name; pg_status_t st; } table[] = {
        { "queued", PG_ST_QUEUED }, { "making", PG_ST_MAKING },
        { "ready", PG_ST_READY }, { "incomplete", PG_ST_INCOMPLETE },
    };
    for (size_t i = 0; i < sizeof table / sizeof table[0]; i++) {
        if (strcmp(s, table[i].name) == 0) {
            *out = table[i].st;
            return true;
        }
    }
    return false;
}

bool pager_buf_append(char *buf, size_t cap, size_t *len, const char *data, size_t n)
{
    if (*len + n + 1 > cap) return false;
    memcpy(buf + *len, data, n);
    *len += n;
    buf[*len] = '\0';
    return true;
}
