# Passport Pager Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Passport firmware that orders one sandwich on OK, polls the order, and buzzes (beep + flashing screen) when it is ready.

**Architecture:** Standalone ESP-IDF project in `passport-pager/` reusing the FoloToy BSP. All decisions live in one pure-C state machine (`pager_logic.c`, host-tested). The **app task** is the only owner of `pager_t` and the only code that touches LVGL (it also drives the screen flashing). The **net task** owns Wi-Fi/mDNS/HTTP and works only on copied commands. The **buzz task** only plays beeps.

**Tech Stack:** ESP-IDF 5.5.3, LVGL 9 via the BSP, `esp_http_client`, `espressif/mdns` 1.8.x, plain C11 host tests, Python 3 stdlib mock server.

**Spec:** `passport-pager/docs/2026-11-26-pager-design.md`

## Global Constraints

- Target ESP32-C3, 8 MB flash, ESP-IDF 5.5.3; partition table copied unchanged.
- Copy from `../ai-passport` (commit `c1edee1`) only: top `CMakeLists.txt`, `sdkconfig.defaults`, `partitions.csv`, `dependencies.lock`, `components/bsp/`, `tools/verify_firmware.py` (rename both image names: app `passport-pager.bin`, merged `passport-pager-full.bin`), `LICENSE` (as `passport-pager/LICENSE-FoloToy`). Not `main/`, not `managed_components/` (downloaded at configure).
- Project name in top `CMakeLists.txt`: `passport-pager`.
- `main/pager_config.h` is git-ignored; `main/pager_config.example.h` is committed with `PAGER_WIFI_SSID`, `PAGER_WIFI_PASSWORD`, `PAGER_SERVER_HOST` (mDNS name without `.local`), `PAGER_SERVER_FALLBACK_IP`, `PAGER_SERVER_PORT` (8000), `PAGER_ITEM` (`"cheese-toastie"`).
- `passport-pager/.gitignore`: `main/pager_config.h`, `build/`, `sdkconfig`, `sdkconfig.old`, `managed_components/`, `*.bin`, `*.elf`, `*.map`. Before every commit, `git diff --cached --name-only` must show only intended `passport-pager/` paths and no config or binaries.
- Poll every 2000 ms; offline after 3 failed polls in a row or Wi-Fi down; HTTP timeout 3000 ms; response body cap 256 bytes; order id 1-15 chars (longer = invalid, never truncated).
- Wi-Fi uses `WIFI_STORAGE_RAM`; the app stores nothing in NVS, so a merged flash losing NVS is harmless.
- ASCII UI text only (Montserrat 14/20; enabling Montserrat 28 in `sdkconfig.defaults` is allowed).
- Stage only `passport-pager/`. Never push without Shaun's OK. Never flash without Shaun's OK.

## Review Focus

1. Back during SENDING, then a new order, then the old POST reply arrives: ignored by attempt number (Task 2 `test_late_post_after_back_and_new_order`).
2. Backend restarted mid-order (404 on poll): "Order failed", no buzz (Task 2 `test_poll_not_found_fails`; Task 5 restart check).
3. Wi-Fi drops while WAITING: offline stays until Wi-Fi is back *and* a poll succeeds; still buzzes once (Task 2 `test_wifi_down_keeps_offline`, `test_offline_then_recover_buzzes_once`).
4. `ready` on every poll: buzz starts once (Task 2 `test_ready_twice_buzzes_once`).
5. mDNS fails on the hotspot: fallback IP used (Task 5, forced by a wrong host name).

---

### Task 1: Project scaffold that builds and boots

**Files:**
- Create (copies): `passport-pager/CMakeLists.txt`, `sdkconfig.defaults`, `partitions.csv`, `dependencies.lock`, `components/bsp/**`, `tools/verify_firmware.py`, `LICENSE-FoloToy`
- Create: `main/CMakeLists.txt`, `main/idf_component.yml` (`espressif/mdns: "~1.8.2"`), `main/main.c`, `main/pager_config.example.h`, `.gitignore`, `README.md` (build, config, flash, mock, and "the .bin contains the Wi-Fi password: do not share it")

- [ ] Step 1: Copy files. `main.c` follows the reference init order and checks: `bsp_i2c_init`, `bsp_display_init` + `bsp_lvgl_init` (on failure log and stop), `bsp_display_backlight(100)`, `bsp_audio_init` (failure logged, pager still runs silently), shows one label "pager boot".
- [ ] Step 2: `main/CMakeLists.txt` stops configure with `message(FATAL_ERROR "copy main/pager_config.example.h to main/pager_config.h")` when the file is missing.
- [ ] Step 3: In `passport-pager/`: `idf.py set-target esp32c3 && idf.py build && idf.py merge-bin -o build/passport-pager-full.bin && python3 tools/verify_firmware.py build`. Expected: all succeed, verifier prints PASS.
- [ ] Step 4: Commit `passport-pager/` (including the regenerated `dependencies.lock`); check staged list first.

