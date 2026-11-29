// Host tests for the pager state machine. Build: tests/run_host_tests.sh
#undef NDEBUG
#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "pager_logic.h"

static pg_event_t ev(pg_event_kind_t kind) {
    pg_event_t e = { .kind = kind };
    return e;
}

static pg_event_t post_ok(uint32_t attempt, const char *id) {
    pg_event_t e = { .kind = PG_EV_POST_OK, .attempt = attempt };
    strcpy(e.order_id, id);
    return e;
}

static pg_event_t poll(pg_event_kind_t kind, uint32_t attempt, const char *id, pg_status_t st) {
    pg_event_t e = { .kind = kind, .attempt = attempt, .status = st };
    strcpy(e.order_id, id);
    return e;
}

static pg_actions_t send(pager_t *p, pg_event_t e) { return pager_handle(p, &e); }

// HOME with Wi-Fi up, then OK -> SENDING, POST_OK "A7" -> WAITING.
static void to_waiting(pager_t *p) {
    pager_init(p);
    send(p, ev(PG_EV_WIFI_UP));
    send(p, ev(PG_EV_OK_CLICK));
    send(p, post_ok(p->attempt, "A7"));
    assert(p->screen == PG_WAITING);
}

static void test_order_flow(void) {
    pager_t p;
    pager_init(&p);
    assert(p.screen == PG_HOME && !p.wifi_up);
    send(&p, ev(PG_EV_WIFI_UP));
    pg_actions_t a = send(&p, ev(PG_EV_OK_CLICK));
    assert(p.screen == PG_SENDING && a.net == PG_NET_POST);
    a = send(&p, post_ok(p.attempt, "A7"));
    assert(p.screen == PG_WAITING && a.net == PG_NET_TRACK && strcmp(p.order_id, "A7") == 0);
    a = send(&p, poll(PG_EV_POLL_STATUS, p.attempt, "A7", PG_ST_MAKING));
    assert(p.screen == PG_WAITING && p.status == PG_ST_MAKING && !a.buzz_start);
    a = send(&p, poll(PG_EV_POLL_STATUS, p.attempt, "A7", PG_ST_READY));
    assert(p.screen == PG_READY && a.buzz_start && a.net == PG_NET_STOP);
    a = send(&p, ev(PG_EV_OK_CLICK));
    assert(p.screen == PG_HOME && a.buzz_stop && p.order_id[0] == '\0');
}

static void test_ok_ignored_until_wifi(void) {
    pager_t p;
    pager_init(&p);
    pg_actions_t a = send(&p, ev(PG_EV_OK_CLICK));
    assert(p.screen == PG_HOME && a.net == PG_NET_NONE);
}

static void test_back_while_joining_then_wifi_up(void) {
    pager_t p;
    pager_init(&p);
    pg_actions_t a = send(&p, ev(PG_EV_OK_LONG));
    assert(p.screen == PG_HOME && a.net == PG_NET_NONE && !a.buzz_stop);
    send(&p, ev(PG_EV_WIFI_UP));
    a = send(&p, ev(PG_EV_OK_CLICK));
    assert(p.screen == PG_SENDING && a.net == PG_NET_POST);
}

static void test_ready_twice_buzzes_once(void) {
    pager_t p;
    to_waiting(&p);
    uint32_t at = p.attempt;
    pg_actions_t a = send(&p, poll(PG_EV_POLL_STATUS, at, "A7", PG_ST_READY));
    assert(a.buzz_start);
    a = send(&p, poll(PG_EV_POLL_STATUS, at, "A7", PG_ST_READY));
    assert(!a.buzz_start && p.screen == PG_READY);
}

