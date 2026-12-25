#include "model.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "cJSON.h"

// ---------- Hilfen: fehlende oder falsche Felder dürfen nie abstürzen ----------
static void str(const cJSON *o, const char *key, char *dst, size_t n)
{
    const cJSON *v = cJSON_GetObjectItemCaseSensitive(o, key);
    const char *s = cJSON_IsString(v) ? v->valuestring : "";
    size_t len = strlen(s);
    if (len >= n) {
        len = n - 1;
        while (len > 0 && ((unsigned char)s[len] & 0xC0) == 0x80) len--;   // kein halbes UTF-8-Zeichen
    }
    memcpy(dst, s, len);
    dst[len] = 0;
}

static bool num(const cJSON *o, const char *key, double *dst)
{
    const cJSON *v = cJSON_GetObjectItemCaseSensitive(o, key);
    if (!cJSON_IsNumber(v) || !isfinite(v->valuedouble) || fabs(v->valuedouble) > 1e12) return false;
    *dst = v->valuedouble;
    return true;
}

static double num_or(const cJSON *o, const char *key, double def)
{
    double v;
    return num(o, key, &v) ? v : def;
}

static int int_or(const cJSON *o, const char *key, int def)
{
    double v = num_or(o, key, def);
    return v > 1e9 ? 1000000000 : v < -1e9 ? -1000000000 : (int)lround(v);
}

static bool flag(const cJSON *o, const char *key)
{
    return cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(o, key));
}

static int clampi(int v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : v; }

// ---------- Konfiguration ----------
void fr_config_default(fr_config_t *c)
{
    *c = (fr_config_t){
        .name = "Erstfeld", .map_url = "/api/v1/bitmap/map.bin?site=erstfeld",
        .night_from = "00:00", .night_to = "06:00", .night_brightness = 10, .day_brightness = 80,
        .poll_s = 3, .manual_view_s = 120, .stale_s = 60, .offline_s = 600,
        .cx = 522, .cy = 230, .px_per_km = 10,
    };
}

bool fr_config_parse(const char *json, size_t len, fr_config_t *out)
{
    cJSON *o = cJSON_ParseWithLength(json, len);
    if (!cJSON_IsObject(o)) {
        cJSON_Delete(o);
        return false;
    }
    fr_config_t c;
    fr_config_default(&c);
    char s[128];
    str(o, "name", s, sizeof c.name);
    if (s[0]) strcpy(c.name, s);
    str(o, "map_bin", s, sizeof s);
    if (s[0] == '/') strcpy(c.map_url, s);
    str(o, "night_from", s, sizeof c.night_from);
    if (strlen(s) == 5) strcpy(c.night_from, s);
    str(o, "night_to", s, sizeof c.night_to);
    if (strlen(s) == 5) strcpy(c.night_to, s);
    c.night_brightness = clampi(int_or(o, "night_brightness", c.night_brightness), 1, 100);
    c.day_brightness = clampi(int_or(o, "day_brightness", c.day_brightness), 1, 100);
    c.poll_s = clampi(int_or(o, "poll_s", c.poll_s), 1, 60);
    c.manual_view_s = clampi(int_or(o, "manual_view_s", c.manual_view_s), 5, 3600);
    c.stale_s = clampi(int_or(o, "stale_s", c.stale_s), 10, 3600);
    c.offline_s = clampi(int_or(o, "offline_s", c.offline_s), 30, 86400);
    const cJSON *r = cJSON_GetObjectItemCaseSensitive(o, "radar");
    const cJSON *p = cJSON_GetObjectItemCaseSensitive(r, "center_px");
    const cJSON *px = cJSON_GetArrayItem(p, 0), *py = cJSON_GetArrayItem(p, 1);
    if (cJSON_IsNumber(px) && cJSON_IsNumber(py)) {
        c.cx = clampi(px->valueint, 0, 1023);
        c.cy = clampi(py->valueint, 0, 599);
    }
    double k = num_or(r, "px_per_km", c.px_per_km);
    if (k >= 0.5 && k <= 200) c.px_per_km = (float)k;
    cJSON_Delete(o);
    *out = c;
    return true;
}

// ---------- Zustand ----------
static void parse_contact(const cJSON *o, fr_contact_t *c)
{
    memset(c, 0, sizeof *c);
    str(o, "id", c->id, sizeof c->id);
    str(o, "cs", c->cs, sizeof c->cs);
    c->x_km = (float)num_or(o, "x_km", 0);
    c->y_km = (float)num_or(o, "y_km", 0);
    c->dist_km = (float)num_or(o, "dist_km", 0);
    double v;
    if ((c->has_alt = num(o, "alt_m", &v))) c->alt_m = int_or(o, "alt_m", 0);
    if ((c->has_gs = num(o, "gs_kmh", &v))) c->gs_kmh = int_or(o, "gs_kmh", 0);
    if ((c->has_trk = num(o, "trk", &v))) c->trk = (float)fmod(v, 360);
    c->heli = flag(o, "heli");
    c->ground = flag(o, "ground");
    c->label = flag(o, "label");
    c->t = num_or(o, "t", 0);
    const cJSON *tr = cJSON_GetObjectItemCaseSensitive(o, "trail"), *p;
    int skip = cJSON_GetArraySize(tr) - FR_MAX_TRAIL;     // bei zu vielen Punkten die ältesten weglassen
    cJSON_ArrayForEach(p, tr) {
        if (skip-- > 0) continue;
        const cJSON *x = cJSON_GetArrayItem(p, 0), *y = cJSON_GetArrayItem(p, 1);
        if (!cJSON_IsNumber(x) || !cJSON_IsNumber(y) || c->n_trail >= FR_MAX_TRAIL) continue;
        c->trail[c->n_trail][0] = (float)x->valuedouble;
        c->trail[c->n_trail][1] = (float)y->valuedouble;
        c->n_trail++;
    }
}

