// Flugzeuge über der Karte: Spur, Kurslinie, Symbol, Beschriftung. Entspricht drawAir() der Browser-Vorschau.
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "ui_priv.h"

#define ICON 48
#define RAD(d) ((d) * 0.01745329252f)

typedef struct { float x1, y1, x2, y2; } rect_t;

typedef struct {
    bool used;
    char id[12];
    raster_t img;
    uint32_t col;              // womit das Symbol zuletzt gezeichnet wurde
    int trk, kind;
} icon_t;

static lv_obj_t *layer;
static icon_t *icons;          // ein Platz pro Kontakt
static int icon_of[FR_MAX_CONTACTS];
static float px[FR_MAX_CONTACTS][2];
static bool vis[FR_MAX_CONTACTS];
static bool hidden;

static bool is_near(int i) { return ui.st->has_nearest && !strcmp(ui.st->contacts[i].id, ui.st->nearest.id); }

static void to_px(float x, float y, float *a, float *b)
{
    *a = (float)ui.cfg.cx + x * ui.cfg.px_per_km;
    *b = (float)ui.cfg.cy - y * ui.cfg.px_per_km;
}

// Position seit der letzten Meldung mit Kurs und Geschwindigkeit fortschreiben, höchstens 25 s
static void positions(void)
{
    double now = ui.plat.mono_s() + ui.offset;
    for (int i = 0; i < ui.st->n; i++) {
        const fr_contact_t *c = &ui.st->contacts[i];
        float x = c->x_km, y = c->y_km;
        if (c->has_gs && c->gs_kmh && c->has_trk && !c->ground) {
            float dt = (float)LV_CLAMP(0.0, now - c->t, 25.0), d = (float)c->gs_kmh / 3600 * dt;
            x += d * sinf(RAD(c->trk));
            y += d * cosf(RAD(c->trk));
        }
        to_px(x, y, &px[i][0], &px[i][1]);
        vis[i] = px[i][0] > -40 && px[i][0] < UI_W + 40 && px[i][1] > -40 && px[i][1] < UI_H + 40;
    }
}

// ---------- Zeichenhilfen ----------
static void line(lv_layer_t *l, float x1, float y1, float x2, float y2, uint32_t col, int w, lv_opa_t opa, int dash)
{
    lv_draw_line_dsc_t d;
    lv_draw_line_dsc_init(&d);
    d.p1.x = x1; d.p1.y = y1; d.p2.x = x2; d.p2.y = y2;
    d.color = lv_color_hex(col);
    d.width = w;
    d.opa = opa;
    if (dash) { d.dash_width = dash; d.dash_gap = dash; }
    else d.round_start = d.round_end = 1;
    lv_draw_line(l, &d);
}

static void dashed(lv_layer_t *l, float x1, float y1, float x2, float y2, uint32_t col, lv_opa_t opa)
{
    // LVGL kann Striche nur waagrecht und senkrecht unterteilen, schräge Linien deshalb stückweise
    float dx = x2 - x1, dy = y2 - y1, len = sqrtf(dx * dx + dy * dy);
    for (float s = 0; s < len; s += 8) {
        float e = LV_MIN(s + 4, len);
        line(l, x1 + dx * s / len, y1 + dy * s / len, x1 + dx * e / len, y1 + dy * e / len, col, 1, opa, 0);
    }
}

static void text(lv_layer_t *l, const char *s, const rect_t *r, const lv_font_t *f, uint32_t col, bool right)
{
    static const int8_t off[8][2] = {{-2, 0}, {2, 0}, {0, -2}, {0, 2}, {-1, -1}, {1, -1}, {-1, 1}, {1, 1}};
    lv_draw_label_dsc_t d;
    lv_draw_label_dsc_init(&d);
    d.text = s;
    d.text_local = 1;
    d.font = f;
    d.align = right ? LV_TEXT_ALIGN_RIGHT : LV_TEXT_ALIGN_LEFT;
    d.flag = LV_TEXT_FLAG_EXPAND;
    lv_area_t a = {(int32_t)r->x1, (int32_t)r->y1, (int32_t)r->x2 + 1, (int32_t)r->y2};
    d.color = lv_color_hex(0x11171c);       // dunkler Saum, damit die Schrift auf der Karte lesbar bleibt
    for (int i = 0; i < 8; i++) {
        lv_area_t b = a;
        lv_area_move(&b, off[i][0], off[i][1]);
        lv_draw_label(l, &d, &b);
    }
    d.color = lv_color_hex(col);
    lv_draw_label(l, &d, &a);
}

