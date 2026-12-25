// Tagesseite «Heute über Erstfeld» für ruhige Zeiten. Die Texte kommen fertig vom Server.
#include <stdio.h>
#include <string.h>

#include "ui_priv.h"

#define X0 40                  // Seitenrand
#define XR (UI_W - 40)
#define FAR_X 258             // bündig mit den Flugzeugen darunter
#define BIG_X 620
#define FACT_W 342
#define LIST_Y 230
#define ROW_H 64
#define TXT_X 440              // rechts neben Uhrzeit und Bild
#define TXT_W 300
#define ROUTE_X 756

static lv_obj_t *l_site, *l_live, *l_num, *l_cap, *far_t, *far_s, *big_t, *big_s, *l_none;
static struct { lv_obj_t *box, *clock, *pic, *title, *type, *route; } rows[FR_MAX_LAST];

static void fact(lv_obj_t *p, int x, const char *cap, lv_obj_t **t, lv_obj_t **s)
{
    lv_obj_set_pos(ui_label(p, &fr_sans15, 0x6d6b64, cap), x, 68);
    *t = ui_dotted(p, &fr_sans30b, C_INK, x, 90, FACT_W);
    *s = ui_dotted(p, &fr_sans15, 0x3c3b37, x, 130, FACT_W);
}

void today_create(lv_obj_t *p)
{
    l_site = ui_label(p, &fr_sans15, 0x64625c, "");
    lv_obj_set_pos(l_site, X0, 24);
    l_live = ui_label(p, &fr_sans15, 0x64625c, "");
    lv_obj_align(l_live, LV_ALIGN_TOP_RIGHT, -X0, 24);

    l_num = ui_label(p, &fr_num52, C_INK, "0");
    lv_obj_set_pos(l_num, X0, 64);
    l_cap = ui_label(p, &fr_sans15, 0x6d6b64, "");
    lv_obj_set_pos(l_cap, X0, 130);
    fact(p, FAR_X, "Weitestes Reiseziel", &far_t, &far_s);
    fact(p, BIG_X, "Grösstes Flugzeug", &big_t, &big_s);

    lv_obj_set_pos(ui_label(p, &fr_sans15, 0x6d6b64, "Zuletzt vorbeigekommen"), X0, LIST_Y - 28);
    for (int i = 0; i < FR_MAX_LAST; i++) {
        lv_obj_t *b = ui_box(p, 0, LIST_Y + i * ROW_H, UI_W, ROW_H);
        lv_obj_t *line = ui_box(b, X0, 0, XR - X0, 1);
        lv_obj_set_style_bg_opa(line, LV_OPA_COVER, 0);
        lv_obj_set_style_bg_color(line, lv_color_hex(0xd9d7cf), 0);
        rows[i].box = b;
        rows[i].clock = ui_label(b, &fr_mono20b, C_INK, "");
        lv_obj_align(rows[i].clock, LV_ALIGN_LEFT_MID, X0, 0);
        rows[i].pic = lv_image_create(b);
        lv_obj_set_pos(rows[i].pic, X0 + 88, 4);
        rows[i].title = ui_dotted(b, &fr_sans22b, C_INK, TXT_X, 8, TXT_W);
        rows[i].type = ui_dotted(b, &fr_sans15, 0x6d6b64, TXT_X, 36, TXT_W);
        rows[i].route = ui_dotted(b, &fr_sans20, C_INK, ROUTE_X, 20, XR - ROUTE_X);
    }
    l_none = ui_label(p, &fr_sans20, 0x6d6b64, "Heute ist noch kein Flugzeug vorbeigekommen.");
    lv_obj_set_pos(l_none, X0, LIST_Y + 20);
}

void today_pic_changed(ui_pic_t which)
{
    for (int i = 0; i < FR_MAX_LAST; i++)
        if (lv_image_get_src(rows[i].pic) == &ui.pic[which]) lv_image_set_src(rows[i].pic, &ui.pic[which]);
}

static void row_pic(lv_obj_t *o, const char *url)
{
    const lv_image_dsc_t *d = NULL;
    for (int k = UI_PIC_ROW; k < UI_PIC_COUNT; k++)
        if (url[0] && ui.pic_mem[k] && !strcmp(ui.pic_url[k], url)) d = &ui.pic[k];
    ui_show(o, d != NULL);                 // noch nicht geladen: Platz bleibt leer
    if (d && lv_image_get_src(o) != d) lv_image_set_src(o, d);
}

void today_head(const char *site, const char *live)
{
    char s[64];
    snprintf(s, sizeof s, "Heute über %s", site);
    ui_text(l_site, s);
    ui_text(l_live, live);
}

void today_update(const fr_today_t *t)
{
    char s[100];
    snprintf(s, sizeof s, "%d", t->count);
    ui_text(l_num, s);
    ui_text(l_cap, t->count == 1 ? "Überflug" : "Überflüge");
    ui_text(far_t, t->far_title[0] ? t->far_title : "–");
    ui_text(far_s, t->far_sub);
    ui_text(big_t, t->big_title[0] ? t->big_title : "–");
    ui_text(big_s, t->big_sub);
    ui_show(l_none, t->n == 0);
    for (int i = 0; i < FR_MAX_LAST; i++) {
        ui_show(rows[i].box, i < t->n);
        if (i >= t->n) continue;
        bool first = t->last[i].first;
        row_pic(rows[i].pic, t->last[i].pic);
        ui_text(rows[i].clock, t->last[i].clock);
        ui_text(rows[i].title, t->last[i].title);
        snprintf(s, sizeof s, "%s%s", t->last[i].type, first ? " · zum ersten Mal" : "");
        ui_text(rows[i].type, s);
        lv_obj_set_style_text_font(rows[i].type, first ? &fr_sans15b : &fr_sans15, 0);
        lv_obj_set_style_text_color(rows[i].type, lv_color_hex(first ? C_NEW : 0x6d6b64), 0);
        ui_text(rows[i].route, t->last[i].route);
    }
}
