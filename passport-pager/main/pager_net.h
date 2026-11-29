// Wi-Fi, server lookup (mDNS + fallback IP) and order/modify HTTP calls, in one net task.
#pragma once

#include "esp_err.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "pager_logic.h"

// Starts Wi-Fi and the net task. Results and Wi-Fi changes arrive as pg_event_t on `events`.
esp_err_t pager_net_start(QueueHandle_t events);
// Copies the command into the net task's slot. Never blocks on network I/O.
// `payload` is the menu item id for PG_NET_POST, or the modify instruction for PG_NET_MODIFY.
void pager_net_command(pg_net_cmd_t cmd, uint32_t attempt, const char *order_id,
                       const char *payload);
