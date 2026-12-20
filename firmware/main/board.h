// Guition JC1060P470C: Bildschirm, Touch, Hintergrundbeleuchtung
#pragma once
#include <stdbool.h>

void board_init(void);             // startet Bildschirm, Touch und LVGL; Beleuchtung bleibt aus
void board_backlight(int percent);
bool board_lock(void);             // LVGL-Sperre
void board_unlock(void);