### Task 2: Pager state machine + host tests

**Files:**
- Create: `main/pager_logic.h`, `main/pager_logic.c` (no ESP-IDF/LVGL includes)
- Test: `tests/test_pager_logic.c`, `tests/run_host_tests.sh`

**Interfaces (Produces):**
```c
#define PG_ID_MAX 16   /* 15 chars + NUL */
typedef enum { PG_HOME, PG_SENDING, PG_WAITING, PG_READY, PG_FAILED } pg_screen_t;
typedef enum { PG_ST_QUEUED, PG_ST_MAKING, PG_ST_READY, PG_ST_INCOMPLETE } pg_status_t;
typedef enum { PG_EV_WIFI_UP, PG_EV_WIFI_DOWN, PG_EV_OK_CLICK, PG_EV_OK_LONG,
               PG_EV_POST_OK, PG_EV_POST_FAIL, PG_EV_POLL_STATUS, PG_EV_POLL_NOT_FOUND,
               PG_EV_POLL_FAIL } pg_event_kind_t;
typedef struct { pg_event_kind_t kind; uint32_t attempt; char order_id[PG_ID_MAX];
                 pg_status_t status; } pg_event_t;
typedef struct { pg_screen_t screen; uint32_t attempt; char order_id[PG_ID_MAX];
                 pg_status_t status; int misses; bool wifi_up; bool send_failed; } pager_t;
typedef enum { PG_NET_NONE, PG_NET_POST, PG_NET_TRACK, PG_NET_STOP } pg_net_cmd_t;
typedef struct { pg_net_cmd_t net; bool buzz_start; bool buzz_stop; } pg_actions_t;
void pager_init(pager_t *p);                         /* HOME, wifi_up=false, attempt=0 */
pg_actions_t pager_handle(pager_t *p, const pg_event_t *ev);
bool pager_offline(const pager_t *p);                /* !wifi_up || misses >= 3 */
bool pager_json_string(const char *json, const char *key, char *out, size_t out_len);
bool pager_parse_status(const char *s, pg_status_t *out);
bool pager_buf_append(char *buf, size_t cap, size_t *len, const char *data, size_t n);
```
Rules:
- There is no separate joining screen: HOME shows "Joining Wi-Fi..." while `!wifi_up`, and OK_CLICK in HOME is ignored until `wifi_up`. So Back works everywhere.
- OK_CLICK in HOME (wifi up): `attempt++`, SENDING, `net = PG_NET_POST`, clear `send_failed`.
- POST_OK/POST_FAIL count only if `screen == SENDING && ev->attempt == p->attempt`. POST_OK -> WAITING, copy id, `misses = 0`, `net = PG_NET_TRACK`. POST_FAIL -> HOME, `send_failed = true`.
- Poll events count only if `screen == WAITING && attempt matches && order_id matches`. STATUS: `misses = 0`; ready -> READY + `buzz_start` + `net = STOP`; incomplete -> FAILED + `net = STOP`; queued/making update `status`. NOT_FOUND -> FAILED + `net = STOP`. FAIL -> `misses++`.
- WIFI_DOWN: `wifi_up = false` and `misses = max(misses, 3)` (screen unchanged). WIFI_UP: `wifi_up = true`; `misses` unchanged, so offline clears only after a good poll.
- OK_LONG anywhere, and OK_CLICK in READY/FAILED: `attempt++` (invalidates in-flight work), HOME, clear order id; `net = STOP` if leaving SENDING/WAITING; `buzz_stop` if leaving READY.
- `pager_buf_append` returns false (and leaves `*len` unchanged) if `*len + n + 1 > cap`; keeps `buf` NUL-terminated.
- `pager_json_string` handles `"key"`, optional spaces, `:`, and a quoted value with no backslashes; rejects missing key, non-string value, empty value, escapes, unterminated string, or a value that does not fit `out_len` (no truncation).

