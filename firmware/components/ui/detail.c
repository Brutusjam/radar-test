// Detailansicht «Der Himmel über Erstfeld» zum nächsten oder angetippten Flugzeug
#include <ctype.h>
#include <stdio.h>
#include <string.h>

#include "ui_priv.h"

#define X0 40                  // Seitenrand
#define XR (UI_W - 40)
#define PROG_X 572
#define PROG_W (XR - PROG_X)

// ---------- Fallblatt ----------
typedef struct {
    lv_obj_t *cell, *txt;
    char target, shown;
    int left;                  // verbleibende Zufallszeichen
} flap_t;
static flap_t flaps[2][3];
static lv_timer_t *flap_timer;

static void flap_put(flap_t *f, char ch)
{
    if (f->shown == ch) return;
    f->shown = ch;
    char s[2] = {ch, 0};
    lv_label_set_text(f->txt, s);
}

static void flap_step(lv_timer_t *t)
{
    bool busy = false;
    for (int i = 0; i < 6; i++) {
        flap_t *f = &flaps[i / 3][i % 3];
        if (f->left > 0) {
            f->left--;
            busy = true;
            flap_put(f, f->left ? "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[lv_rand(0, 25)] : f->target);
        }
    }
    if (!busy) lv_timer_pause(t);
}

static void flaps_set(int row, const char *code)
{
    for (int i = 0; i < 3; i++) {
        flap_t *f = &flaps[row][i];
        char ch = *code ? (char)toupper((unsigned char)*code++) : ' ';
        if (ch < 0x20 || ch > 0x5a) ch = '?';
        if (f->target == ch) continue;
        f->target = ch;
        f->left = 4 + i;       // nacheinander fertig, wie am Bahnhof
        lv_timer_resume(flap_timer);
    }
}

static void flaps_create(lv_obj_t *p, int row, int x)
{
    for (int i = 0; i < 3; i++) {
        lv_obj_t *c = ui_box(p, x + i * 73, 0, 68, 94);
        lv_obj_set_style_bg_opa(c, LV_OPA_COVER, 0);
        lv_obj_set_style_bg_color(c, lv_color_hex(0x302f2c), 0);
        lv_obj_set_style_bg_grad_color(c, lv_color_hex(0x262523), 0);
        lv_obj_set_style_bg_grad_dir(c, LV_GRAD_DIR_VER, 0);
        lv_obj_set_style_bg_main_stop(c, 127, 0);
        lv_obj_set_style_bg_grad_stop(c, 128, 0);
        lv_obj_set_style_radius(c, 5, 0);
        flaps[row][i].cell = c;
        flaps[row][i].txt = ui_label(c, &fr_flap62, 0xf6f5f0, " ");
        flaps[row][i].shown = flaps[row][i].target = ' ';
        lv_obj_center(flaps[row][i].txt);
        lv_obj_t *cut = ui_box(c, 0, 47, 68, 1);
        lv_obj_set_style_bg_opa(cut, LV_OPA_COVER, 0);
        lv_obj_set_style_bg_color(cut, lv_color_hex(0x121211), 0);
    }
}

// ---------- Aufbau ----------
static lv_obj_t *l_site, *l_live, *route, *noroute, *city[2], *l_el, *l_rem, *done, *plane, *l_dep, *l_arr;
static lv_obj_t *l_kind, *l_type, *air, *logo, *t_air, *t_type, *l_sub, *img, *noimg, *v[3], *u[3], *l_trend, *l_dir, *l_up, *needle, *first, *l_first;
static raster_t r_plane, r_needle;
static int needle_deg = -1;

static lv_obj_t *bar(lv_obj_t *p, int x, int y, int w, int h, uint32_t col, int radius)
{
    lv_obj_t *o = ui_box(p, x, y, w, h);
    lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(o, lv_color_hex(col), 0);
    lv_obj_set_style_radius(o, radius, 0);
    return o;
}

static void value(lv_obj_t *p, int i, int x, const char *unit)
{
    v[i] = ui_label(p, &fr_num52, C_INK, "–");
    lv_obj_align(v[i], LV_ALIGN_TOP_LEFT, x, 500);
    u[i] = ui_label(p, &fr_num24, C_INK, unit);
}

void detail_create(lv_obj_t *p)
{
    flap_timer = lv_timer_create(flap_step, 70, NULL);
    lv_timer_pause(flap_timer);

    // zuerst das Bild: alles andere liegt darüber
    img = lv_image_create(p);
    noimg = ui_label(p, &fr_sans15, 0x8a887f, "");

    l_site = ui_label(p, &fr_sans15, 0x64625c, "");
    lv_obj_set_pos(l_site, X0, 24);
    l_live = ui_label(p, &fr_sans15, 0x64625c, "");
    lv_obj_align(l_live, LV_ALIGN_TOP_RIGHT, -X0, 24);

    // Route
    route = ui_box(p, 0, 60, UI_W, 130);
    flaps_create(route, 0, X0);
    flaps_create(route, 1, X0 + 290);
    static lv_point_precise_t shaft[] = {{0, 12}, {34, 12}}, head[] = {{24, 2}, {34, 12}, {24, 22}};
    for (int i = 0; i < 2; i++) {
        lv_obj_t *ln = lv_line_create(route);
        lv_line_set_points(ln, i ? head : shaft, i ? 3 : 2);
        lv_obj_set_style_line_width(ln, 4, 0);
        lv_obj_set_style_line_rounded(ln, true, 0);
        lv_obj_set_style_line_color(ln, lv_color_hex(C_INK), 0);
        lv_obj_set_pos(ln, 275, 35);
        city[i] = ui_dotted(route, &fr_sans17b, C_INK, X0 + i * 290, 101, i ? 240 : 270);
    }
    l_el = ui_label(route, &fr_sans15b, C_INK, "");
    lv_obj_set_pos(l_el, PROG_X, 10);
    lv_obj_t *w = ui_label(route, &fr_sans15, 0x3c3b37, "unterwegs");
    lv_obj_align_to(w, l_el, LV_ALIGN_OUT_RIGHT_MID, 5, 0);
    lv_obj_set_user_data(l_el, w);
    l_rem = ui_label(route, &fr_sans15b, C_INK, "");
    lv_obj_align(l_rem, LV_ALIGN_TOP_RIGHT, -X0, 10);
    w = ui_label(route, &fr_sans15, 0x3c3b37, "noch");
    lv_obj_set_user_data(l_rem, w);
    bar(route, PROG_X, 50, PROG_W, 3, 0xd9d7cf, 2);
    done = bar(route, PROG_X, 50, 1, 3, C_INK, 2);
    bar(route, PROG_X, 46, 11, 11, C_INK, LV_RADIUS_CIRCLE);
    lv_obj_t *end = bar(route, XR - 11, 46, 11, 11, C_PAPER, LV_RADIUS_CIRCLE);
    lv_obj_set_style_border_width(end, 2, 0);
    lv_obj_set_style_border_color(end, lv_color_hex(C_INK), 0);
    plane = lv_image_create(route);
    if (raster_init(&r_plane, 24)) {
        raster_sideplane(&r_plane, C_INK);
        lv_image_set_src(plane, &r_plane.dsc);
    }
    l_dep = ui_label(route, &fr_sans13, 0x6d6b64, "");
    lv_obj_set_pos(l_dep, PROG_X, 72);
    l_arr = ui_label(route, &fr_sans13, 0x6d6b64, "");
    lv_obj_align(l_arr, LV_ALIGN_TOP_RIGHT, -X0, 72);

    // ohne Route
    noroute = ui_box(p, 0, 58, UI_W, 84);
    l_kind = ui_label(noroute, &fr_sans13, 0x8a887f, "");
    lv_obj_set_pos(l_kind, X0, 0);
    lv_obj_set_style_text_letter_space(l_kind, 2, 0);
    l_type = ui_dotted(noroute, &fr_sans46b, C_INK, X0, 20, XR - X0);

    // Airline und Typ
    air = ui_box(p, 0, 198, UI_W, 58);
    logo = lv_image_create(air);
    lv_obj_set_pos(logo, X0, 0);
    lv_obj_set_style_radius(logo, 9, 0);
    lv_obj_set_style_clip_corner(logo, true, 0);
    t_air = ui_label(air, &fr_sans30b, C_INK, "");
    t_type = ui_label(air, &fr_sans30, C_INK, "");
    l_sub = ui_dotted(air, &fr_sans15, 0x6d6b64, X0, 37, XR - X0);

    // Fusszeile
    value(p, 0, X0, "m");
    value(p, 1, 230, "km/h");
    value(p, 2, 440, "km");
    static const char *cap[3] = {"Höhe", "Geschwindigkeit", "entfernt"};
    for (int i = 0; i < 3; i++) {
        lv_obj_t *l = ui_label(p, &fr_sans15, 0x6d6b64, cap[i]);
        lv_obj_set_pos(l, i == 0 ? X0 : i == 1 ? 230 : 440, 558);
        if (!i) l_trend = l;
    }
    lv_obj_t *c = ui_box(p, XR - 44, 530, 44, 44);
    lv_obj_set_style_border_width(c, 2, 0);
    lv_obj_set_style_border_color(c, lv_color_hex(C_INK), 0);
    lv_obj_set_style_radius(c, LV_RADIUS_CIRCLE, 0);
    lv_obj_t *north = ui_label(p, &fr_sans13, C_INK, "N");
    lv_obj_align_to(north, c, LV_ALIGN_OUT_TOP_MID, 0, -1);
    needle = lv_image_create(p);
    raster_init(&r_needle, 40);
    lv_obj_set_pos(needle, XR - 42, 532);
    l_dir = ui_label(p, &fr_sans22b, C_INK, "");
    l_up = ui_label(p, &fr_sans20, 0x3c3b37, "");      // Lage beider Zeilen: detail_update()

    // «Zum ersten Mal über Erstfeld: …», oben in der Mitte
    first = ui_box(p, 0, 0, LV_SIZE_CONTENT, 30);
    lv_obj_align(first, LV_ALIGN_TOP_MID, 0, 17);
    lv_obj_set_style_bg_opa(first, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(first, lv_color_hex(C_NEW), 0);
    lv_obj_set_style_radius(first, 15, 0);
    lv_obj_set_style_pad_hor(first, 14, 0);
    l_first = ui_label(first, &fr_sans15b, 0xffffff, "");
    lv_obj_align(l_first, LV_ALIGN_LEFT_MID, 0, 0);
    lv_obj_set_style_max_width(l_first, 534, 0);
    lv_obj_set_style_max_height(l_first, lv_font_get_line_height(&fr_sans15b), 0);
    lv_label_set_long_mode(l_first, LV_LABEL_LONG_MODE_DOTS);
}

void detail_head(const char *site, const char *live)
{
    char s[64];
    snprintf(s, sizeof s, "Der Himmel über %s", site);
    ui_text(l_site, s);
    ui_text(l_live, live);
}

static void set_value(int i, const char *s)
{
    ui_text(v[i], s);
    lv_obj_align_to(u[i], v[i], LV_ALIGN_OUT_RIGHT_BOTTOM, 5, -6);
}

static bool pic_ready(ui_pic_t which, const char *url) { return url[0] && ui.pic_mem[which] && !strcmp(ui.pic_url[which], url); }

void detail_pic_changed(ui_pic_t which)
{
    lv_image_set_src(which == UI_PIC_LOGO ? logo : img, &ui.pic[which]);
}

// «LX1234» -> «LX 1234»
static void flight_no(char *dst, size_t n, const char *f)
{
    bool iata = strlen(f) > 2 && isalnum((unsigned char)f[0]) && isalnum((unsigned char)f[1]) && isdigit((unsigned char)f[2]);
    if (iata) snprintf(dst, n, "%.2s %s", f, f + 2);
    else snprintf(dst, n, "%s", f);
}

void detail_update(const fr_nearest_t *n)
{
    char s[200];
    ui_text(l_first, n->first);
    ui_show(first, n->first[0] != 0);
    ui_show(route, n->route);
    ui_show(noroute, !n->route);
    if (n->route) {
        flaps_set(0, n->from_iata[0] ? n->from_iata : "???");
        flaps_set(1, n->to_iata[0] ? n->to_iata : "???");
        ui_text(city[0], n->from_city);
        ui_text(city[1], n->to_city);
        fr_fmt_dur(s, sizeof s, n->elapsed_min);
        ui_text(l_el, s);
        lv_obj_align_to(lv_obj_get_user_data(l_el), l_el, LV_ALIGN_OUT_RIGHT_MID, 5, 0);
        fr_fmt_dur(s, sizeof s, n->remaining_min);
        ui_text(l_rem, s);
        lv_obj_align_to(lv_obj_get_user_data(l_rem), l_rem, LV_ALIGN_OUT_LEFT_MID, -5, 0);
        int w = (int)(n->progress * PROG_W);
        lv_obj_set_width(done, LV_MAX(w, 1));
        lv_obj_set_pos(plane, PROG_X + w - 12, 39);
        snprintf(s, sizeof s, "%s %s", n->from_iata, n->dep_clock);
        ui_text(l_dep, s);
        snprintf(s, sizeof s, "%s ca. %s", n->to_iata, n->arr_clock);
        ui_text(l_arr, s);
    } else {
        ui_text(l_kind, n->heli ? "HELIKOPTER · OHNE ROUTE" : n->route_note[0] ? n->route_note : "OHNE ROUTE");
        ui_text(l_type, n->type);
    }

    // Airline · Typ, darunter Flugnummer, Rufzeichen, Kennzeichen
    bool has_logo = pic_ready(UI_PIC_LOGO, n->logo_url);
    ui_show(logo, has_logo);
    if (has_logo && lv_image_get_src(logo) != &ui.pic[UI_PIC_LOGO]) lv_image_set_src(logo, &ui.pic[UI_PIC_LOGO]);
    int x = X0 + (has_logo ? ui.pic[UI_PIC_LOGO].header.w + 16 : 0), y = n->route ? 198 : 150;
    lv_obj_set_y(air, y);
    const char *name = n->route ? n->airline : "", *typ = n->route ? n->type : n->op;
    if (name[0]) snprintf(s, sizeof s, "%s · ", name);
    else s[0] = 0;
    ui_text(t_air, s);
    lv_obj_set_pos(t_air, x, 0);
    lv_obj_update_layout(t_air);
    int tx = x + (name[0] ? lv_obj_get_width(t_air) : 0);
    ui_text(t_type, typ);
    lv_obj_set_pos(t_type, tx, 0);
    lv_obj_set_size(t_type, LV_MAX(XR - tx, 60), lv_font_get_line_height(&fr_sans30));
    lv_label_set_long_mode(t_type, LV_LABEL_LONG_MODE_DOTS);
    int o = 0;
    if (n->route && n->flight[0] && strcmp(n->flight, n->cs)) {
        char f[20];
        flight_no(f, sizeof f, n->flight);
        o = snprintf(s, sizeof s, "Flug %s · ", f);
    }
    o += snprintf(s + o, sizeof s - (size_t)o, "Rufzeichen %s", n->cs);
    if (n->reg[0]) snprintf(s + o, sizeof s - (size_t)o, " · %s", n->reg);
    ui_text(l_sub, s);
    lv_obj_set_pos(l_sub, x, name[0] || typ[0] ? 37 : 20);
    lv_obj_set_width(l_sub, XR - x);

    // Seitenprofil in der Mitte zwischen Titel und Fusszeile
    bool has_img = pic_ready(UI_PIC_PROFILE, n->img_url);
    int top = y + 58, mid = (top + 506) / 2;
    ui_show(img, has_img);
    if (has_img) {
        if (lv_image_get_src(img) != &ui.pic[UI_PIC_PROFILE]) lv_image_set_src(img, &ui.pic[UI_PIC_PROFILE]);
        lv_obj_set_pos(img, (UI_W - ui.pic[UI_PIC_PROFILE].header.w) / 2, mid - ui.pic[UI_PIC_PROFILE].header.h / 2);
    }
    ui_show(noimg, !has_img);
    if (n->img_url[0]) s[0] = 0;            // Bild wird noch geladen
    else if (n->type_known) snprintf(s, sizeof s, "Für %s gibt es noch kein Profil.", n->type);
    else snprintf(s, sizeof s, "Typ unbekannt, kein Profil vorhanden.");
    ui_text(noimg, s);
    lv_obj_align(noimg, LV_ALIGN_TOP_MID, 0, mid - 10);

    if (n->has_alt) fr_fmt_int(s, sizeof s, n->alt_m);
    else strcpy(s, "–");
    set_value(0, s);
    if (n->has_gs) snprintf(s, sizeof s, "%d", n->gs_kmh);
    else strcpy(s, "–");
    set_value(1, s);
    fr_fmt_km(s, sizeof s, n->dist_km);
    set_value(2, s);
    ui_text(l_trend, n->trend == FR_CLIMB ? "Höhe · im Steigflug" : n->trend == FR_SINK ? "Höhe · im Sinkflug" : "Höhe");
    // Wohin schauen: Himmelsrichtung, darunter wie hoch am Himmel
    ui_text(l_dir, n->look_dir[0] ? n->look_dir : n->dir);
    ui_text(l_up, n->look_up);
    lv_obj_align(l_dir, LV_ALIGN_TOP_RIGHT, -(X0 + 58), n->look_up[0] ? 526 : 539);
    lv_obj_align(l_up, LV_ALIGN_TOP_RIGHT, -(X0 + 58), 553);
    if (needle_deg != n->bearing && r_needle.px) {
        needle_deg = n->bearing;
        raster_clear(&r_needle);
        raster_needle(&r_needle, (float)needle_deg, C_INK);
        raster_done(&r_needle);
        lv_image_set_src(needle, &r_needle.dsc);
        lv_obj_invalidate(needle);
    }
}
