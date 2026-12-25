// PC-Simulator: zeichnet die Bildschirme mit Beispieldaten und prüft die Teile, die ohne Gerät prüfbar sind.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "lvgl.h"
#include "ui.h"

static uint32_t ms;
static const char *clock_now = "14:37", *out_dir, *data_dir;
static uint16_t fb[UI_W * UI_H], draw_buf[UI_W * 120];
static int fails, scans;
static char got_ssid[40], got_pass[80];
static lv_display_t *disp;

#define CHECK(x) do { if (!(x)) { printf("FEHLER Zeile %d: %s\n", __LINE__, #x); fails++; } } while (0)

static uint32_t tick(void) { return ms; }
static double mono(void) { return ms / 1000.0; }
static bool clock_hm(char o[6]) { if (!clock_now) return false; strcpy(o, clock_now); return true; }
static void scan(void) { scans++; }
static void conn(const char *s, const char *p) { strcpy(got_ssid, s); strcpy(got_pass, p); }

static void flush(lv_display_t *d, const lv_area_t *a, uint8_t *px)
{
    int w = a->x2 - a->x1 + 1;
    for (int y = a->y1; y <= a->y2; y++, px += w * 2) memcpy(&fb[y * UI_W + a->x1], px, (size_t)w * 2);
    lv_display_flush_ready(d);
}

static void run(int t)
{
    for (int e = (int)ms + t; (int)ms < e; ms += 10) lv_timer_handler();
}

static void shot(const char *name)
{
    char p[256];
    run(300);
    lv_refr_now(disp);
    snprintf(p, sizeof p, "%s/%s.raw", out_dir, name);
    FILE *f = fopen(p, "wb");
    for (int i = 0; i < UI_W * UI_H; i++) {
        uint8_t c[3] = {(uint8_t)((fb[i] >> 11) * 255 / 31), (uint8_t)((fb[i] >> 5 & 63) * 255 / 63), (uint8_t)((fb[i] & 31) * 255 / 31)};
        fwrite(c, 1, 3, f);
    }
    fclose(f);
}

static char *load(const char *name, size_t *len)
{
    char p[256];
    snprintf(p, sizeof p, "%s/%s", data_dir, name);
    FILE *f = fopen(p, "rb");
    if (!f) { printf("fehlt: %s\n", p); exit(2); }
    fseek(f, 0, SEEK_END);
    *len = (size_t)ftell(f);
    rewind(f);
    char *b = malloc(*len + 1);
    if (fread(b, 1, *len, f) != *len) exit(2);
    b[*len] = 0;
    fclose(f);
    return b;
}

static bool pic(ui_pic_t w, const char *file, const char *url)
{
    size_t n;
    char *b = load(file, &n);
    return ui_set_picture(w, (uint8_t *)b, n, url);
}

static void model_tests(const char *state, size_t len)
{
    static fr_state_t s;
    char b[32];
    fr_fmt_int(b, sizeof b, 12340); CHECK(!strcmp(b, "12'340"));
    fr_fmt_int(b, sizeof b, 950); CHECK(!strcmp(b, "950"));
    fr_fmt_int(b, sizeof b, -1200); CHECK(!strcmp(b, "-1'200"));
    fr_fmt_int(b, 4, 1234567); CHECK(strlen(b) == 3);
    fr_fmt_km(b, sizeof b, 4.23f); CHECK(!strcmp(b, "4,2"));
    fr_fmt_km(b, sizeof b, 9.97f); CHECK(!strcmp(b, "10"));
    fr_fmt_dur(b, sizeof b, 65); CHECK(!strcmp(b, "ca. 1 h 05 min"));
    fr_fmt_dur(b, sizeof b, -1); CHECK(!strcmp(b, "–"));
    CHECK(fr_alt_color(true, 0) == 0x5ee278 && fr_alt_color(true, 20000) == 0xff68a0 && fr_alt_color(false, 0) == 0xdfe7ed);
    CHECK(fr_in_window("03:00", "00:00", "06:00") && !fr_in_window("06:00", "00:00", "06:00"));
    CHECK(fr_in_window("23:30", "22:00", "06:00") && fr_in_window("01:00", "22:00", "06:00") && !fr_in_window("12:00", "22:00", "06:00"));
    // abgeschnittene und kaputte Antworten dürfen nicht abstürzen und nicht als gültig gelten
    for (size_t i = 0; i < len; i += 97) CHECK(!fr_state_parse(state, i, &s));
    const char *bad[] = {"", "null", "[]", "{}", "{\"now\":1}", "{\"now\":\"x\",\"contacts\":[]}", "{\"now\":1e999,\"contacts\":[]}", "<html>"};
    for (int i = 0; i < 8; i++) CHECK(!fr_state_parse(bad[i], strlen(bad[i]), &s));
    const char *odd = "{\"now\":5,\"contacts\":[null,7,{\"id\":12,\"cs\":null,\"trk\":\"x\",\"trail\":[[1],[2,3],4]}],\"nearest\":{\"from\":null,"
                      "\"progress\":9,\"type\":\"äääääääääääääääääääääääääääääääääääääääää\",\"img\":null}}";
    CHECK(fr_state_parse(odd, strlen(odd), &s) && s.n == 1 && s.contacts[0].n_trail == 1 && s.has_nearest);
    CHECK(!s.has_today && !s.view_today);
    const char *day = "{\"now\":5,\"contacts\":[],\"view\":\"today\",\"today\":{\"count\":-3,\"farthest\":null,\"biggest\":7,\"last\":[null,{},{\"clock\":\"12:34:56:78\"},{},{},{},{}]}}";
    CHECK(fr_state_parse(day, strlen(day), &s) && s.has_today && s.view_today && s.today.count == 0 && s.today.n == 5 && !s.today.far_title[0]);
    CHECK(fr_state_parse(odd, strlen(odd), &s));
    CHECK(s.nearest.progress == 1 && strlen(s.nearest.type) == 62 && !s.nearest.route);
    fr_config_t c;
    CHECK(fr_config_parse("{\"poll_s\":0,\"radar\":{\"px_per_km\":0}}", 39, &c) && c.poll_s == 1 && c.px_per_km == 10);
    CHECK(!fr_config_parse("nix", 3, &c));
    // Bilder mit falschem Kopf oder falscher Länge
    CHECK(!ui_set_picture(UI_PIC_LOGO, calloc(1, 8), 8, "x"));
    CHECK(!ui_set_picture(UI_PIC_LOGO, calloc(1, 4000), 4000, "x"));
}