- [ ] Step 1: Write tests (`assert`): `test_order_flow`, `test_ok_ignored_until_wifi`, `test_back_while_joining_then_wifi_up`, `test_ready_twice_buzzes_once`, `test_late_post_after_back_and_new_order` (late POST_OK and late POST_FAIL for attempt 1 while attempt 2 is SENDING are ignored), `test_late_reply_while_home`, `test_stale_order_id_ignored`, `test_poll_not_found_fails`, `test_incomplete_fails`, `test_offline_after_three_misses` (2 -> online, 3 -> offline), `test_wifi_down_keeps_offline` (0 misses, WIFI_DOWN -> offline; WIFI_UP -> still offline; good poll -> online), `test_offline_then_recover_buzzes_once`, `test_post_fail_returns_home`, `test_back_from_ready_stops_buzz`, `test_json_string` (`{"id": "A7"}`; missing key; `{"id": 7}`; `{"id": ""}`; escaped; unterminated; 16-char id with PG_ID_MAX buffer -> false), `test_parse_status_unknown` ("cooking" -> false), `test_buf_append_split_and_overflow` (two chunks join; overflow returns false and keeps old content).
- [ ] Step 2: `run_host_tests.sh` runs `${CC:-cc} -std=c11 -Wall -Wextra -Werror -Imain tests/test_pager_logic.c main/pager_logic.c -o "$tmp/t" && "$tmp/t"`. Expected now: FAIL (link errors).
- [ ] Step 3: Implement `pager_logic.c`.
- [ ] Step 4: Run `tests/run_host_tests.sh`. Expected: `pager_logic: PASS`, exit 0.
- [ ] Step 5: Commit `passport-pager/main/pager_logic.* passport-pager/tests/`.

### Task 3: Mock order server

**Files:** Create `tools/mock_orders.py`; Test `tools/test_mock_orders.py` (unittest, server on a free port in a thread)

Behavior: `POST /orders` `{"item": ...}` -> 201 `{"id": "<run-prefix><n>"}` where the prefix comes from `--prefix` (default: 2 random uppercase letters per start, which makes reuse after a restart unlikely, not impossible; total length <= 15). `GET /orders/<id>` -> 200 `{"status", "step"}` by age: < 4 s queued, < 12 s making, then ready (`incomplete` with `--fail-orders`). Unknown id -> 404. `POST /_down` / `POST /_up`: while down, every `/orders` request returns 503 (state kept). Flags `--port 8000`, `--speed` (time multiplier). Binds `0.0.0.0`. Stdlib only; black + ruff, line 100.

- [ ] Step 1: Tests: `test_post_returns_id`, `test_prefix_flag_sets_ids` (prefix "QX" -> "QX1"), `test_status_walks_to_ready`, `test_unknown_id_404`, `test_fail_orders_incomplete`, `test_down_returns_503_and_up_restores`. Run `python3 -m unittest tools/test_mock_orders.py` from `passport-pager/`. Expected: FAIL (import error).
- [ ] Step 2: Implement with `http.server.ThreadingHTTPServer`.
- [ ] Step 3: Tests PASS; `ruff check` and `black --check -l 100` clean.
- [ ] Step 4: Commit `passport-pager/tools/`.

### Task 4: Firmware app (net, buzz, UI)

**Files:** Create `main/pager_net.c/.h`, `main/pager_buzz.c/.h`, `main/pager_ui.c/.h`; Modify `main/main.c`, `main/CMakeLists.txt`

**Interfaces:**
- Consumes: Task 2 API.
- Produces:
  - `esp_err_t pager_net_start(QueueHandle_t events);` `void pager_net_command(pg_net_cmd_t cmd, uint32_t attempt, const char *order_id);` (copies args; never blocks)
  - `esp_err_t pager_buzz_start_task(void);` `void pager_buzz_on(void);` `void pager_buzz_off(void);`
  - `void pager_ui_init(void);` `void pager_ui_render(const pager_t *p, bool flash_phase);` (caller holds the LVGL lock)

