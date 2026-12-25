#pragma once
#include "lvgl.h"
#include "raster.h"
#include "ui.h"

LV_FONT_DECLARE(fr_sans13)
LV_FONT_DECLARE(fr_sans15)
LV_FONT_DECLARE(fr_sans15b)
LV_FONT_DECLARE(fr_sans17b)
LV_FONT_DECLARE(fr_sans20)
LV_FONT_DECLARE(fr_sans22b)
LV_FONT_DECLARE(fr_sans30)
LV_FONT_DECLARE(fr_sans30b)
LV_FONT_DECLARE(fr_sans46b)
LV_FONT_DECLARE(fr_flap62)
LV_FONT_DECLARE(fr_mono15)
LV_FONT_DECLARE(fr_mono15b)
LV_FONT_DECLARE(fr_mono17b)
LV_FONT_DECLARE(fr_mono20b)
LV_FONT_DECLARE(fr_mono96b)
LV_FONT_DECLARE(fr_num52)
LV_FONT_DECLARE(fr_num24)

#define C_INK 0x1d1d1b
#define C_PAPER 0xf5f4ef
#define C_RADAR 0x161c22
#define C_MAP 0x344553         // Grund der Karte, bis das Bild da ist
#define C_NEW 0xb3261e         // «zum ersten Mal»
#define C_PILL 0x0c1a24
#define C_RIM 0x0a141c         // dunkler Rand um Flugzeuge und Spuren, trennt sie vom Relief
#define PILL_OPA 219
#define C_SOFT 0xc4d3de        // Nebentext auf dunklen Schildern

typedef struct {
    ui_platform_t plat;
    fr_config_t cfg;
    fr_state_t *st;            // zuletzt empfangener Zustand
    bool have;                 // st ist gefüllt
    double t_ok;               // mono_s beim letzten Empfang
    double t_start;
    double offset;             // Serverzeit minus mono_s
    char msg[96];
    char sel[12];              // angetipptes Flugzeug, leer ohne Auswahl
    lv_image_dsc_t pic[UI_PIC_COUNT];
    uint8_t *pic_mem[UI_PIC_COUNT];
    char pic_url[UI_PIC_COUNT][160];
} ui_t;
extern ui_t ui;

lv_obj_t *ui_box(lv_obj_t *parent, int x, int y, int w, int h);         // durchsichtig, ohne Rand
lv_obj_t *ui_label(lv_obj_t *parent, const lv_font_t *f, uint32_t color, const char *text);
void ui_text(lv_obj_t *label, const char *text);                        // zeichnet nur bei Änderung neu
void ui_show(lv_obj_t *o, bool on);
lv_obj_t *ui_dotted(lv_obj_t *p, const lv_font_t *f, uint32_t col, int x, int y, int w);   // eine Zeile, zu Langes endet mit …

void air_create(lv_obj_t *parent);
void air_update(void);         // neuer Zustand
void air_tick(bool offline);   // Flugzeuge weiterbewegen
const char *air_hit(int x, int y);   // Kennung des Flugzeugs an dieser Stelle oder NULL

void detail_create(lv_obj_t *parent);
void detail_update(const fr_nearest_t *n);
void detail_pic_changed(ui_pic_t which);
void detail_head(const char *site, const char *live);

void today_create(lv_obj_t *parent);
void today_update(const fr_today_t *t);
void today_pic_changed(ui_pic_t which);
void today_head(const char *site, const char *live);

void setup_create(lv_obj_t *parent);