static void test_late_post_after_back_and_new_order(void) {
    pager_t p;
    pager_init(&p);
    send(&p, ev(PG_EV_WIFI_UP));
    send(&p, ev(PG_EV_OK_CLICK));
    uint32_t old = p.attempt;
    pg_actions_t a = send(&p, ev(PG_EV_OK_LONG));
    assert(p.screen == PG_HOME && a.net == PG_NET_STOP);
    send(&p, ev(PG_EV_OK_CLICK));
    assert(p.screen == PG_SENDING && p.attempt != old);
    send(&p, post_ok(old, "OLD1"));
    assert(p.screen == PG_SENDING);
    pg_event_t fail = { .kind = PG_EV_POST_FAIL, .attempt = old };
    send(&p, fail);
    assert(p.screen == PG_SENDING && !p.send_failed);
    send(&p, post_ok(p.attempt, "NEW1"));
    assert(p.screen == PG_WAITING && strcmp(p.order_id, "NEW1") == 0);
}

static void test_late_reply_while_home(void) {
    pager_t p;
    to_waiting(&p);
    uint32_t old = p.attempt;
    send(&p, ev(PG_EV_OK_LONG));
    pg_actions_t a = send(&p, poll(PG_EV_POLL_STATUS, old, "A7", PG_ST_READY));
    assert(p.screen == PG_HOME && !a.buzz_start);
    send(&p, post_ok(old, "A8"));
    assert(p.screen == PG_HOME);
}

static void test_stale_order_id_ignored(void) {
    pager_t p;
    to_waiting(&p);
    pg_actions_t a = send(&p, poll(PG_EV_POLL_STATUS, p.attempt, "ZZ", PG_ST_READY));
    assert(p.screen == PG_WAITING && !a.buzz_start);
}

static void test_poll_not_found_fails(void) {
    pager_t p;
    to_waiting(&p);
    pg_actions_t a = send(&p, poll(PG_EV_POLL_NOT_FOUND, p.attempt, "A7", PG_ST_QUEUED));
    assert(p.screen == PG_FAILED && a.net == PG_NET_STOP && !a.buzz_start);
    send(&p, ev(PG_EV_OK_CLICK));
    assert(p.screen == PG_HOME);
}

static void test_incomplete_fails(void) {
    pager_t p;
    to_waiting(&p);
    pg_actions_t a = send(&p, poll(PG_EV_POLL_STATUS, p.attempt, "A7", PG_ST_INCOMPLETE));
    assert(p.screen == PG_FAILED && a.net == PG_NET_STOP && !a.buzz_start);
}

static void test_offline_after_three_misses(void) {
    pager_t p;
    to_waiting(&p);
    send(&p, poll(PG_EV_POLL_FAIL, p.attempt, "A7", PG_ST_QUEUED));
    send(&p, poll(PG_EV_POLL_FAIL, p.attempt, "A7", PG_ST_QUEUED));
    assert(!pager_offline(&p));
    send(&p, poll(PG_EV_POLL_FAIL, p.attempt, "A7", PG_ST_QUEUED));
    assert(pager_offline(&p) && p.screen == PG_WAITING);
}

static void test_wifi_down_keeps_offline(void) {
    pager_t p;
    to_waiting(&p);
    send(&p, ev(PG_EV_WIFI_DOWN));
    assert(pager_offline(&p));
    send(&p, ev(PG_EV_WIFI_UP));
    assert(pager_offline(&p));
    send(&p, poll(PG_EV_POLL_STATUS, p.attempt, "A7", PG_ST_MAKING));
    assert(!pager_offline(&p) && p.screen == PG_WAITING);
}

static void test_offline_then_recover_buzzes_once(void) {
    pager_t p;
    to_waiting(&p);
    for (int i = 0; i < 5; i++) send(&p, poll(PG_EV_POLL_FAIL, p.attempt, "A7", PG_ST_QUEUED));
    assert(pager_offline(&p));
    pg_actions_t a = send(&p, poll(PG_EV_POLL_STATUS, p.attempt, "A7", PG_ST_READY));
    assert(!pager_offline(&p) && a.buzz_start && p.screen == PG_READY);
    a = send(&p, poll(PG_EV_POLL_STATUS, p.attempt, "A7", PG_ST_READY));
    assert(!a.buzz_start);
}

