#include "pager_net.h"

#include <stdio.h>
#include <string.h>

#include "esp_event.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "mdns.h"
#include "nvs_flash.h"
#include "pager_config.h"

#define POLL_MS 2000
#define HTTP_TIMEOUT_MS 3000
#define POST_TIMEOUT_MS 8000  // generous: a timed-out POST that did reach the server makes a duplicate order
#define MDNS_TIMEOUT_MS 2000
#define RECONNECT_US (1000 * 1000)
#define BODY_CAP 256
#define PAYLOAD_MAX 96
#define IP_STR_MAX 16

static const char *TAG = "pager_net";

typedef struct {
    bool post_pending;
    uint32_t post_attempt;
    char post_item[32];

    bool track_active;
    uint32_t track_attempt;
    char track_id[PG_ID_MAX];

    bool mod_pending;
    uint32_t mod_attempt;
    char mod_id[PG_ID_MAX];
    char mod_instruction[PAYLOAD_MAX];
} net_slot_t;

static QueueHandle_t s_events;
static SemaphoreHandle_t s_lock;
static TaskHandle_t s_task;
static net_slot_t s_slot;  // guarded by s_lock; never held during I/O
static esp_timer_handle_t s_reconnect;

// Owned by the net task only.
static char s_server_ip[IP_STR_MAX];
static bool s_resolve_needed = true;
static bool s_mdns_ready;

static void post_event(pg_event_kind_t kind, uint32_t attempt, const char *id, pg_status_t st,
                       const char *step)
{
    pg_event_t ev = { .kind = kind, .attempt = attempt, .status = st };
    if (id) strlcpy(ev.order_id, id, sizeof ev.order_id);
    if (step) strlcpy(ev.step, step, sizeof ev.step);
    xQueueSend(s_events, &ev, portMAX_DELAY);  // app task drains fast; results must not drop
}

void pager_net_command(pg_net_cmd_t cmd, uint32_t attempt, const char *order_id,
                       const char *payload)
{
    xSemaphoreTake(s_lock, portMAX_DELAY);
    if (cmd == PG_NET_STOP) {
        s_slot.post_pending = false;
        s_slot.track_active = false;
        s_slot.mod_pending = false;
    } else if (cmd == PG_NET_POST) {
        s_slot.post_pending = true;
        s_slot.post_attempt = attempt;
        strlcpy(s_slot.post_item, payload && payload[0] ? payload : PAGER_ITEM,
                sizeof s_slot.post_item);
        s_slot.track_active = false;
        s_slot.mod_pending = false;
    } else if (cmd == PG_NET_TRACK) {
        s_slot.track_active = true;
        s_slot.track_attempt = attempt;
        strlcpy(s_slot.track_id, order_id ? order_id : "", sizeof s_slot.track_id);
    } else if (cmd == PG_NET_MODIFY) {
        s_slot.mod_pending = true;
        s_slot.mod_attempt = attempt;
        strlcpy(s_slot.mod_id, order_id ? order_id : "", sizeof s_slot.mod_id);
        strlcpy(s_slot.mod_instruction, payload ? payload : "", sizeof s_slot.mod_instruction);
    }
    xSemaphoreGive(s_lock);
    xTaskNotifyGive(s_task);
}

// Picks the server address: mDNS name first, fallback IP if the lookup fails.
static void resolve_server(void)
{
    if (!s_resolve_needed && s_server_ip[0]) return;
    if (!s_mdns_ready) {
        esp_err_t err = mdns_init();
        s_mdns_ready = err == ESP_OK;
        if (!s_mdns_ready) ESP_LOGE(TAG, "mdns_init failed: %s", esp_err_to_name(err));
    }
    esp_ip4_addr_t addr = { 0 };
    if (s_mdns_ready && mdns_query_a(PAGER_SERVER_HOST, MDNS_TIMEOUT_MS, &addr) == ESP_OK) {
        snprintf(s_server_ip, sizeof s_server_ip, IPSTR, IP2STR(&addr));
        ESP_LOGI(TAG, "server %s.local -> %s (mDNS)", PAGER_SERVER_HOST, s_server_ip);
    } else {
        strlcpy(s_server_ip, PAGER_SERVER_FALLBACK_IP, sizeof s_server_ip);
        ESP_LOGW(TAG, "mDNS lookup of %s.local failed; using fallback %s", PAGER_SERVER_HOST,
                 s_server_ip);
    }
    s_resolve_needed = false;
}

