// Pager screen. Callers must hold bsp_lvgl_lock().
#pragma once

#include <stdbool.h>

#include "pager_logic.h"

void pager_ui_init(void);
void pager_ui_render(const pager_t *p, bool flash_phase);
void pager_ui_show_error(const char *text);
