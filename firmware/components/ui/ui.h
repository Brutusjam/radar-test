// Anzeige des Flugradars. Alle Funktionen nur mit gehaltener LVGL-Sperre aufrufen.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "model.h"

#define UI_W 1024
#define UI_H 600

typedef enum { UI_PIC_MAP, UI_PIC_PROFILE, UI_PIC_LOGO, UI_PIC_ROW, UI_PIC_COUNT = UI_PIC_ROW + FR_MAX_LAST } ui_pic_t;

typedef struct {
    char ssid[33];
    int rssi;
    bool open;
} ui_net_t;

// Was die Anzeige vom Gerät braucht
typedef struct {
    double (*mono_s)(void);                              // Sekunden seit dem Start, springt nie
    bool (*clock_hm)(char out[6]);                       // Ortszeit HH:MM, false solange unbekannt
    void (*wifi_scan)(void);                             // Antwort über ui_setup_networks
    void (*wifi_connect)(const char *ssid, const char *pass);  // Antwort über ui_setup_result
} ui_platform_t;

void ui_init(const ui_platform_t *p);
void ui_set_config(const fr_config_t *c);
void ui_set_state(const fr_state_t *s);                  // wird kopiert
void ui_set_message(const char *msg);                    // Hinweis, solange noch keine Daten da sind
// Bild vom Server (12 Byte LVGL-Kopf, dann RGB565). Der Speicher geht an die Anzeige über.
// url ist die Adresse, zu der das Bild gehört; passt es nicht mehr zum gezeigten Flugzeug, wird es nicht gezeigt.
bool ui_set_picture(ui_pic_t which, uint8_t *data, size_t len, const char *url);
void ui_selection(char out[12]);                         // Kennung des angetippten Flugzeugs, leer ohne Auswahl
int ui_brightness(void);                                 // gewünschte Helligkeit in Prozent

// WLAN-Einrichtung
void ui_setup_open(bool can_cancel);
bool ui_setup_is_open(void);
void ui_setup_networks(const ui_net_t *nets, int n);
void ui_setup_result(bool ok, const char *msg);

// nur für Tests
void ui_test_tap(void);                                  // neben alle Flugzeuge
void ui_test_tap_at(int x, int y);
bool ui_test_detail(void);                               // Detailansicht offen
bool ui_test_today(void);                                // Tagesseite offen
void ui_test_select(int i);