int main(int argc, char **argv)
{
    if (argc < 3) return 2;
    data_dir = argv[1];
    out_dir = argv[2];
    lv_init();
    lv_tick_set_cb(tick);
    disp = lv_display_create(UI_W, UI_H);
    lv_display_set_flush_cb(disp, flush);
    lv_display_set_buffers(disp, draw_buf, NULL, sizeof draw_buf, LV_DISPLAY_RENDER_MODE_PARTIAL);
    ui_init(&(ui_platform_t){mono, clock_hm, scan, conn});

    size_t len, cl;
    char *json = load("state.json", &len), *cj = load("config.json", &cl);
    static fr_state_t st;
    fr_config_t cfg;
    model_tests(json, len);
    CHECK(fr_config_parse(cj, cl, &cfg) && fr_state_parse(json, len, &st));
    CHECK(st.n > 0 && st.has_nearest);
    CHECK(!strcmp(st.nearest.look_dir, "Im Süden") && !strcmp(st.nearest.look_up, "hoch am Himmel"));

    clock_now = NULL;
    ui_set_message("Verbinde mit dem WLAN …");
    shot("01_start");
    clock_now = "14:37";
    ui_set_config(&cfg);
    CHECK(pic(UI_PIC_MAP, "map.bin", cfg.map_url));
    st.view_nearest = false;
    ui_set_state(&st);
    shot("02_radar");

    // Flugzeug antippen: Ring bis zur Antwort, dann seine Einzelheiten
    int k = 0;
    char sel[12];
    while (k < st.n && strcmp(st.contacts[k].cs, "EDW262")) k++;
    CHECK(k < st.n && strcmp(st.contacts[k].id, st.nearest.id) && !st.contacts[k].label);
    ui_test_tap_at(886 + 20, 252 - 20);
    ui_selection(sel);
    CHECK(!strcmp(sel, st.contacts[k].id) && !ui_test_detail());
    shot("02b_radar_angetippt");
    static fr_state_t s3;
    s3 = st;
    ui_set_state(&s3);                         // Antwort auf eine ältere Frage ändert nichts
    ui_selection(sel);
    CHECK(sel[0] && !ui_test_detail());
    s3.has_selected = true;
    s3.selected = st.nearest;
    strcpy(s3.asked, sel);
    strcpy(s3.selected.id, sel);
    strcpy(s3.selected.cs, "EDW262");
    ui_set_state(&s3);
    CHECK(ui_test_detail());
    ui_test_tap_at(500, 300);                  // zurück zum Radar
    ui_selection(sel);
    CHECK(!sel[0] && !ui_test_detail());
    s3.contacts[k].label = true;               // ein Schild haben nur die nächsten, darum hier eigens verlangt
    ui_set_state(&s3);
    run(300);
    ui_test_tap_at(950, 252);                  // Schild
    ui_selection(sel);
    CHECK(!strcmp(sel, st.contacts[k].id) && ui_test_detail());
    s3.has_selected = false;                   // aus der Reichweite: wieder Automatik, hier das Radar
    ui_set_state(&s3);
    ui_selection(sel);
    CHECK(!sel[0] && !ui_test_detail());
    run(300);
    ui_test_tap_at(300, 571);                  // Fusszeile: das nächste
    ui_selection(sel);
    CHECK(!sel[0] && ui_test_detail());
    ui_test_tap();
    ui_set_state(&st);
    run(300);
    ui_test_tap_at(906, 232);                  // ohne Antwort gibt die Anzeige nach manual_view_s auf
    ms += (uint32_t)cfg.manual_view_s * 1000;
    ui_set_state(&st);
    ui_selection(sel);
    CHECK(!sel[0] && !ui_test_detail());

    ui_test_tap();
    shot("03_detail_ohne_bild");
    CHECK(pic(UI_PIC_PROFILE, "profile.bin", st.nearest.img_url));
    CHECK(pic(UI_PIC_LOGO, "logo.bin", st.nearest.logo_url));
    run(1500);
    shot("04_detail");

    // lange Namen, unbekannter Typ, keine Route
    fr_state_t *s2 = malloc(sizeof *s2);
    *s2 = st;
    strcpy(s2->nearest.from_city, "Frankfurt am Main Internationaler Flughafen");
    strcpy(s2->nearest.to_city, "Las Palmas de Gran Canaria");
    strcpy(s2->nearest.airline, "Scandinavian Airlines System");
    strcpy(s2->nearest.type, "Boeing 787-10 Dreamliner Langversion mit Zusatz");
    s2->nearest.img_url[0] = 0;
    s2->nearest.logo_url[0] = 0;
    s2->nearest.remaining_min = 754;
    s2->nearest.alt_m = 12340;
    s2->nearest.trend = FR_CLIMB;
    ui_set_state(s2);
    run(1500);
    shot("05_detail_lang");
    s2->nearest = (fr_nearest_t){.id = "4b1234", .cs = "HBZRS", .reg = "HB-ZRS", .heli = true, .type_known = true, .dist_km = 3.4f, .bearing = 225, .dir = "SW"};
    strcpy(s2->nearest.type, "Airbus Helicopters H145");
    strcpy(s2->nearest.op, "Schweizerische Rettungsflugwacht");
    ui_set_state(s2);
    shot("06_detail_heli");
    ui_test_tap();

    // Hinweis «zum ersten Mal», auch wenn er zu lang ist
    *s2 = st;
    strcpy(s2->nearest.first, "Zum ersten Mal über Erstfeld: Airbus A380 und Emirates");
    ui_set_state(s2);
    ui_test_tap();
    run(1500);
    CHECK(ui_test_detail());
    shot("06b_zum_ersten_mal");
    memset(s2->nearest.first, 'M', sizeof s2->nearest.first - 1);
    ui_set_state(s2);
    shot("06c_hinweis_lang");
    ui_test_tap();

    // Bilder der Tagesseite: jedes nur einmal, geladene bleiben beim Nachrutschen, gescheiterte blockieren die übrigen nicht
    static char have[FR_MAX_LAST][160], failed[FR_MAX_LAST][160];
    fr_today_t d = st.today;
    for (int i = 0; i < 5; i++) snprintf(d.last[i].pic, sizeof d.last[i].pic, "/%c", "ABBCD"[i]);
    CHECK(fr_row_slot(&d, 0, have, failed) == 0);
    strcpy(failed[0], "/A");
    CHECK(fr_row_slot(&d, 0, have, failed) == 0 && fr_row_slot(&d, 1, have, failed) == 1);
    strcpy(have[1], "/B");
    CHECK(fr_row_slot(&d, 1, have, failed) == -1 && fr_row_slot(&d, 2, have, failed) == -1 && fr_row_slot(&d, 3, have, failed) == 2);
    strcpy(have[0], "/A"); failed[0][0] = 0; strcpy(have[2], "/C"); strcpy(have[3], "/D"); strcpy(have[4], "/alt");
    strcpy(d.last[4].pic, "/E");               // D fällt weg, E kommt dazu
    CHECK(fr_row_slot(&d, 4, have, failed) == 3 && fr_row_slot(&d, 3, have, failed) == -1);
    d.last[4].pic[0] = 0;
    CHECK(fr_row_slot(&d, 4, have, failed) == -1);
    for (int i = 0; i < 5; i++) {
        char f[16];
        snprintf(f, sizeof f, "row%d.bin", i);
        CHECK(st.today.last[i].pic[0] && pic((ui_pic_t)(UI_PIC_ROW + 4 - i), f, st.today.last[i].pic));
    }

    // Tagesseite: in ruhigen Zeiten von selbst, sonst über das Schild oben links
    CHECK(st.has_today && st.today.n == 5 && st.today.count >= 5 && st.today.far_title[0] && st.today.big_title[0]);
    ui_test_tap_at(100, 30);
    CHECK(ui_test_today() && !ui_test_detail());
    shot("12_heute");
    ui_test_tap_at(500, 300);
    CHECK(!ui_test_today() && !ui_test_detail());
    ms += (uint32_t)cfg.manual_view_s * 1000;
    *s2 = st;
    s2->view_today = true;
    ui_set_state(s2);
    CHECK(ui_test_today());
    memset(&s2->today, 0, sizeof s2->today);
    ui_set_state(s2);
    shot("12b_heute_leer");
    s2->today = st.today;
    s2->today.last[1].first = true;
    memset(s2->today.far_title, 'W', sizeof s2->today.far_title - 1);
    memset(s2->today.big_sub, 'W', sizeof s2->today.big_sub - 1);
    memset(s2->today.last[0].title, 'W', sizeof s2->today.last[0].title - 1);
    memset(s2->today.last[0].type, 'W', sizeof s2->today.last[0].type - 1);
    memset(s2->today.last[0].route, 'W', sizeof s2->today.last[0].route - 1);
    ui_set_state(s2);
    shot("12c_heute_lang");
    s2->view_nearest = true;                   // ein Flugzeug in der Nähe geht vor
    s2->view_today = false;
    ui_set_state(s2);
    CHECK(ui_test_detail() && !ui_test_today());
    s2->view_nearest = false;
    s2->has_today = false;                     // älterer Server ohne Tagesseite
    s2->view_today = true;
    ui_set_state(s2);
    CHECK(!ui_test_today());
    ui_set_state(&st);

    CHECK(pic(UI_PIC_ROW, "row0.bin", "/anderes"));   // Bild wird ersetzt, während die Seite zu ist
    ui_test_tap_at(100, 30);
    shot("12d_heute_bild_fehlt");
    CHECK(ui_test_today());
    ui_test_tap();
    ms += (uint32_t)cfg.manual_view_s * 1000;
    ui_set_state(&st);

    // Nacht, veraltet, offline
    CHECK(ui_brightness() == st.brightness);
    ms += 90 * 1000;
    shot("07_veraltet");
    ms += 700 * 1000;
    clock_now = "02:10";
    run(1200);
    shot("08_offline");
    CHECK(ui_brightness() == cfg.night_brightness);
    ui_set_state(&st);

    // sehr viele Flugzeuge
    s2->nearest = st.nearest;
    for (s2->n = 0; s2->n < FR_MAX_CONTACTS; s2->n++) {
        fr_contact_t *c = &s2->contacts[s2->n];
        *c = st.contacts[s2->n % st.n];
        snprintf(c->id, sizeof c->id, "t%d", s2->n);
        snprintf(c->cs, sizeof c->cs, "TST%d", s2->n);
        c->x_km = (float)(s2->n * 37 % 100) - 50;
        c->y_km = (float)(s2->n * 53 % 55) - 35;
        c->trk = (float)(s2->n * 29 % 360);
        c->heli = s2->n % 9 == 0;
        c->n_trail = 0;
        c->t = s2->now;
        c->label = s2->n < 5;
    }
    s2->has_nearest = false;
    ui_set_state(s2);
    shot("09_radar_voll");
    for (int i = 0; i < 40; i++) {             // Flugzeuge kommen und gehen
        s2->n = i % 2 ? 80 : 3 + i;
        snprintf(s2->contacts[i].id, 12, "n%d", i);
        ui_set_state(s2);
        run(260);
    }
    ui_set_state(&st);

    // WLAN-Einrichtung
    ui_setup_open(true);
    CHECK(scans == 1 && ui_setup_is_open());
    ui_net_t nets[] = {{"Beispielnetz", -48, false}, {"Beispielnetz", -70, false}, {"Gäste", -66, true}, {"", -70, false}, {"Nachbar-5G", -80, false}};
    ui_setup_networks(nets, 5);
    shot("10_wlan_liste");
    ui_test_select(0);
    shot("11_wlan_passwort");
    CHECK(!got_ssid[0]);
    ui_setup_networks(nets, 5);                // später Suchtreffer darf die Eingabe nicht stören
    ui_setup_result(false, "Passwort falsch?");
    ui_test_select(1);                         // offenes Netz: verbindet ohne Passwort
    CHECK(!strcmp(got_ssid, "Gäste") && !got_pass[0]);
    ui_setup_result(true, "Verbunden");
    run(2000);
    CHECK(!ui_setup_is_open());
    printf(fails ? "%d Prüfungen fehlgeschlagen\n" : "Alle Prüfungen bestanden\n", fails);
    return fails != 0;
}