static void test_post_fail_returns_home(void) {
    pager_t p;
    pager_init(&p);
    send(&p, ev(PG_EV_WIFI_UP));
    send(&p, ev(PG_EV_OK_CLICK));
    pg_event_t fail = { .kind = PG_EV_POST_FAIL, .attempt = p.attempt };
    send(&p, fail);
    assert(p.screen == PG_HOME && p.send_failed);
    send(&p, ev(PG_EV_OK_CLICK));
    assert(p.screen == PG_SENDING && !p.send_failed);
}

static void test_back_from_ready_stops_buzz(void) {
    pager_t p;
    to_waiting(&p);
    send(&p, poll(PG_EV_POLL_STATUS, p.attempt, "A7", PG_ST_READY));
    pg_actions_t a = send(&p, ev(PG_EV_OK_LONG));
    assert(p.screen == PG_HOME && a.buzz_stop && a.net == PG_NET_NONE);
}

static void test_json_string(void) {
    char out[PG_ID_MAX];
    assert(pager_json_string("{\"id\": \"A7\"}", "id", out, sizeof out) && strcmp(out, "A7") == 0);
    assert(pager_json_string("{\"status\":\"making\",\"step\":\"x\"}", "step", out, sizeof out));
    assert(strcmp(out, "x") == 0);
    assert(!pager_json_string("{\"other\": \"A7\"}", "id", out, sizeof out));
    assert(!pager_json_string("{\"id\": 7}", "id", out, sizeof out));
    assert(!pager_json_string("{\"id\": \"\"}", "id", out, sizeof out));
    assert(!pager_json_string("{\"id\": \"A\\\"7\"}", "id", out, sizeof out));
    assert(!pager_json_string("{\"id\": \"A7", "id", out, sizeof out));
    assert(pager_json_string("{\"id\": \"123456789012345\"}", "id", out, sizeof out));
    assert(!pager_json_string("{\"id\": \"1234567890123456\"}", "id", out, sizeof out));
    // "id" must match a whole key, not the tail of "order_id".
    assert(!pager_json_string("{\"order_id\": \"A7\"}", "id", out, sizeof out));
}

static void test_parse_status_unknown(void) {
    pg_status_t st;
    assert(pager_parse_status("queued", &st) && st == PG_ST_QUEUED);
    assert(pager_parse_status("making", &st) && st == PG_ST_MAKING);
    assert(pager_parse_status("ready", &st) && st == PG_ST_READY);
    assert(pager_parse_status("incomplete", &st) && st == PG_ST_INCOMPLETE);
    assert(!pager_parse_status("cooking", &st));
}

static void test_buf_append_split_and_overflow(void) {
    char buf[8];
    size_t len = 0;
    buf[0] = '\0';
    assert(pager_buf_append(buf, sizeof buf, &len, "{\"a", 3));
    assert(pager_buf_append(buf, sizeof buf, &len, "\":1}", 4));
    assert(len == 7 && strcmp(buf, "{\"a\":1}") == 0);
    assert(!pager_buf_append(buf, sizeof buf, &len, "x", 1));
    assert(len == 7 && strcmp(buf, "{\"a\":1}") == 0);
}

static void test_json_top_level_only(void) {
    char out[PG_ID_MAX];
    assert(pager_json_string("{\"previous\":{\"status\":\"ready\"},\"status\":\"making\"}",
                             "status", out, sizeof out));
    assert(strcmp(out, "making") == 0);
    assert(!pager_json_string("{\"step\":\"\\\"status\\\": x\",\"other\":\"y\"}", "status", out,
                              sizeof out));
    assert(!pager_json_string("{\"step\":\"status\"}", "status", out, sizeof out));
    assert(!pager_json_string("{\"status\":\"ready\"", "status", out, sizeof out));
    assert(!pager_json_string("[\"status\"]", "status", out, sizeof out));
}

