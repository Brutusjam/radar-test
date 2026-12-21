// WLAN-Einrichtung am Touchscreen: Netz antippen, Passwort eingeben, verbinden.
#include <stdio.h>
#include <string.h>

#include "ui_priv.h"

#define MAX_NETS 20

static lv_obj_t *root, *list, *l_status, *page_list, *page_pass, *l_ssid, *ta, *kb, *b_cancel, *b_connect, *l_eye;
static ui_net_t nets[MAX_NETS];
static int n_nets;
static char ssid[33];
static bool busy;
static lv_timer_t *close_timer;

// Schweizer Anordnung; die dritte Ebene enthält alle übrigen ASCII-Zeichen, die in einem Passwort vorkommen können
#define K LV_BUTTONMATRIX_CTRL_POPOVER
#define F (LV_KEYBOARD_CTRL_BUTTON_FLAGS)
static const char *const map_lo[] = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "0", LV_SYMBOL_BACKSPACE, "\n",
    "q", "w", "e", "r", "t", "z", "u", "i", "o", "p", "\n", "a", "s", "d", "f", "g", "h", "j", "k", "l", "\n",
    "ABC", "y", "x", "c", "v", "b", "n", "m", "\n", "1#", "-", "_", " ", ".", ",", LV_SYMBOL_OK, ""};
static const char *const map_up[] = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "0", LV_SYMBOL_BACKSPACE, "\n",
    "Q", "W", "E", "R", "T", "Z", "U", "I", "O", "P", "\n", "A", "S", "D", "F", "G", "H", "J", "K", "L", "\n",
    "abc", "Y", "X", "C", "V", "B", "N", "M", "\n", "1#", "-", "_", " ", ".", ",", LV_SYMBOL_OK, ""};
static const char *const map_sp[] = {"1", "2", "3", "4", "5", "6", "7", "8", "9", "0", LV_SYMBOL_BACKSPACE, "\n",
    "+", "\"", "*", "%", "&", "/", "(", ")", "=", "?", "\n", "!", "#", "$", "@", "'", "^", "~", "`", "|", "\n",
    "abc", "<", ">", "[", "]", "{", "}", "\\", "\n", "ABC", ":", ";", " ", ".", ",", LV_SYMBOL_OK, ""};
static const lv_buttonmatrix_ctrl_t ctrl[] = {K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, F | 3,
    K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2,
    F | 3, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, K | 2, F | 3, K | 2, K | 2, 8, K | 2, K | 2, F | 3};

static void status(const char *s, uint32_t col)
{
    ui_text(l_status, s);
    lv_obj_set_style_text_color(l_status, lv_color_hex(col), 0);
}

static void close_cb(lv_timer_t *t)
{
    LV_UNUSED(t);
    close_timer = NULL;
    ui_show(root, false);
    lv_textarea_set_text(ta, "");          // Passwort nicht im Speicher liegen lassen
}

static void show_list(void)
{
    busy = false;
    lv_textarea_set_text(ta, "");
    ui_show(page_pass, false);
    ui_show(page_list, true);
    lv_obj_clean(list);
    n_nets = 0;
    status("Suche WLAN-Netze …", 0x9aa6b2);
    ui.plat.wifi_scan();
}

static void connect(void)
{
    const char *pw = lv_textarea_get_text(ta);
    size_t len = strlen(pw);
    if (busy) return;
    if (len && (len < 8 || len > 63)) {
        status("Ein WLAN-Passwort hat 8 bis 63 Zeichen.", 0xffb020);
        return;
    }
    busy = true;
    status("Verbinde …", 0x9aa6b2);
    ui.plat.wifi_connect(ssid, pw);
}

static void choose(int i)
{
    if (i < 0 || i >= n_nets || busy) return;
    strcpy(ssid, nets[i].ssid);
    lv_textarea_set_text(ta, "");
    if (nets[i].open) {
        connect();
        return;
    }
    char s[64];
    snprintf(s, sizeof s, "Passwort für «%s»", ssid);
    ui_text(l_ssid, s);
    status("", 0x9aa6b2);
    lv_keyboard_set_mode(kb, LV_KEYBOARD_MODE_TEXT_LOWER);
    ui_show(page_list, false);
    ui_show(page_pass, true);
}