static void parse_nearest(const cJSON *o, fr_nearest_t *n)
{
    memset(n, 0, sizeof *n);
    char s[32];
    double v;
    str(o, "id", n->id, sizeof n->id);
    str(o, "cs", n->cs, sizeof n->cs);
    str(o, "flight", n->flight, sizeof n->flight);
    str(o, "type", n->type, sizeof n->type);
    str(o, "reg", n->reg, sizeof n->reg);
    str(o, "operator", n->op, sizeof n->op);
    str(o, "airline_short", n->airline, sizeof n->airline);
    if (!n->airline[0]) str(o, "airline", n->airline, sizeof n->airline);
    str(o, "type_icao", s, sizeof s);
    n->type_known = s[0] != 0;
    str(o, "kind", s, sizeof s);
    n->route = !strcmp(s, "route");
    str(o, "route_note", n->route_note, sizeof n->route_note);
    n->heli = flag(o, "heli");
    const cJSON *a = cJSON_GetObjectItemCaseSensitive(o, "from"), *b = cJSON_GetObjectItemCaseSensitive(o, "to");
    str(a, "iata", n->from_iata, sizeof n->from_iata);
    str(a, "city", n->from_city, sizeof n->from_city);
    str(b, "iata", n->to_iata, sizeof n->to_iata);
    str(b, "city", n->to_city, sizeof n->to_city);
    n->elapsed_min = int_or(o, "elapsed_min", -1);
    n->remaining_min = int_or(o, "remaining_min", -1);
    n->progress = (float)fmin(1, fmax(0, num_or(o, "progress", 0)));
    str(o, "dep_clock", n->dep_clock, sizeof n->dep_clock);
    str(o, "arr_clock", n->arr_clock, sizeof n->arr_clock);
    if ((n->has_alt = num(o, "alt_m", &v))) n->alt_m = int_or(o, "alt_m", 0);
    if ((n->has_gs = num(o, "gs_kmh", &v))) n->gs_kmh = int_or(o, "gs_kmh", 0);
    n->dist_km = (float)num_or(o, "dist_km", 0);
    n->bearing = int_or(o, "bearing", 0) % 360;
    str(o, "dir", n->dir, sizeof n->dir);
    str(o, "look_dir", n->look_dir, sizeof n->look_dir);
    str(o, "look_up", n->look_up, sizeof n->look_up);
    str(o, "trend", s, sizeof s);
    n->trend = !strcmp(s, "steigt") ? FR_CLIMB : !strcmp(s, "sinkt") ? FR_SINK : FR_LEVEL;
    str(o, "img_bin", n->img_url, sizeof n->img_url);
    str(o, "logo_bin", n->logo_url, sizeof n->logo_url);
    str(o, "first", n->first, sizeof n->first);
}

static void parse_today(const cJSON *o, fr_today_t *t)
{
    memset(t, 0, sizeof *t);
    t->count = clampi(int_or(o, "count", 0), 0, 99999);
    const cJSON *f = cJSON_GetObjectItemCaseSensitive(o, "farthest"), *b = cJSON_GetObjectItemCaseSensitive(o, "biggest"), *p;
    str(f, "title", t->far_title, sizeof t->far_title);
    str(f, "sub", t->far_sub, sizeof t->far_sub);
    str(b, "title", t->big_title, sizeof t->big_title);
    str(b, "sub", t->big_sub, sizeof t->big_sub);
    cJSON_ArrayForEach(p, cJSON_GetObjectItemCaseSensitive(o, "last")) {
        if (t->n >= FR_MAX_LAST) break;
        if (!cJSON_IsObject(p)) continue;
        int i = t->n++;
        str(p, "clock", t->last[i].clock, sizeof t->last[i].clock);
        str(p, "title", t->last[i].title, sizeof t->last[i].title);
        str(p, "type", t->last[i].type, sizeof t->last[i].type);
        str(p, "route", t->last[i].route, sizeof t->last[i].route);
        str(p, "pic_bin", t->last[i].pic, sizeof t->last[i].pic);
        t->last[i].first = flag(p, "first");
    }
}