static int text_w(const char *s, const lv_font_t *f)
{
    lv_point_t p;
    lv_text_get_size(&p, s, f, 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_EXPAND);
    return p.x;
}

// ---------- Beschriftung ----------
static bool overlaps(const rect_t *b, const rect_t *o, int n)
{
    for (int i = 0; i < n; i++)
        if (b->x1 < o[i].x2 && b->x2 > o[i].x1 && b->y1 < o[i].y2 && b->y2 > o[i].y1) return true;
    return false;
}

static rect_t rect_at(float x, float y, float w, float h, bool right)
{
    return right ? (rect_t){x - w, y, x, y + h} : (rect_t){x, y, x + w, y + h};
}

static void labels(lv_layer_t *l)
{
    const fr_state_t *st = ui.st;
    rect_t boxes[FR_MAX_CONTACTS + 2] = {{0, 0, UI_W, 56}, {0, UI_H - 70, UI_W, UI_H}};   // Kopf- und Fusszeile frei halten
    int nb = 2;
    // nächstes zuerst, dann die vom Server bezeichneten, dann der Rest, sofern Platz ist
    for (int pass = 0; pass < 3; pass++) {
        for (int i = 0; i < st->n; i++) {
            const fr_contact_t *c = &st->contacts[i];
            bool near = is_near(i), big = c->label;
            if (!vis[i] || c->ground || pass != (near ? 0 : big ? 1 : 2)) continue;
            char alt[24] = "";
            if (big && c->has_alt) {
                fr_fmt_int(alt, 16, c->alt_m);
                strcat(alt, " m");
            }
            const lv_font_t *f = big ? &fr_mono15b : &fr_mono13b;
            float a = px[i][0], b = px[i][1], off = near ? 24 : 17, h = big ? 34 : 16, up = big ? 14 : 11;
            float w = (float)LV_MAX(text_w(c->cs, f), alt[0] ? text_w(alt, &fr_mono13) : 0);
            const struct { float x, y; bool right; } cand[4] = {
                {a + off, b - up, false}, {a - off, b - up, true}, {a + off, b + 6, false}, {a - off, b + 6, true}};
            rect_t r;
            bool right = false, ok = false;
            for (int k = 0; k < 4 && !ok; k++) {
                r = rect_at(cand[k].x, cand[k].y, w, h, cand[k].right);
                if (r.x1 < 4 || r.x2 > UI_W - 4 || r.y1 < 4 || r.y2 > UI_H - 4 || overlaps(&r, boxes, nb)) continue;
                right = cand[k].right;
                ok = true;
            }
            if (!ok) {
                if (!big) continue;
                right = a + off + w > UI_W - 4;
                r = rect_at(right ? a - off : a + off, LV_CLAMP(60, b - up, UI_H - 76 - h), w, h, right);
            }
            boxes[nb++] = r;
            text(l, c->cs, &r, f, 0xffffff, right);
            if (alt[0]) {
                rect_t r2 = {r.x1, r.y1 + 18, r.x2, r.y2};
                text(l, alt, &r2, &fr_mono13, fr_alt_color(true, c->alt_m), right);
            }
        }
    }
}

static void symbol(lv_layer_t *l, int i)
{
    int a = (int)lroundf(px[i][0]), b = (int)lroundf(px[i][1]);
    if (icon_of[i] < 0) return;
    if (is_near(i)) {
        lv_draw_rect_dsc_t d;
        lv_draw_rect_dsc_init(&d);
        d.radius = LV_RADIUS_CIRCLE;
        d.bg_color = d.border_color = lv_color_white();
        d.bg_opa = 31;
        d.border_width = 2;
        lv_area_t r = {a - 19, b - 19, a + 18, b + 18};
        lv_draw_rect(l, &d, &r);
    }
    lv_draw_image_dsc_t d;
    lv_draw_image_dsc_init(&d);
    d.src = &icons[icon_of[i]].img.dsc;
    lv_area_t r = {a - ICON / 2, b - ICON / 2, a + ICON / 2 - 1, b + ICON / 2 - 1};
    lv_draw_image(l, &d, &r);
}

