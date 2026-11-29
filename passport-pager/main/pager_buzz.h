// Repeating beep while "on" and one-shot acknowledgement chirp.
#pragma once

#include "esp_err.h"

esp_err_t pager_buzz_start_task(void);
void pager_buzz_on(void);
void pager_buzz_off(void);
void pager_buzz_chirp(void);