// Runs one request. Returns the HTTP status, or -1 on transport error or oversized body.
static int http_call(esp_http_client_method_t method, const char *path, const char *body,
                     char *out, size_t out_cap, int timeout_ms)
{
    char url[112];
    snprintf(url, sizeof url, "http://%s:%d%s", s_server_ip, PAGER_SERVER_PORT, path);
    esp_http_client_config_t cfg = { .url = url, .method = method, .timeout_ms = timeout_ms };
    esp_http_client_handle_t client = esp_http_client_init(&cfg);
    if (!client) return -1;

    int status = -1;
    size_t len = 0;
    out[0] = '\0';
    int body_len = body ? (int)strlen(body) : 0;
    if (body) esp_http_client_set_header(client, "Content-Type", "application/json");
    if (esp_http_client_open(client, body_len) != ESP_OK) goto done;
    if (body_len && esp_http_client_write(client, body, body_len) != body_len) goto done;
    if (esp_http_client_fetch_headers(client) < 0) goto done;

    char chunk[64];
    int n;
    while ((n = esp_http_client_read(client, chunk, sizeof chunk)) > 0) {
        if (!pager_buf_append(out, out_cap, &len, chunk, (size_t)n)) {
            ESP_LOGW(TAG, "%s: reply larger than %u bytes", path, (unsigned)out_cap);
            goto done;
        }
    }
    if (n < 0) goto done;
    status = esp_http_client_get_status_code(client);

done:
    esp_http_client_close(client);
    esp_http_client_cleanup(client);
    if (status < 0) s_resolve_needed = true;
    return status;
}

static void do_post(uint32_t attempt, const char *item)
{
    s_resolve_needed = true;  // re-check the laptop's address before every order
    resolve_server();
    char body[64];
    snprintf(body, sizeof body, "{\"item\":\"%s\"}", item);
    char reply[BODY_CAP];
    char id[PG_ID_MAX];
    int status = http_call(HTTP_METHOD_POST, "/orders", body, reply, sizeof reply, POST_TIMEOUT_MS);
    if ((status == 200 || status == 201) && pager_json_string(reply, "id", id, sizeof id) &&
        pager_valid_id(id)) {
        ESP_LOGI(TAG, "order %s (%s) placed", id, item);
        post_event(PG_EV_POST_OK, attempt, id, PG_ST_QUEUED, NULL);
    } else {
        ESP_LOGW(TAG, "POST /orders failed (HTTP %d)", status);
        post_event(PG_EV_POST_FAIL, attempt, NULL, PG_ST_QUEUED, NULL);
    }
}

static void do_modify(uint32_t attempt, const char *order_id, const char *instruction)
{
    resolve_server();
    char path[32 + PG_ID_MAX];
    snprintf(path, sizeof path, "/orders/%s/modify", order_id);
    char body[PAYLOAD_MAX + 32];
    snprintf(body, sizeof body, "{\"instruction\":\"%s\"}", instruction);
    char reply[BODY_CAP];
    int status = http_call(HTTP_METHOD_POST, path, body, reply, sizeof reply, HTTP_TIMEOUT_MS);
    if (status == 200) {
        ESP_LOGI(TAG, "modify %s ok: %s", order_id, instruction);
        post_event(PG_EV_MODIFY_OK, attempt, order_id, PG_ST_MAKING, NULL);
    } else {
        ESP_LOGW(TAG, "POST %s failed (HTTP %d)", path, status);
        post_event(PG_EV_MODIFY_FAIL, attempt, order_id, PG_ST_MAKING, NULL);
    }
}

static void do_poll(uint32_t attempt, const char *order_id)
{
    resolve_server();
    char path[32 + PG_ID_MAX];
    snprintf(path, sizeof path, "/orders/%s", order_id);
    char reply[BODY_CAP];
    char text[16];
    char step[PG_STEP_MAX] = "";
    pg_status_t st;
    int status = http_call(HTTP_METHOD_GET, path, NULL, reply, sizeof reply, HTTP_TIMEOUT_MS);
    if (status == 200 && pager_json_string(reply, "status", text, sizeof text) &&
        pager_parse_status(text, &st)) {
        pager_json_string(reply, "step", step, sizeof step);  // optional live step text
        post_event(PG_EV_POLL_STATUS, attempt, order_id, st, step);
    } else if (status == 404) {
        post_event(PG_EV_POLL_NOT_FOUND, attempt, order_id, PG_ST_QUEUED, NULL);
    } else {
        ESP_LOGW(TAG, "GET %s failed (HTTP %d)", path, status);
        s_resolve_needed = true;
        post_event(PG_EV_POLL_FAIL, attempt, order_id, PG_ST_QUEUED, NULL);
    }
}

