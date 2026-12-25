#include "ui_priv.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

ui_t ui;

static lv_obj_t *radar, *detail, *today, *map, *l_title, *dot, *l_live, *l_count, *l_next, *l_flight, *l_info, *off, *off_clock, *off_sub;
static enum { M_AUTO, M_RADAR, M_NEAREST, M_SELECTED, M_TODAY } manual;    // nach Antippen, gilt manual_view_s lang; M_SELECTED: ui.sel
static double manual_until;
static enum { V_RADAR, V_DETAIL, V_TODAY } view;

// ---------- Bausteine ----------
lv_obj_t *ui_box(lv_obj_t *parent, int x, int y, int w, int h)
{
    lv_obj_t *o = lv_obj_create(parent);
    lv_obj_remove_style_all(o);
    lv_obj_set_pos(o, x, y);
    lv_obj_set_size(o, w, h);
    lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
    return o;
}

lv_obj_t *ui_label(lv_obj_t *parent, const lv_font_t *f, uint32_t color, const char *text)
{
    lv_obj_t *l = lv_label_create(parent);
    lv_obj_set_style_text_font(l, f, 0);
    lv_obj_set_style_text_color(l, lv_color_hex(color), 0);
    lv_label_set_text(l, text);
    return l;
}

void ui_text(lv_obj_t *label, const char *text)
{
    if (strcmp(lv_label_get_text(label), text)) lv_label_set_text(label, text);
}

void ui_show(lv_obj_t *o, bool on)
{
    if (on == lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN)) lv_obj_set_flag(o, LV_OBJ_FLAG_HIDDEN, !on);
}

lv_obj_t *ui_dotted(lv_obj_t *p, const lv_font_t *f, uint32_t col, int x, int y, int w)
{
    lv_obj_t *l = ui_label(p, f, col, "");
    lv_obj_set_pos(l, x, y);
    lv_obj_set_size(l, w, lv_font_get_line_height(f));
    lv_label_set_long_mode(l, LV_LABEL_LONG_MODE_DOTS);
    return l;
}

static lv_obj_t *pill(lv_obj_t *p, int x, int y, int w, int h)
{
    lv_obj_t *o = ui_box(p, x, y, w, h);
    lv_obj_set_style_bg_color(o, lv_color_hex(C_PILL), 0);
    lv_obj_set_style_bg_opa(o, PILL_OPA, 0);
    lv_obj_set_style_radius(o, 8, 0);
    return o;
}