static void draw(lv_event_t *e)
{
    if (!ui.have || hidden) return;
    lv_layer_t *l = lv_event_get_layer(e);
    const fr_state_t *st = ui.st;
    for (int i = 0; i < st->n; i++) {
        const fr_contact_t *c = &st->contacts[i];
        if (!vis[i]) continue;
        uint32_t col = fr_alt_color(c->has_alt, c->alt_m);
        for (int k = 0; k < c->n_trail; k++) {
            float x1, y1, x2 = px[i][0], y2 = px[i][1];
            to_px(c->trail[k][0], c->trail[k][1], &x1, &y1);
            if (k + 1 < c->n_trail) to_px(c->trail[k + 1][0], c->trail[k + 1][1], &x2, &y2);
            line(l, x1, y1, x2, y2, col, 2, (lv_opa_t)(255 * (0.15f + 0.6f * (float)(k + 1) / (float)c->n_trail)), 0);
        }
        if (c->has_gs && c->gs_kmh && c->has_trk && !c->ground) {
            float d = (float)c->gs_kmh / 60 * ui.cfg.px_per_km;      // eine Minute voraus
            dashed(l, px[i][0], px[i][1], px[i][0] + d * sinf(RAD(c->trk)), px[i][1] - d * cosf(RAD(c->trk)), col, 110);
        }
    }
    for (int i = st->n - 1; i >= 0; i--) if (vis[i] && !is_near(i)) symbol(l, i);      // nahe über fernen
    for (int i = 0; i < st->n; i++) if (vis[i] && is_near(i)) symbol(l, i);
    labels(l);
}

// ---------- Symbole vorbereiten ----------
static void icon_render(icon_t *ic, const fr_contact_t *c, bool near)
{
    uint32_t col = c->ground && !c->heli ? 0x6b7783 : fr_alt_color(c->has_alt, c->alt_m);
    int trk = c->has_trk ? (int)lroundf(c->trk / 3) * 3 : 0, kind = c->heli ? 3 : near ? 2 : c->ground ? 1 : 0;
    if (ic->img.px && ic->col == col && ic->trk == trk && ic->kind == kind) return;
    if (!ic->img.px && !raster_init(&ic->img, ICON)) return;
    ic->col = col; ic->trk = trk; ic->kind = kind;
    raster_clear(&ic->img);
    if (c->heli) raster_heli(&ic->img, (float)trk, col);
    else raster_plane(&ic->img, near ? 1.35f : c->ground ? 0.75f : 1.05f, (float)trk, col, near ? 0xffffff : 0x0b0f13, 1.2f);
    raster_done(&ic->img);
}

void air_update(void)
{
    const fr_state_t *st = ui.st;
    for (int k = 0; k < FR_MAX_CONTACTS; k++) icons[k].used = false;
    for (int i = 0; i < st->n; i++) {           // Symbole behalten ihren Platz, solange das Flugzeug da ist
        icon_of[i] = -1;
        for (int k = 0; k < FR_MAX_CONTACTS; k++) {
            if (!icons[k].used && icons[k].id[0] && !strcmp(icons[k].id, st->contacts[i].id)) {
                icons[k].used = true;
                icon_of[i] = k;
                break;
            }
        }
    }
    for (int i = 0, k = 0; i < st->n; i++) {
        if (icon_of[i] < 0) {
            while (k < FR_MAX_CONTACTS && icons[k].used) k++;
            if (k == FR_MAX_CONTACTS) break;
            icons[k].used = true;
            strcpy(icons[k].id, st->contacts[i].id);
            icon_of[i] = k;
        }
        icon_render(&icons[icon_of[i]], &st->contacts[i], is_near(i));
        if (!icons[icon_of[i]].img.px) icon_of[i] = -1;      // kein Speicher: ohne Symbol weiter
    }
    positions();
    lv_obj_invalidate(layer);
}

void air_tick(bool offline)
{
    if (!ui.have) return;
    hidden = offline;
    positions();
    lv_obj_invalidate(layer);
}

void air_create(lv_obj_t *parent)
{
    icons = lv_malloc_zeroed(sizeof(icon_t) * FR_MAX_CONTACTS);
    LV_ASSERT_MALLOC(icons);
    layer = ui_box(parent, 0, 0, UI_W, UI_H);
    lv_obj_add_event_cb(layer, draw, LV_EVENT_DRAW_MAIN, NULL);
}