static void on_net(lv_event_t *e) { choose((int)(intptr_t)lv_event_get_user_data(e)); }
static void on_scan(lv_event_t *e) { LV_UNUSED(e); if (!busy) show_list(); }
static void on_back(lv_event_t *e) { LV_UNUSED(e); show_list(); }
static void on_cancel(lv_event_t *e) { LV_UNUSED(e); if (!busy) close_cb(NULL); }
static void on_ready(lv_event_t *e) { LV_UNUSED(e); connect(); }

static void on_eye(lv_event_t *e)
{
    LV_UNUSED(e);
    bool hide = !lv_textarea_get_password_mode(ta);
    lv_textarea_set_password_mode(ta, hide);
    ui_text(l_eye, hide ? "Anzeigen" : "Verbergen");
}

static lv_obj_t *button(lv_obj_t *p, const char *text, int x, int y, int w, uint32_t col, lv_event_cb_t cb)
{
    lv_obj_t *b = ui_box(p, x, y, w, 52);
    lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_style_bg_color(b, lv_color_hex(col), 0);
    lv_obj_set_style_bg_opa(b, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_opa(b, LV_OPA_70, LV_STATE_PRESSED);
    lv_obj_set_style_radius(b, 8, 0);
    lv_obj_add_event_cb(b, cb, LV_EVENT_CLICKED, NULL);
    lv_obj_center(ui_label(b, &fr_sans20, 0xffffff, text));
    return b;
}

void setup_create(lv_obj_t *p)
{
    static lv_font_t kb_font;               // Buchstaben in Inter, Symbole aus der LVGL-Schrift
    kb_font = fr_sans22b;
    kb_font.fallback = &lv_font_montserrat_20;

    root = ui_box(p, 0, 0, UI_W, UI_H);
    lv_obj_add_flag(root, LV_OBJ_FLAG_CLICKABLE);      // Antippen soll nicht die Ansicht dahinter wechseln
    lv_obj_remove_flag(root, LV_OBJ_FLAG_EVENT_BUBBLE);
    lv_obj_set_style_bg_color(root, lv_color_hex(C_RADAR), 0);
    lv_obj_set_style_bg_opa(root, LV_OPA_COVER, 0);
    lv_obj_set_pos(ui_label(root, &fr_sans30b, 0xffffff, "WLAN einrichten"), 40, 24);
    l_status = ui_label(root, &fr_sans20, 0x9aa6b2, "");
    lv_obj_set_pos(l_status, 40, 66);
    b_cancel = button(root, "Abbrechen", 844, 24, 140, 0x2e3740, on_cancel);

    page_list = ui_box(root, 0, 106, UI_W, 494);
    list = ui_box(page_list, 40, 0, 944, 400);
    lv_obj_add_flag(list, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
    lv_obj_set_scroll_dir(list, LV_DIR_VER);
    lv_obj_set_flex_flow(list, LV_FLEX_FLOW_COLUMN);
    lv_obj_set_style_pad_row(list, 8, 0);
    button(page_list, "Neu suchen", 40, 420, 180, 0x2f6d4c, on_scan);

    page_pass = ui_box(root, 0, 106, UI_W, 494);
    l_ssid = ui_label(page_pass, &fr_sans20, 0xffffff, "");
    lv_obj_set_pos(l_ssid, 40, 0);
    ta = lv_textarea_create(page_pass);
    lv_obj_set_pos(ta, 40, 34);
    lv_obj_set_size(ta, 500, 52);
    lv_textarea_set_one_line(ta, true);
    lv_textarea_set_password_mode(ta, true);
    lv_textarea_set_max_length(ta, 63);
    lv_obj_set_style_text_font(ta, &fr_sans20, 0);
    lv_obj_add_state(ta, LV_STATE_FOCUSED);
    lv_obj_t *b = button(page_pass, "Anzeigen", 552, 34, 140, 0x2e3740, on_eye);
    l_eye = lv_obj_get_child(b, 0);
    button(page_pass, "Zurück", 704, 34, 120, 0x2e3740, on_back);
    b_connect = button(page_pass, "Verbinden", 836, 34, 148, 0x2f6d4c, on_ready);
    kb = lv_keyboard_create(page_pass);
    lv_keyboard_set_map(kb, LV_KEYBOARD_MODE_TEXT_LOWER, map_lo, ctrl);
    lv_keyboard_set_map(kb, LV_KEYBOARD_MODE_TEXT_UPPER, map_up, ctrl);
    lv_keyboard_set_map(kb, LV_KEYBOARD_MODE_SPECIAL, map_sp, ctrl);
    lv_obj_set_size(kb, UI_W, 380);
    lv_obj_align(kb, LV_ALIGN_BOTTOM_MID, 0, 0);
    lv_obj_set_style_text_font(kb, &kb_font, 0);
    lv_keyboard_set_textarea(kb, ta);
    lv_obj_add_event_cb(kb, on_ready, LV_EVENT_READY, NULL);
    ui_show(page_pass, false);
    ui_show(root, false);
}

void ui_setup_open(bool can_cancel)
{
    if (close_timer) {
        lv_timer_delete(close_timer);
        close_timer = NULL;
    }
    ui_show(b_cancel, can_cancel);
    ui_show(root, true);
    show_list();
}

bool ui_setup_is_open(void) { return root && !lv_obj_has_flag(root, LV_OBJ_FLAG_HIDDEN); }

void ui_setup_networks(const ui_net_t *in, int n)
{
    if (!ui_setup_is_open() || busy || !lv_obj_has_flag(page_pass, LV_OBJ_FLAG_HIDDEN)) return;
    lv_obj_clean(list);
    n_nets = 0;
    for (int i = 0; i < n && n_nets < MAX_NETS; i++) {       // nach Stärke sortiert; mehrfach sichtbare Netze nur einmal
        bool dup = !in[i].ssid[0];
        for (int k = 0; k < n_nets; k++) dup |= !strcmp(nets[k].ssid, in[i].ssid);
        if (dup) continue;
        nets[n_nets] = in[i];
        lv_obj_t *r = ui_box(list, 0, 0, 930, 58);
        lv_obj_set_style_bg_color(r, lv_color_hex(0x202931), 0);
        lv_obj_set_style_bg_color(r, lv_color_hex(0x2f6d4c), LV_STATE_PRESSED);
        lv_obj_set_style_bg_opa(r, LV_OPA_COVER, 0);
        lv_obj_set_style_radius(r, 8, 0);
        lv_obj_add_flag(r, LV_OBJ_FLAG_CLICKABLE);
        lv_obj_add_event_cb(r, on_net, LV_EVENT_CLICKED, (void *)(intptr_t)n_nets);
        lv_obj_align(ui_label(r, &fr_sans20, 0xffffff, in[i].ssid), LV_ALIGN_LEFT_MID, 18, 0);
        char s[48];
        snprintf(s, sizeof s, "%s%s", in[i].open ? "offen · " : "",
                 in[i].rssi > -60 ? "starkes Signal" : in[i].rssi > -72 ? "mittleres Signal" : "schwaches Signal");
        lv_obj_align(ui_label(r, &fr_sans15, 0x9aa6b2, s), LV_ALIGN_RIGHT_MID, -18, 0);
        n_nets++;
    }
    status(n_nets ? "Tippe dein Netz an." : "Kein WLAN gefunden.", n_nets ? 0x9aa6b2 : 0xffb020);
}

void ui_setup_result(bool ok, const char *msg)
{
    if (!ui_setup_is_open()) return;
    busy = false;
    status(msg, ok ? 0x5fd38d : 0xffb020);
    if (ok && !close_timer) {
        close_timer = lv_timer_create(close_cb, 1500, NULL);
        lv_timer_set_repeat_count(close_timer, 1);
    }
}

void ui_test_select(int i) { choose(i); }