Decisions:
- **Startup (`main.c`)**: init BSP (Task 1 order) -> create event queue (depth 16) -> `pager_init` -> build UI under lock -> `pager_buzz_start_task` -> `pager_net_start` -> `bsp_button_init(on_key)` last. If queue/task/net start fails: log, render "Startup failed: <step>" and stop there (no reboot loop). `bsp_button_init` failure is handled the same way.
- **Button callback**: CLICK/LONG on `BSP_BTN_OK` -> `xQueueSend(events, &ev, 0)`; dropping a click when full is acceptable. UP/DOWN unused.
- **App task loop**: `xQueueReceive(events, &ev, timeout)` with timeout 400 ms while READY (toggle `flash_phase`, re-render) else `portMAX_DELAY`. After `pager_handle`: send `actions.net` via `pager_net_command` (only when not NONE, so tracking is never restarted by unrelated events), call `pager_buzz_on/off`, then lock + render + unlock. On leaving READY the next render uses normal colors; only the app task changes colors, so no stale color updates exist.
- **Net task**: owns a single "current command" slot guarded by a mutex that is never held during HTTP, mDNS or queue sends; `pager_net_command` overwrites it (latest wins; an overwritten POST is fine because its attempt is already stale) and notifies the task, so it never blocks. POST is one-shot: the task takes it out of the slot under the lock before doing I/O, so a command that arrives during the request is kept. Before each request the task snapshots `{cmd, attempt, order_id}` and tags the result event with that snapshot; results go to the app queue with `portMAX_DELAY` (app drains fast), so a POST result is never dropped. STOP clears the slot. TRACK polls every 2000 ms from the last request start; a new TRACK with the same attempt does not reset the timer.
- **Wi-Fi**: NVS init, `esp_netif_init`, default event loop, `esp_netif_create_default_wifi_sta`, `esp_wifi_init`, handlers registered, `WIFI_STORAGE_RAM`, STA mode with config SSID/password, `esp_wifi_start`; `esp_wifi_connect()` on `WIFI_EVENT_STA_START`, and on `WIFI_EVENT_STA_DISCONNECTED` via a 1 s one-shot `esp_timer` (never sleep in the event handler); a failed `esp_wifi_connect()` is logged and retried by the same timer; WIFI_UP event on `IP_EVENT_STA_GOT_IP`, WIFI_DOWN on disconnect.
- **Server address**: `mdns_init()` after first IP; `mdns_query_a(PAGER_SERVER_HOST, 2000, &addr)` before a POST and after any failed request, else reuse the last address; on failure use `PAGER_SERVER_FALLBACK_IP`. Log which one was used.
- **HTTP**: `esp_http_client` with 3000 ms timeout; body collected with `pager_buf_append` into a 256-byte buffer (overflow = fail). POST body `{"item":"<PAGER_ITEM>"}`: 200/201 with a valid `id` -> POST_OK, anything else (incl. 404, bad JSON, bad id) -> POST_FAIL. GET: 200 with valid `status` -> POLL_STATUS; 404 -> POLL_NOT_FOUND; anything else -> POLL_FAIL.
- **Buzz task**: shared `{bool enabled; uint32_t session}` behind a spinlock (`portENTER_CRITICAL`). `pager_buzz_on` sets enabled, bumps session, notifies; `off` clears enabled, bumps session, notifies. The worker idles on a notify while disabled. Loop: while enabled and its session is current: write a 2 kHz square wave (16 kHz, 16-bit mono, volume 80) in 20 ms chunks for 150 ms, checking the session between chunks; then `ulTaskNotifyTake(pdTRUE, 850 ms)` as the interruptible gap. Stop latency is one chunk, bounded by the codec's 1000 ms write timeout in the worst case (`bsp_audio.c:557`). Audio errors are logged and the screen still flashes.
- **UI**: one screen, our own plain look: title, big status line, hint line ("OK: order" / "Hold OK: back"), red "offline" line when `pager_offline()`, "Couldn't send" when `send_failed`. READY: large "Ready!" with background swapped by `flash_phase`. No `ui_pixel` or demo menu code.

- [ ] Step 1: Implement the files and wire `main.c`.
- [ ] Step 2: `idf.py build && idf.py merge-bin -o build/passport-pager-full.bin && python3 tools/verify_firmware.py build`. Expected: success, PASS, no warnings in `main/`.
- [ ] Step 3: `tests/run_host_tests.sh` still PASS.
- [ ] Step 4: Commit `passport-pager/main/` (check staged list).

### Task 5: Device test (only with Shaun's OK to flash)

- [ ] Step 1: Rediscover the port (`python -m serial.tools.list_ports -v`, expect VID:PID 303A:1001, SER 4C:11:AE:2F:8D:C4). Build with the real config; verify with `tools/verify_firmware.py`; note the image hash.
- [ ] Step 2: Tell Shaun: merged flash from `0x0` overwrites NVS/PHY data (the pager keeps nothing there; stock firmware backup exists). Flash only after his OK; capture a 30 s serial log.
- [ ] Step 3: Checks with `mock_orders.py` running on the hotspot: joins Wi-Fi; OK orders; Queued -> Making -> beep + flashing; OK stops it; hold OK backs out of WAITING and from the joining state; `POST /_down` while WAITING -> offline within about 3 polls (fast 503s ~6 s; up to ~15 s if requests time out), `POST /_up` -> recovers and buzzes once; restart the mock mid-order with a different `--prefix` -> "Order failed", no buzz; wrong `PAGER_SERVER_HOST` -> log shows fallback IP used.
- [ ] Step 4: Report Build / Host tests / Device tests / Unverified.