static void test_valid_order_id(void) {
    assert(pager_valid_id("A7"));
    assert(pager_valid_id("QX-12_b"));
    assert(!pager_valid_id("A#7"));
    assert(!pager_valid_id("A/7"));
    assert(!pager_valid_id("A 7"));
    assert(!pager_valid_id(""));
}

static void test_menu_cycle_and_mid_build_modify(void) {
    pager_t p;
    pager_init(&p);
    assert(strcmp(pager_menu_item(p.menu_idx), "classic-burger") == 0);
    send(&p, ev(PG_EV_DOWN_CLICK));
    assert(strcmp(pager_menu_item(p.menu_idx), "tomato-burger") == 0);
    send(&p, ev(PG_EV_DOWN_CLICK));
    assert(strcmp(pager_menu_item(p.menu_idx), "the-works") == 0);
    send(&p, ev(PG_EV_UP_CLICK));
    assert(strcmp(pager_menu_item(p.menu_idx), "tomato-burger") == 0);
    send(&p, ev(PG_EV_UP_CLICK));
    send(&p, ev(PG_EV_UP_CLICK));
    assert(strcmp(pager_menu_item(p.menu_idx), "plain-burger") == 0);  // wraps cleanly

    to_waiting(&p);
    pg_event_t step_ev = poll(PG_EV_POLL_STATUS, p.attempt, "A7", PG_ST_MAKING);
    strcpy(step_ev.step, "Picking lettuce (A)");
    send(&p, step_ev);
    assert(strcmp(p.step, "Picking lettuce (A)") == 0);

    // Cycle modify preset and send interrupt on OK.
    assert(p.mod_idx == 0);
    send(&p, ev(PG_EV_DOWN_CLICK));
    assert(p.mod_idx == 1);
    send(&p, ev(PG_EV_UP_CLICK));
    assert(p.mod_idx == 0);
    pg_actions_t a = send(&p, ev(PG_EV_OK_CLICK));
    assert(a.net == PG_NET_MODIFY && a.chirp && p.mod_sending);

    // Second click while already sending is ignored.
    a = send(&p, ev(PG_EV_OK_CLICK));
    assert(a.net == PG_NET_NONE);

    pg_event_t ok = { .kind = PG_EV_MODIFY_OK, .attempt = p.attempt };
    strcpy(ok.order_id, "A7");
    send(&p, ok);
    assert(!p.mod_sending && p.mod_sent && !p.mod_failed);

    // Another modify fails cleanly and allows retry.
    a = send(&p, ev(PG_EV_OK_CLICK));
    assert(a.net == PG_NET_MODIFY && p.mod_sending);
    pg_event_t fail = { .kind = PG_EV_MODIFY_FAIL, .attempt = p.attempt };
    strcpy(fail.order_id, "A7");
    send(&p, fail);
    assert(!p.mod_sending && p.mod_failed);
}

int main(void) {
    test_order_flow();
    test_menu_cycle_and_mid_build_modify();
    test_ok_ignored_until_wifi();
    test_back_while_joining_then_wifi_up();
    test_ready_twice_buzzes_once();
    test_late_post_after_back_and_new_order();
    test_late_reply_while_home();
    test_stale_order_id_ignored();
    test_poll_not_found_fails();
    test_incomplete_fails();
    test_offline_after_three_misses();
    test_wifi_down_keeps_offline();
    test_offline_then_recover_buzzes_once();
    test_post_fail_returns_home();
    test_back_from_ready_stops_buzz();
    test_json_string();
    test_parse_status_unknown();
    test_buf_append_split_and_overflow();
    test_json_top_level_only();
    test_valid_order_id();
    puts("pager_logic: PASS");
    return 0;
}
