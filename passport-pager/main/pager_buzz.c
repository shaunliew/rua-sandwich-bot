#include "pager_buzz.h"

#include <stdbool.h>
#include <stdint.h>

#include "bsp_audio.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define SAMPLE_RATE 16000
#define TONE_HZ 2000
#define CHIRP_HZ 2600
#define BEEP_MS 150
#define CHIRP_MS 80
#define GAP_MS 850
#define CHUNK_MS 20
#define CHUNK_SAMPLES (SAMPLE_RATE * CHUNK_MS / 1000)
#define AMPLITUDE 8000
#define VOLUME 80

static const char *TAG = "pager_buzz";

static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;
static bool s_enabled;
static bool s_chirp;
static uint32_t s_session;
static TaskHandle_t s_task;

static void set_state(bool enabled)
{
    portENTER_CRITICAL(&s_mux);
    s_enabled = enabled;
    s_session++;
    portEXIT_CRITICAL(&s_mux);
    if (s_task) xTaskNotifyGive(s_task);
}

void pager_buzz_on(void) { set_state(true); }
void pager_buzz_off(void) { set_state(false); }

void pager_buzz_chirp(void)
{
    portENTER_CRITICAL(&s_mux);
    s_chirp = true;
    portEXIT_CRITICAL(&s_mux);
    if (s_task) xTaskNotifyGive(s_task);
}

static bool current(uint32_t session)
{
    portENTER_CRITICAL(&s_mux);
    bool ok = s_enabled && s_session == session;
    portEXIT_CRITICAL(&s_mux);
    return ok;
}

static void play_tone(int hz, int total_ms, bool check_session, uint32_t session)
{
    static int16_t buf[CHUNK_SAMPLES];
    const int period = SAMPLE_RATE / hz;
    for (int i = 0; i < CHUNK_SAMPLES; i++) {
        buf[i] = (i % period) < period / 2 ? AMPLITUDE : -AMPLITUDE;
    }
    for (int ms = 0; ms < total_ms; ms += CHUNK_MS) {
        if (check_session && !current(session)) return;
        if (bsp_audio_write(buf, sizeof buf) != ESP_OK) {
            ESP_LOGW(TAG, "audio write failed");
            return;
        }
    }
}

static void buzz_task(void *arg)
{
    (void)arg;
    for (;;) {
        portENTER_CRITICAL(&s_mux);
        bool enabled = s_enabled;
        bool chirp = s_chirp;
        s_chirp = false;
        uint32_t session = s_session;
        portEXIT_CRITICAL(&s_mux);
        if (!enabled && !chirp) {
            ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
            continue;
        }
        if (bsp_audio_set_format(SAMPLE_RATE, 16, 1) == ESP_OK) {
            bsp_audio_set_volume(VOLUME);
        } else {
            ESP_LOGW(TAG, "audio unavailable; buzz is screen-only");
        }
        if (chirp && !enabled) {
            play_tone(CHIRP_HZ, CHIRP_MS, false, 0);
            continue;
        }
        while (current(session)) {
            play_tone(TONE_HZ, BEEP_MS, true, session);
            if (!current(session)) break;
            ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(GAP_MS));  // off() wakes this early
        }
    }
}

esp_err_t pager_buzz_start_task(void)
{
    return xTaskCreate(buzz_task, "pager_buzz", 3072, NULL, 5, &s_task) == pdPASS
               ? ESP_OK
               : ESP_ERR_NO_MEM;
}
