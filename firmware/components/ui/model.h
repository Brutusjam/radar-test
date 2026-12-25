// Daten vom Server (/api/v1/state und /api/v1/config) als feste Strukturen.
// Ohne Bezug zum ESP32, damit derselbe Code auch im PC-Simulator läuft.
#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define FR_MAX_CONTACTS 80
#define FR_MAX_TRAIL 40
#define FR_MAX_RINGS 5
#define FR_MAX_LAST 5

typedef enum { FR_LEVEL, FR_CLIMB, FR_SINK } fr_trend_t;

typedef struct {
    char id[12], cs[12];
    float x_km, y_km, dist_km;
    int alt_m, gs_kmh;
    float trk;
    bool has_alt, has_gs, has_trk, heli, ground, label;
    double t;                          // Serverzeit der Position
    int n_trail;
    float trail[FR_MAX_TRAIL][2];      // km, ältester Punkt zuerst
} fr_contact_t;

typedef struct {
    char id[12], cs[12], flight[16], type[64], reg[16], airline[64], op[64];
    bool route, heli, type_known, has_alt, has_gs;
    char route_note[64];
    char from_iata[8], from_city[48], to_iata[8], to_city[48];
    int elapsed_min, remaining_min;    // -1: unbekannt
    float progress;                    // 0..1
    char dep_clock[8], arr_clock[8];
    int alt_m, gs_kmh, bearing;
    float dist_km;
    fr_trend_t trend;
    char dir[8];
    char look_dir[24], look_up[40];    // «Im Westen», «hoch am Himmel»; leer bei einem älteren Server
    char img_url[160], logo_url[96];   // leer: kein Bild
    char first[96];                    // «Zum ersten Mal über Erstfeld: …», sonst leer
} fr_nearest_t;

// Tagesseite, Texte fertig vom Server
typedef struct {
    int count, n;
    char far_title[48], far_sub[80], big_title[48], big_sub[80];     // leer: heute noch keines
    struct {
        char clock[8], title[64], type[64], route[80], pic[160];     // pic: Logo und Flugzeug, leer: kein Bild
        bool first;
    } last[FR_MAX_LAST];
} fr_today_t;

typedef struct {
    double now;
    char site_name[32], data_clock[8];
    double data_age_s;
    bool demo, view_nearest, view_today, has_today, night, has_nearest, has_selected;
    int brightness;                    // Prozent
    int count;                         // laut Server, kann grösser als n sein
    int n;
    fr_nearest_t nearest;
    char asked[12];                    // angefragte Auswahl, setzt der Abrufer nach fr_state_parse
    fr_nearest_t selected;             // Einzelheiten dazu, sofern noch in Reichweite
    fr_today_t today;
    fr_contact_t contacts[FR_MAX_CONTACTS];
} fr_state_t;

typedef struct {
    char name[32], map_url[128];
    char night_from[8], night_to[8];
    int night_brightness, day_brightness;
    int poll_s, manual_view_s, stale_s, offline_s;
    int cx, cy;                        // Standort auf der Karte, Pixel
    float px_per_km;
} fr_config_t;

void fr_config_default(fr_config_t *c);
bool fr_config_parse(const char *json, size_t len, fr_config_t *out);   // Fehlendes bleibt auf dem Standardwert
bool fr_state_parse(const char *json, size_t len, fr_state_t *out);     // false: Antwort unbrauchbar, out nicht verwenden

// Platz (0 bis FR_MAX_LAST-1) für das Bild der Zeile i, -1: schon geladen oder keines. Rutscht die Liste nach, bleiben
// geladene Bilder an ihrem Platz. have und failed: geladene und zuletzt gescheiterte Adresse je Platz.
int fr_row_slot(const fr_today_t *t, int i, char have[][160], char failed[][160]);

// Nachtfenster wie auf dem Server, für die Zeit ohne Verbindung
bool fr_in_window(const char *hm, const char *from, const char *to);

// Formate wie in der Browser-Vorschau
void fr_fmt_int(char *buf, size_t n, int v);      // 12'340
void fr_fmt_km(char *buf, size_t n, float v);     // 4,2 bzw. 23
void fr_fmt_dur(char *buf, size_t n, int min);    // ca. 1 h 05 min
uint32_t fr_alt_color(bool has_alt, int alt_m);   // 0xRRGGBB