bool fr_state_parse(const char *json, size_t len, fr_state_t *out)
{
    cJSON *o = cJSON_ParseWithLength(json, len);
    const cJSON *list = cJSON_GetObjectItemCaseSensitive(o, "contacts"), *c;
    double now;
    if (!cJSON_IsObject(o) || !cJSON_IsArray(list) || !num(o, "now", &now)) {
        cJSON_Delete(o);
        return false;
    }
    char s[16];
    out->now = now;
    str(o, "site_name", out->site_name, sizeof out->site_name);
    str(o, "data_clock", out->data_clock, sizeof out->data_clock);
    out->data_age_s = num_or(o, "data_age_s", 0);
    str(o, "source", s, sizeof s);
    out->demo = !strcmp(s, "demo");
    str(o, "view", s, sizeof s);
    out->view_nearest = !strcmp(s, "nearest");
    out->view_today = !strcmp(s, "today");
    out->night = flag(o, "night");
    out->brightness = clampi(int_or(o, "brightness", 80), 1, 100);
    out->n = 0;
    cJSON_ArrayForEach(c, list) {
        if (out->n >= FR_MAX_CONTACTS) break;       // nach Entfernung sortiert, es fehlen nur die weitesten
        if (cJSON_IsObject(c)) parse_contact(c, &out->contacts[out->n++]);
    }
    out->count = int_or(o, "count", out->n);
    const cJSON *n = cJSON_GetObjectItemCaseSensitive(o, "nearest");
    out->has_nearest = cJSON_IsObject(n);
    if (out->has_nearest) parse_nearest(n, &out->nearest);
    else memset(&out->nearest, 0, sizeof out->nearest);
    n = cJSON_GetObjectItemCaseSensitive(o, "selected");
    out->has_selected = cJSON_IsObject(n);
    if (out->has_selected) parse_nearest(n, &out->selected);
    else memset(&out->selected, 0, sizeof out->selected);
    n = cJSON_GetObjectItemCaseSensitive(o, "today");
    out->has_today = cJSON_IsObject(n);        // fehlt bei einem älteren Server
    parse_today(n, &out->today);
    out->asked[0] = 0;
    cJSON_Delete(o);
    return true;
}

// ---------- Bilder der Tagesseite ----------
static bool wanted(const fr_today_t *t, const char *url)
{
    for (int i = 0; i < t->n; i++) if (url[0] && !strcmp(t->last[i].pic, url)) return true;
    return false;
}

int fr_row_slot(const fr_today_t *t, int i, char have[][160], char failed[][160])
{
    const char *url = t->last[i].pic;
    int slot = -1;
    if (!url[0]) return -1;
    for (int k = 0; k < FR_MAX_LAST; k++) if (!strcmp(have[k], url)) return -1;
    for (int k = 0; k < FR_MAX_LAST; k++) {
        if (wanted(t, have[k])) continue;
        if (!strcmp(failed[k], url)) return k;       // dort läuft schon die Wartezeit bis zum nächsten Versuch
        if (slot < 0 && !wanted(t, failed[k])) slot = k;
    }
    return slot;
}

// ---------- Zeit und Formate ----------
bool fr_in_window(const char *hm, const char *from, const char *to)
{
    if (strcmp(from, to) <= 0) return strcmp(hm, from) >= 0 && strcmp(hm, to) < 0;
    return strcmp(hm, from) >= 0 || strcmp(hm, to) < 0;
}

void fr_fmt_int(char *buf, size_t n, int v)
{
    char d[16];
    int len = snprintf(d, sizeof d, "%d", abs(v));
    size_t o = 0;
    if (v < 0 && o + 1 < n) buf[o++] = '-';
    for (int i = 0; i < len; i++) {
        if (i && (len - i) % 3 == 0 && o + 1 < n) buf[o++] = '\'';
        if (o + 1 < n) buf[o++] = d[i];
    }
    if (n) buf[o < n ? o : n - 1] = 0;
}

void fr_fmt_km(char *buf, size_t n, float v)
{
    if (v < 9.95f) {
        snprintf(buf, n, "%.1f", (double)v);
        for (char *p = buf; *p; p++) if (*p == '.') *p = ',';
    } else {
        snprintf(buf, n, "%d", (int)lroundf(v));
    }
}

void fr_fmt_dur(char *buf, size_t n, int min)
{
    if (min < 0) snprintf(buf, n, "–");
    else if (min >= 60) snprintf(buf, n, "ca. %d h %02d min", min / 60, min % 60);
    else snprintf(buf, n, "ca. %d min", min);
}

uint32_t fr_alt_color(bool has_alt, int alt_m)
{
    static const struct { int m; uint8_t c[3]; } S[] = {
        {0, {94, 226, 120}}, {3000, {212, 232, 60}}, {6000, {255, 208, 40}}, {9000, {255, 152, 60}}, {12000, {255, 104, 160}}};
    if (!has_alt) return 0xdfe7ed;
    alt_m = clampi(alt_m, 0, 12000);
    int i = 1;
    while (i < 4 && alt_m > S[i].m) i++;
    float t = (float)(alt_m - S[i - 1].m) / (float)(S[i].m - S[i - 1].m);
    uint32_t out = 0;
    for (int k = 0; k < 3; k++) out = out << 8 | (uint32_t)lroundf(S[i - 1].c[k] + (S[i].c[k] - S[i - 1].c[k]) * t);
    return out;
}
