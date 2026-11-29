// Passport pager: pick from 5 burgers with UP/DOWN, order on OK, live-interrupt on OK while making,
// and buzz when ready. The app task is the sole owner of pager_t and LVGL objects.
#include "bsp_audio.h"
#include "bsp_button.h"
#include "bsp_display.h"
#include "bsp_i2c.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "pager_buzz.h"
#include "pager_config.h"
#include "pager_logic.h"
#include "pager_net.h"
#include "pager_ui.h"

#define EVENT_QUEUE_DEPTH 16
#define FLASH_MS 400
#define LVGL_LOCK_MS 500
#define RENDER_RETRY_MS 100

static const char *TAG = "pager";

static QueueHandle_t s_events;
static pager_t s_pager;
static volatile bool s_input_ready;

static void on_key(bsp_btn_t btn, bsp_btn_ev_t event, void *user)
{
    (void)user;
    if (!s_input_ready) return;
    pg_event_t ev = { 0 };
    if (btn == BSP_BTN_UP && event == BSP_BTN_CLICK) {
        ev.kind = PG_EV_UP_CLICK;
    } else if (btn == BSP_BTN_DOWN && event == BSP_BTN_CLICK) {
        ev.kind = PG_EV_DOWN_CLICK;
    } else if (btn == BSP_BTN_OK && event == BSP_BTN_CLICK) {
        ev.kind = PG_EV_OK_CLICK;
    } else if (btn == BSP_BTN_OK && event == BSP_BTN_LONG) {
        ev.kind = PG_EV_OK_LONG;
    } else {
        return;
    }
    xQueueSend(s_events, &ev, 0);  // never block the button driver; a dropped press is fine
}

static bool render(bool flash_phase)
{
    if (!bsp_lvgl_lock(LVGL_LOCK_MS)) return false;
    pager_ui_render(&s_pager, flash_phase);
    bsp_lvgl_unlock();
    return true;
}

static void app_task(void *arg)
{
    (void)arg;
    bool flash_phase = false;
    bool stale = !render(flash_phase);
    for (;;) {
        TickType_t wait = stale                        ? pdMS_TO_TICKS(RENDER_RETRY_MS)
                          : s_pager.screen == PG_READY ? pdMS_TO_TICKS(FLASH_MS)
                                                       : portMAX_DELAY;
        pg_event_t ev;
        if (xQueueReceive(s_events, &ev, wait) == pdTRUE) {
            pg_actions_t a = pager_handle(&s_pager, &ev);
            if (a.net == PG_NET_POST) {
                pager_net_command(a.net, s_pager.attempt, NULL, pager_menu_item(s_pager.menu_idx));
            } else if (a.net == PG_NET_MODIFY) {
                pager_net_command(a.net, s_pager.attempt, s_pager.order_id,
                                  pager_mod_instruction(s_pager.mod_idx));
            } else if (a.net != PG_NET_NONE) {
                pager_net_command(a.net, s_pager.attempt, s_pager.order_id, NULL);
            }
            if (a.buzz_start) pager_buzz_on();
            if (a.buzz_stop) pager_buzz_off();
            if (a.chirp) pager_buzz_chirp();
        } else if (!stale) {
            flash_phase = !flash_phase;
        }
        if (s_pager.screen != PG_READY) flash_phase = false;
        stale = !render(flash_phase);
        if (stale) ESP_LOGW(TAG, "LVGL lock timeout; retrying redraw");
    }
}

static void startup_failed(const char *step, esp_err_t err)
{
    ESP_LOGE(TAG, "startup failed at %s: %s", step, esp_err_to_name(err));
    if (!bsp_lvgl_lock(LVGL_LOCK_MS)) return;
    pager_ui_show_error(step);
    bsp_lvgl_unlock();
}

void app_main(void)
{
    bsp_i2c_init();
    if (bsp_display_init() != ESP_OK || !bsp_lvgl_init()) {
        ESP_LOGE(TAG, "display/LVGL init failed; pager cannot run");
        return;
    }
    bsp_display_backlight(100);
    if (bsp_audio_init() != ESP_OK) ESP_LOGE(TAG, "audio init failed; pager will be silent");

    pager_init(&s_pager);
    if (!bsp_lvgl_lock(LVGL_LOCK_MS)) {
        ESP_LOGE(TAG, "LVGL lock timeout at startup");
        return;
    }
    pager_ui_init();
    bsp_lvgl_unlock();

    s_events = xQueueCreate(EVENT_QUEUE_DEPTH, sizeof(pg_event_t));
    if (!s_events) {
        startup_failed("event queue", ESP_ERR_NO_MEM);
        return;
    }
    esp_err_t err = pager_buzz_start_task();
    if (err != ESP_OK) {
        startup_failed("buzz task", err);
        return;
    }
    err = pager_net_start(s_events);
    if (err != ESP_OK) {
        startup_failed("Wi-Fi", err);
        return;
    }
    err = bsp_button_init(on_key, NULL);
    if (err != ESP_OK) {
        startup_failed("buttons", err);
        return;
    }
    if (xTaskCreate(app_task, "pager_app", 4096, NULL, 5, NULL) != pdPASS) {
        startup_failed("app task", ESP_ERR_NO_MEM);
        return;
    }
    s_input_ready = true;
    ESP_LOGI(TAG, "ready: %d menu presets, %d live interrupts", PG_MENU_COUNT, PG_MOD_COUNT);
}