static void net_task(void *arg)
{
    (void)arg;
    uint32_t polled_attempt = 0;
    int64_t last_poll_us = 0;
    for (;;) {
        xSemaphoreTake(s_lock, portMAX_DELAY);
        net_slot_t job = s_slot;
        if (s_slot.post_pending) s_slot.post_pending = false;
        else if (s_slot.mod_pending) s_slot.mod_pending = false;
        xSemaphoreGive(s_lock);

        if (job.post_pending) {
            do_post(job.post_attempt, job.post_item);
        } else if (job.mod_pending) {
            do_modify(job.mod_attempt, job.mod_id, job.mod_instruction);
        } else if (job.track_active) {
            int64_t wait_ms = POLL_MS - (esp_timer_get_time() - last_poll_us) / 1000;
            if (job.track_attempt == polled_attempt && wait_ms > 0) {
                ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(wait_ms));  // woken early by modify/stop
                continue;
            }
            polled_attempt = job.track_attempt;
            last_poll_us = esp_timer_get_time();
            do_poll(job.track_attempt, job.track_id);
        } else {
            ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
        }
    }
}

static void reconnect_cb(void *arg)
{
    (void)arg;
    esp_err_t err = esp_wifi_connect();
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "esp_wifi_connect: %s; retrying", esp_err_to_name(err));
        esp_timer_start_once(s_reconnect, RECONNECT_US);
    }
}

static void wifi_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_START) {
        reconnect_cb(NULL);
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        const wifi_event_sta_disconnected_t *d = data;
        ESP_LOGW(TAG, "Wi-Fi disconnected, reason %d", d->reason);  // 201 = AP not found
        post_event(PG_EV_WIFI_DOWN, 0, NULL, PG_ST_QUEUED, NULL);
        esp_timer_start_once(s_reconnect, RECONNECT_US);  // fails harmlessly if already armed
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        ESP_LOGI(TAG, "Wi-Fi connected");
        post_event(PG_EV_WIFI_UP, 0, NULL, PG_ST_QUEUED, NULL);
    }
}

static esp_err_t wifi_start(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        if ((err = nvs_flash_erase()) == ESP_OK) err = nvs_flash_init();
    }
    if (err != ESP_OK) return err;
    if ((err = esp_netif_init()) != ESP_OK) return err;
    err = esp_event_loop_create_default();
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) return err;
    if (!esp_netif_create_default_wifi_sta()) return ESP_ERR_NO_MEM;

    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    if ((err = esp_wifi_init(&init)) != ESP_OK) return err;
    err = esp_event_handler_instance_register(WIFI_EVENT, ESP_EVENT_ANY_ID, wifi_event, NULL,
                                              NULL);
    if (err != ESP_OK) return err;
    err = esp_event_handler_instance_register(IP_EVENT, IP_EVENT_STA_GOT_IP, wifi_event, NULL,
                                              NULL);
    if (err != ESP_OK) return err;

    wifi_config_t cfg = { 0 };
    strlcpy((char *)cfg.sta.ssid, PAGER_WIFI_SSID, sizeof cfg.sta.ssid);
    strlcpy((char *)cfg.sta.password, PAGER_WIFI_PASSWORD, sizeof cfg.sta.password);
    if ((err = esp_wifi_set_storage(WIFI_STORAGE_RAM)) != ESP_OK) return err;
    if ((err = esp_wifi_set_mode(WIFI_MODE_STA)) != ESP_OK) return err;
    // Singapore allows channels 1-13; iPhone hotspots often sit on 12-13.
    if ((err = esp_wifi_set_country_code("SG", true)) != ESP_OK) return err;
    if ((err = esp_wifi_set_config(WIFI_IF_STA, &cfg)) != ESP_OK) return err;
    return esp_wifi_start();
}

esp_err_t pager_net_start(QueueHandle_t events)
{
    s_events = events;
    s_lock = xSemaphoreCreateMutex();
    if (!s_lock) return ESP_ERR_NO_MEM;
    const esp_timer_create_args_t timer = { .callback = reconnect_cb, .name = "wifi_retry" };
    esp_err_t err = esp_timer_create(&timer, &s_reconnect);
    if (err != ESP_OK) return err;
    if (xTaskCreate(net_task, "pager_net", 6144, NULL, 4, &s_task) != pdPASS) {
        return ESP_ERR_NO_MEM;
    }
    return wifi_start();
}