static void row(lv_obj_t *o, int pad, int gap)
{
    lv_obj_set_flex_flow(o, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(o, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_hor(o, pad, 0);
    lv_obj_set_style_pad_column(o, gap, 0);
}

// ---------- Radaransicht ----------
static void radar_create(lv_obj_t *p)
{
    map = lv_image_create(p);
    air_create(p);

    lv_obj_t *tl = pill(p, 16, 14, LV_SIZE_CONTENT, 37);
    row(tl, 14, 0);
    l_title = ui_label(tl, &fr_mono15, 0xeef2f5, "");
    lv_obj_set_style_text_letter_space(l_title, 3, 0);
    lv_obj_t *tr = pill(p, 0, 0, LV_SIZE_CONTENT, 37);
    lv_obj_align(tr, LV_ALIGN_TOP_RIGHT, -16, 14);
    row(tr, 14, 10);
    dot = ui_box(tr, 0, 0, 8, 8);
    lv_obj_set_style_radius(dot, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_opa(dot, LV_OPA_COVER, 0);
    l_live = ui_label(tr, &fr_mono15, 0xeef2f5, "");
    lv_obj_set_style_text_letter_space(l_live, 2, 0);

    // Fusszeile: links die Angaben zum nächsten Flugzeug, rechts Höhenfarben, Massstab und Norden
    lv_obj_t *ft = pill(p, 16, UI_H - 46, UI_W - 32, 34);
    lv_obj_t *in = ui_box(ft, 0, 0, 648, 34);
    row(in, 14, 10);
    l_count = ui_label(in, &fr_mono15, 0xeef2f5, "");
    l_next = ui_label(in, &fr_sans15, 0xeef2f5, "am nächsten:");
    l_flight = ui_label(in, &fr_mono15b, 0xeef2f5, "");
    l_info = ui_label(in, &fr_sans15, C_SOFT, "");
    lv_obj_set_flex_grow(l_info, 1);
    lv_obj_set_height(l_info, lv_font_get_line_height(&fr_sans15));
    lv_label_set_long_mode(l_info, LV_LABEL_LONG_MODE_DOTS);

    lv_obj_align(ui_label(ft, &fr_sans13, C_SOFT, "0"), LV_ALIGN_LEFT_MID, 658, 0);
    for (int i = 0; i < 4; i++) {          // vier Verläufe nebeneinander ergeben die fünf Farbstufen
        lv_obj_t *b = ui_box(ft, 673 + i * 28, 13, 28, 8);
        lv_obj_set_style_bg_opa(b, LV_OPA_COVER, 0);
        lv_obj_set_style_bg_color(b, lv_color_hex(fr_alt_color(true, i * 3000)), 0);
        lv_obj_set_style_bg_grad_color(b, lv_color_hex(fr_alt_color(true, (i + 1) * 3000)), 0);
        lv_obj_set_style_bg_grad_dir(b, LV_GRAD_DIR_HOR, 0);
    }
    lv_obj_align(ui_label(ft, &fr_sans13, C_SOFT, "12'000 m"), LV_ALIGN_LEFT_MID, 792, 0);

    lv_obj_t *b = ui_box(ft, 0, 0, 50, 6);
    lv_obj_set_style_border_width(b, 2, 0);
    lv_obj_set_style_border_side(b, LV_BORDER_SIDE_BOTTOM | LV_BORDER_SIDE_LEFT | LV_BORDER_SIDE_RIGHT, 0);
    lv_obj_set_style_border_color(b, lv_color_hex(0xdfe5ea), 0);
    lv_obj_align(b, LV_ALIGN_RIGHT_MID, -82, 0);
    lv_obj_align(ui_label(ft, &fr_sans13, C_SOFT, "5 km"), LV_ALIGN_RIGHT_MID, -44, 0);
    lv_obj_align(ui_label(ft, &fr_mono17b, 0x5fd38d, "N↑"), LV_ALIGN_RIGHT_MID, -12, 0);

    off = pill(p, 0, 0, 470, 220);
    lv_obj_align(off, LV_ALIGN_CENTER, 0, 0);
    lv_obj_set_style_bg_opa(off, 224, 0);
    lv_obj_set_style_radius(off, 14, 0);
    off_clock = ui_label(off, &fr_mono96b, 0xeef2f5, "--:--");
    lv_obj_align(off_clock, LV_ALIGN_TOP_MID, 0, 22);
    lv_obj_align(ui_label(off, &fr_sans20, 0xeef2f5, "Keine Verbindung, versuche es erneut"), LV_ALIGN_TOP_MID, 0, 140);
    off_sub = ui_label(off, &fr_sans15, 0x9aa6b2, "");
    lv_obj_align(off_sub, LV_ALIGN_TOP_MID, 0, 176);
    ui_show(off, false);
}

// ---------- Zustand ----------
static double age_s(void)
{
    double now = ui.plat.mono_s();
    return ui.have ? now - ui.t_ok + ui.st->data_age_s : now - ui.t_start;
}
static bool is_offline(void) { return age_s() > ui.cfg.offline_s; }

static void set_manual(int m, const char *sel)
{
    manual = m;
    manual_until = ui.plat.mono_s() + ui.cfg.manual_view_s;
    snprintf(ui.sel, sizeof ui.sel, "%s", sel);
}

// Flugzeug der Detailansicht, NULL: Radar oder Tagesseite
static const fr_nearest_t *wanted(void)
{
    if (manual && ui.plat.mono_s() >= manual_until) set_manual(M_AUTO, "");
    if (!ui.have || is_offline() || manual == M_RADAR || manual == M_TODAY) return NULL;
    if (manual == M_SELECTED)                  // bis zur Antwort des Servers bleibt das Radar
        return ui.st->has_selected && !strcmp(ui.st->selected.id, ui.sel) ? &ui.st->selected : NULL;
    return ui.st->has_nearest && (manual == M_NEAREST || ui.st->view_nearest) ? &ui.st->nearest : NULL;
}

static void clock_text(char out[6])
{
    if (!ui.plat.clock_hm(out)) strcpy(out, "--:--");
}

static void refresh(void)
{
    char clock[6], s[200], a[24], k[16];
    clock_text(clock);
    bool stale = age_s() > ui.cfg.stale_s, offline = is_offline(), demo = ui.have && ui.st->demo;
    const char *site = ui.have && ui.st->site_name[0] ? ui.st->site_name : ui.cfg.name;

    snprintf(s, sizeof s, "RADAR · %s", site);
    for (char *p = s; *p; p++) if (*p >= 'a' && *p <= 'z') *p -= 32;
    ui_text(l_title, s);
    lv_obj_set_style_bg_color(dot, lv_color_hex(stale ? 0xffb020 : demo ? 0x6ab0ff : 0x5fd38d), 0);
    bool old = stale && ui.have && ui.st->data_clock[0];
    if (old) snprintf(s, sizeof s, "DATEN VON %s", ui.st->data_clock);
    else snprintf(s, sizeof s, "%s · %s", !ui.have ? "START" : demo ? "DEMO" : "LIVE", clock);
    ui_text(l_live, s);
    if (old) snprintf(s, sizeof s, "Daten von %s", ui.st->data_clock);
    else snprintf(s, sizeof s, "%s %s", demo ? "Demo" : "Live", clock);
    detail_head(site, s);
    today_head(site, s);

    const fr_nearest_t *n = ui.have && ui.st->has_nearest ? &ui.st->nearest : NULL;
    ui_show(l_count, ui.have);
    ui_show(l_next, n != NULL);
    ui_show(l_flight, n != NULL);
    if (ui.have) {
        snprintf(s, sizeof s, "%d Kontakte", ui.st->count);
        ui_text(l_count, s);
    }
    if (n) {
        ui_text(l_flight, n->flight[0] ? n->flight : n->cs);
        a[0] = 0;
        if (n->has_alt) {
            fr_fmt_int(a, 16, n->alt_m);
            strcat(a, " m · ");
        }
        fr_fmt_km(k, sizeof k, n->dist_km);
        if (n->route) snprintf(s, sizeof s, "%s → %s · %s%s km", n->from_city, n->to_city, a, k);
        else snprintf(s, sizeof s, "%s%s km", a, k);
        ui_text(l_info, s);
    } else {
        ui_text(l_info, ui.have ? "" : ui.msg);
    }

    ui_show(off, offline);
    if (offline) {
        ui_text(off_clock, clock);
        if (ui.have && ui.st->data_clock[0]) snprintf(s, sizeof s, "Letzte Daten von %s", ui.st->data_clock);
        else snprintf(s, sizeof s, "%s", ui.msg);
        ui_text(off_sub, s);
    }

    const fr_nearest_t *w = wanted();
    bool t = ui.have && ui.st->has_today && !offline && (manual == M_TODAY || (manual == M_AUTO && ui.st->view_today));
    if (w) detail_update(w);
    else if (t) today_update(&ui.st->today);
    view = w ? V_DETAIL : t ? V_TODAY : V_RADAR;
    ui_show(detail, view == V_DETAIL);
    ui_show(today, view == V_TODAY);
    ui_show(radar, view == V_RADAR);
}

static void tick(lv_timer_t *t)
{
    static int k;
    LV_UNUSED(t);
    if (ui_setup_is_open()) return;
    if (view == V_RADAR) air_tick(is_offline());
    if (++k % 4 == 0) refresh();
}

// Im Radar öffnet ein Flugzeug seine Einzelheiten, das Schild oben links die Tagesseite, jede andere Stelle das nächste
// Flugzeug. Zurück geht es überall.
static void tap(int x, int y)
{
    bool title = x >= 0 && x < 260 && y >= 0 && y < 60 && ui.have && ui.st->has_today;
    const char *id = view != V_RADAR || title ? NULL : air_hit(x, y);
    if (id) set_manual(M_SELECTED, id);
    else set_manual(view != V_RADAR ? M_RADAR : title ? M_TODAY : M_NEAREST, "");
    refresh();
}

static void touched(lv_event_t *e)
{
    if (lv_event_get_code(e) == LV_EVENT_LONG_PRESSED) {
        lv_indev_wait_release(lv_indev_active());
        ui_setup_open(true);
    } else {
        lv_point_t p;
        lv_indev_get_point(lv_indev_active(), &p);
        tap(p.x, p.y);
    }
}

// ---------- Schnittstelle ----------
void ui_init(const ui_platform_t *p)
{
    memset(&ui, 0, sizeof ui);
    ui.plat = *p;
    ui.st = lv_malloc_zeroed(sizeof *ui.st);
    LV_ASSERT_MALLOC(ui.st);
    ui.t_start = p->mono_s();
    fr_config_default(&ui.cfg);
    strcpy(ui.msg, "Startet …");

    lv_obj_t *scr = lv_screen_active();
    lv_obj_remove_style_all(scr);
    lv_obj_set_style_bg_color(scr, lv_color_hex(C_MAP), 0);
    lv_obj_set_style_bg_opa(scr, LV_OPA_COVER, 0);
    lv_obj_remove_flag(scr, LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_flag(scr, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_add_event_cb(scr, touched, LV_EVENT_SHORT_CLICKED, NULL);
    lv_obj_add_event_cb(scr, touched, LV_EVENT_LONG_PRESSED, NULL);

    radar = ui_box(scr, 0, 0, UI_W, UI_H);
    radar_create(radar);
    detail = ui_box(scr, 0, 0, UI_W, UI_H);
    lv_obj_set_style_bg_color(detail, lv_color_hex(C_PAPER), 0);
    lv_obj_set_style_bg_opa(detail, LV_OPA_COVER, 0);
    detail_create(detail);
    ui_show(detail, false);
    today = ui_box(scr, 0, 0, UI_W, UI_H);
    lv_obj_set_style_bg_color(today, lv_color_hex(C_PAPER), 0);
    lv_obj_set_style_bg_opa(today, LV_OPA_COVER, 0);
    today_create(today);
    ui_show(today, false);
    setup_create(scr);
    refresh();
    lv_timer_create(tick, 250, NULL);
}

void ui_set_config(const fr_config_t *c) { ui.cfg = *c; }

void ui_set_state(const fr_state_t *s)
{
    *ui.st = *s;
    ui.have = true;
    ui.t_ok = ui.plat.mono_s();
    ui.offset = s->now - ui.t_ok;
    if (manual == M_SELECTED && !s->has_selected && !strcmp(s->asked, ui.sel)) set_manual(M_AUTO, "");   // Flugzeug ist weg
    air_update();
    refresh();
}

void ui_set_message(const char *msg)
{
    snprintf(ui.msg, sizeof ui.msg, "%s", msg);
    refresh();
}

bool ui_set_picture(ui_pic_t which, uint8_t *data, size_t len, const char *url)
{
    static const struct { int w, h; } max[] = {{UI_W, UI_H}, {UI_W, 260}, {203, 58}, {280, 56}};
    int m = which < UI_PIC_ROW ? which : UI_PIC_ROW;      // die Bilder der Tagesseite sind alle gleich gross
    lv_image_header_t h;
    if (len > sizeof h) memcpy(&h, data, sizeof h);
    if (len <= sizeof h || h.magic != LV_IMAGE_HEADER_MAGIC || h.cf != LV_COLOR_FORMAT_RGB565 || !h.w || !h.h ||
        h.w > max[m].w || h.h > max[m].h || h.stride < h.w * 2 || len != sizeof h + (size_t)h.stride * h.h) {
        free(data);
        return false;
    }
    lv_image_dsc_t *d = &ui.pic[which];
    if (ui.pic_mem[which]) lv_image_cache_drop(d);
    free(ui.pic_mem[which]);
    ui.pic_mem[which] = data;
    snprintf(ui.pic_url[which], sizeof ui.pic_url[which], "%s", url);
    d->header = h;
    d->data = data + sizeof h;
    d->data_size = (uint32_t)(len - sizeof h);
    if (which == UI_PIC_MAP) {
        lv_image_set_src(map, d);
    } else if (which >= UI_PIC_ROW) {
        today_pic_changed(which);
    } else {                                // Grösse kann sich geändert haben: Bild neu setzen
        detail_pic_changed(which);
    }
    lv_obj_invalidate(lv_screen_active());
    refresh();
    return true;
}

int ui_brightness(void)
{
    char hm[6];
    if (ui.have && !is_offline()) return ui.st->brightness;
    if (!ui.plat.clock_hm(hm)) return ui.cfg.day_brightness;
    return fr_in_window(hm, ui.cfg.night_from, ui.cfg.night_to) ? ui.cfg.night_brightness : ui.cfg.day_brightness;
}

void ui_selection(char out[12]) { strcpy(out, ui.sel); }

void ui_test_tap(void) { tap(-1000, -1000); }
void ui_test_tap_at(int x, int y) { tap(x, y); }
bool ui_test_detail(void) { return view == V_DETAIL; }
bool ui_test_today(void) { return view == V_TODAY; }
