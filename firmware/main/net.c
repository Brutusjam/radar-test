#include "net.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <time.h>

#include "board.h"
#include "cJSON.h"
#include "esp_app_desc.h"
#include "esp_crt_bundle.h"
#include "esp_event.h"
#include "esp_heap_caps.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_netif_sntp.h"
#include "esp_ota_ops.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "nvs.h"
#include "ota.h"
#include "ui.h"

static const char *TAG = "net";

#define BIT_IP BIT0
#define BIT_LOST BIT1
#define MAX_JSON (512 * 1024)
#define MAX_IMAGE (1024 * 600 * 2 + 64)
#define REFRESH_S (6 * 3600)           // Konfiguration und Karte auf Änderungen prüfen
#define RETRY_PIC_S 60
#define UPDATE_S 3600                  // nach einer neuen Firmware fragen
#define RETRY_UPDATE_S 600             // nach einem Fehler, dann jedes Mal doppelt so lang bis UPDATE_S

typedef struct { enum { CMD_SCAN, CMD_CONNECT } what; char ssid[33], pass[65]; } cmd_t;

static EventGroupHandle_t ev;
static QueueHandle_t cmds;
static volatile int64_t t_alive, t_ok;
static volatile int lost_reason;
static volatile bool on_trial;         // neue Firmware, noch ohne Antwort des Servers
static char base_url[128], device_key[128], wifi_ssid[33], wifi_pass[65];
static esp_http_client_handle_t http;

static int64_t now_s(void) { return esp_timer_get_time() / 1000000; }
int64_t net_alive_s(void) { return t_alive; }
int64_t net_ok_s(void) { return t_ok; }
bool net_on_trial(void) { return on_trial; }

static void message(const char *s)
{
    if (!board_lock()) return;
    ui_set_message(s);
    board_unlock();
}

// ---------- Einstellungen ----------
static bool read_str(nvs_handle_t h, const char *key, char *dst, size_t n)
{
    if (nvs_get_str(h, key, dst, &n) == ESP_OK) return dst[0] != 0;
    dst[0] = 0;
    return false;
}

static bool load_device(void)          // vom PC aufgespielt, siehe tools/provision.py
{
    nvs_handle_t h;
    if (nvs_open_from_partition("fctry", "radar", NVS_READONLY, &h) != ESP_OK) return false;
    bool ok = read_str(h, "url", base_url, sizeof base_url) && read_str(h, "key", device_key, sizeof device_key);
    nvs_close(h);
    size_t n = strlen(base_url);
    if (n && base_url[n - 1] == '/') base_url[n - 1] = 0;
    return ok && !strncmp(base_url, "https://", 8);      // den Schlüssel nie unverschlüsselt schicken
}

static void load_wifi(void)
{
    nvs_handle_t h;
    if (nvs_open("wifi", NVS_READONLY, &h) != ESP_OK) return;
    read_str(h, "ssid", wifi_ssid, sizeof wifi_ssid);
    read_str(h, "pass", wifi_pass, sizeof wifi_pass);
    nvs_close(h);
}

static bool save_wifi(void)
{
    nvs_handle_t h;
    if (nvs_open("wifi", NVS_READWRITE, &h) != ESP_OK) return false;
    bool ok = nvs_set_str(h, "ssid", wifi_ssid) == ESP_OK && nvs_set_str(h, "pass", wifi_pass) == ESP_OK && nvs_commit(h) == ESP_OK;
    nvs_close(h);
    return ok;
}

// ---------- WLAN ----------
static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        lost_reason = ((wifi_event_sta_disconnected_t *)data)->reason;
        xEventGroupClearBits(ev, BIT_IP);
        xEventGroupSetBits(ev, BIT_LOST);
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        xEventGroupClearBits(ev, BIT_LOST);
        xEventGroupSetBits(ev, BIT_IP);
    }
}

static bool online(void) { return xEventGroupGetBits(ev) & BIT_IP; }

static void wifi_init(void)
{
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t c = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&c));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_event, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, NULL));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));      // Zugangsdaten verwaltet diese Datei
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_start());
}

static void wifi_join(const char *ssid, const char *pass)
{
    wifi_config_t c = {0};
    size_t n = strlen(ssid), m = strlen(pass);
    memcpy(c.sta.ssid, ssid, n > 32 ? 32 : n);
    memcpy(c.sta.password, pass, m > 64 ? 64 : m);
    c.sta.threshold.authmode = m ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;     // kein Rückfall auf unsichere Verfahren
    c.sta.pmf_cfg.capable = true;
    c.sta.scan_method = WIFI_ALL_CHANNEL_SCAN;
    c.sta.sort_method = WIFI_CONNECT_AP_BY_SIGNAL;
    esp_wifi_disconnect();
    vTaskDelay(pdMS_TO_TICKS(200));
    xEventGroupClearBits(ev, BIT_IP | BIT_LOST);
    esp_err_t e = esp_wifi_set_config(WIFI_IF_STA, &c);
    if (e == ESP_OK) e = esp_wifi_connect();
    if (e != ESP_OK) {
        ESP_LOGW(TAG, "WLAN: %s", esp_err_to_name(e));
        xEventGroupSetBits(ev, BIT_LOST);
    }
}

static int by_rssi(const void *a, const void *b) { return ((const ui_net_t *)b)->rssi - ((const ui_net_t *)a)->rssi; }

static void do_scan(void)
{
    static wifi_ap_record_t ap[30];
    static ui_net_t nets[30];
    uint16_t n = 30;
    if (!online()) esp_wifi_disconnect();        // ein laufender Verbindungsversuch blockiert die Suche
    esp_err_t e = esp_wifi_scan_start(NULL, true);
    if (e != ESP_OK || esp_wifi_scan_get_ap_records(&n, ap) != ESP_OK) n = 0;
    for (int i = 0; i < n; i++) {
        snprintf(nets[i].ssid, sizeof nets[i].ssid, "%s", (const char *)ap[i].ssid);
        nets[i].rssi = ap[i].rssi;
        nets[i].open = ap[i].authmode == WIFI_AUTH_OPEN;
    }
    qsort(nets, n, sizeof nets[0], by_rssi);
    ESP_LOGI(TAG, "%d WLAN-Netze gefunden (%s)", n, esp_err_to_name(e));
    if (board_lock()) {
        ui_setup_networks(nets, n);
        board_unlock();
    }
}

static void do_connect(const cmd_t *c)
{
    wifi_join(c->ssid, c->pass);
    int tries = 0;
    EventBits_t b = 0;
    for (int64_t end = now_s() + 25; now_s() < end;) {
        b = xEventGroupWaitBits(ev, BIT_IP | BIT_LOST, pdFALSE, pdFALSE, pdMS_TO_TICKS(1000));
        t_alive = now_s();
        if (b & BIT_IP) break;
        if (b & BIT_LOST) {
            if (++tries >= 3) break;
            xEventGroupClearBits(ev, BIT_LOST);
            esp_wifi_connect();
        }
    }
    bool ok = b & BIT_IP;
    const char *msg = "Verbunden";
    if (ok) {
        strcpy(wifi_ssid, c->ssid);
        strcpy(wifi_pass, c->pass);
        if (!save_wifi()) msg = "Verbunden, aber nicht gespeichert";
    } else {
        int r = lost_reason;
        msg = r == WIFI_REASON_NO_AP_FOUND ? "Netz nicht mehr gefunden."
            : r == WIFI_REASON_AUTH_FAIL || r == WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT || r == WIFI_REASON_HANDSHAKE_TIMEOUT
                ? "Keine Anmeldung möglich. Stimmt das Passwort?"
                : "Verbindung nicht möglich, bitte nochmals versuchen.";
        ESP_LOGW(TAG, "Anmeldung fehlgeschlagen, Grund %d", r);
        esp_wifi_disconnect();
    }
    if (board_lock()) {
        ui_setup_result(ok, msg);
        board_unlock();
    }
}

void net_scan(void)
{
    cmd_t c = {.what = CMD_SCAN};
    xQueueSend(cmds, &c, 0);
}

void net_connect(const char *ssid, const char *pass)
{
    cmd_t c = {.what = CMD_CONNECT};
    snprintf(c.ssid, sizeof c.ssid, "%s", ssid);
    snprintf(c.pass, sizeof c.pass, "%s", pass);
    xQueueSend(cmds, &c, 0);
}

// ---------- Server ----------
typedef struct {
    uint8_t *data;
    size_t len, cap, max;
    bool failed;
    char etag[48];
} body_t;

static esp_err_t on_http(esp_http_client_event_t *e)
{
    body_t *b = e->user_data;
    if (!b) return ESP_OK;
    if (e->event_id == HTTP_EVENT_ON_HEADER && !strcasecmp(e->header_key, "ETag")) {
        snprintf(b->etag, sizeof b->etag, "%s", e->header_value);
    } else if (e->event_id == HTTP_EVENT_ON_DATA && !b->failed) {
        size_t need = b->len + (size_t)e->data_len + 1;
        if (need > b->cap) {
            int64_t total = esp_http_client_get_content_length(e->client);
            size_t cap = total > 0 && (size_t)total < b->max ? (size_t)total + 1 : b->cap * 2 + 16384;
            if (cap < need) cap = need;
            uint8_t *p = need > b->max + 1 ? NULL : heap_caps_realloc(b->data, cap, MALLOC_CAP_SPIRAM);
            if (!p) {
                b->failed = true;
                return ESP_FAIL;
            }
            b->data = p;
            b->cap = cap;
        }
        memcpy(b->data + b->len, e->data, (size_t)e->data_len);
        b->len += (size_t)e->data_len;
        b->data[b->len] = 0;
        t_alive = now_s();
    }
    return ESP_OK;
}

// Liefert den HTTP-Status oder -1. Bei 200 gehört b->data dem Aufrufer.
static int request(const char *path, const char *post, const char *etag, body_t *b, size_t max)
{
    *b = (body_t){.max = max};
    char url[320];
    if (path[0] != '/' || snprintf(url, sizeof url, "%s%s", base_url, path) >= (int)sizeof url) return -1;
    if (!http) {
        esp_http_client_config_t c = {
            .url = url, .event_handler = on_http, .crt_bundle_attach = esp_crt_bundle_attach, .timeout_ms = 10000,
            .keep_alive_enable = true, .buffer_size = 4096, .buffer_size_tx = 1024,
            .disable_auto_redirect = true,       // sonst ginge der Schlüssel an eine fremde Adresse mit
            .user_agent = "Flugradar-Display",
        };
        http = esp_http_client_init(&c);
        if (!http) return -1;
        char auth[160];
        snprintf(auth, sizeof auth, "Bearer %s", device_key);
        esp_http_client_set_header(http, "Authorization", auth);
    }
    esp_http_client_set_url(http, url);
    esp_http_client_set_user_data(http, b);
    esp_http_client_set_method(http, post ? HTTP_METHOD_POST : HTTP_METHOD_GET);
    esp_http_client_set_post_field(http, post, post ? (int)strlen(post) : 0);
    if (post) esp_http_client_set_header(http, "Content-Type", "application/json");
    else esp_http_client_delete_header(http, "Content-Type");
    if (etag && etag[0]) esp_http_client_set_header(http, "If-None-Match", etag);
    else esp_http_client_delete_header(http, "If-None-Match");

    esp_err_t e = esp_http_client_perform(http);
    int status = esp_http_client_get_status_code(http);
    int64_t total = esp_http_client_get_content_length(http);
    esp_http_client_set_user_data(http, NULL);
    t_alive = now_s();
    if (e != ESP_OK || b->failed || (status == 200 && total > 0 && (size_t)total != b->len)) {
        ESP_LOGW(TAG, "%s: %s", path, e == ESP_OK ? "unvollständig" : esp_err_to_name(e));
        esp_http_client_cleanup(http);           // beim nächsten Mal frisch verbinden
        http = NULL;
        status = -1;
    }
    if (status != 200) {
        free(b->data);
        b->data = NULL;
    }
    return status;
}

static bool get_config(char *map_url, size_t n)
{
    body_t b;
    fr_config_t c;
    if (request("/api/v1/config", NULL, NULL, &b, 16384) != 200) return false;
    bool ok = b.data && fr_config_parse((char *)b.data, b.len, &c);
    free(b.data);
    if (!ok) return false;
    snprintf(map_url, n, "%s", c.map_url);
    if (board_lock()) {
        ui_set_config(&c);
        board_unlock();
    }
    return true;
}

// true, wenn das Bild da oder unverändert ist
static bool get_picture(ui_pic_t which, const char *url, char *etag, size_t n)
{
    body_t b;
    int st = request(url, NULL, etag, &b, MAX_IMAGE);
    if (st == 304) return true;
    if (st != 200 || !b.data || !board_lock()) {
        if (st == 200) free(b.data);
        return false;
    }
    bool ok = ui_set_picture(which, b.data, b.len, url);
    board_unlock();
    if (ok && etag) snprintf(etag, n, "%s", b.etag);
    if (!ok) ESP_LOGW(TAG, "Bild unbrauchbar: %s", url);
    return ok;
}

// Angetipptes Flugzeug; leer ohne Auswahl oder wenn die Kennung nicht in eine Adresse passt
static void selection(char out[12])
{
    out[0] = 0;
    if (!board_lock()) return;
    ui_selection(out);
    board_unlock();
    for (const char *p = out; *p; p++)
        if (!isalnum((unsigned char)*p) && *p != '~') {
            out[0] = 0;
            return;
        }
}

static int get_state(fr_state_t *st, const char *sel)
{
    body_t b;
    char path[48];
    snprintf(path, sizeof path, "/api/v1/state%s%s", sel[0] ? "?sel=" : "", sel);
    int s = request(path, NULL, NULL, &b, MAX_JSON);
    if (s != 200) return s;
    bool ok = b.data && fr_state_parse((char *)b.data, b.len, st);
    free(b.data);
    if (!ok) return -1;
    snprintf(st->asked, sizeof st->asked, "%s", sel);
    if (board_lock()) {
        ui_set_state(st);
        board_unlock();
    }
    return 200;
}

static void heartbeat(void)
{
    wifi_ap_record_t ap = {0};
    esp_wifi_sta_get_ap_info(&ap);
    char s[320];
    snprintf(s, sizeof s, "{\"fw\":\"%s\",\"fw_failed\":\"%s\",\"uptime_s\":%lld,\"rssi\":%d,\"heap\":%u,\"heap_min\":%u,\"psram\":%u,\"reset\":%d}",
             esp_app_get_description()->version, ota_rolled_back(), (long long)now_s(), ap.rssi,
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL), (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
             (int)esp_reset_reason());
    body_t b;
    if (request("/api/v1/heartbeat", s, NULL, &b, 4096) == 200) free(b.data);
}

static ota_t check_update(void)
{
    body_t b;
    if (request("/api/v1/firmware", NULL, NULL, &b, 4096) != 200) return OTA_FAILED;
    ota_t r = b.data ? ota_offer((char *)b.data, base_url, device_key) : OTA_FAILED;
    free(b.data);
    return r;
}

// ---------- Ablauf ----------
static bool setup_open(void)
{
    if (!board_lock()) return false;
    bool o = ui_setup_is_open();
    board_unlock();
    return o;
}

static void need_picture(ui_pic_t which, const char *url, char have[160], char failed[160], int64_t *retry)
{
    if (!url[0] || !strcmp(url, have) || (!strcmp(url, failed) && now_s() < *retry)) return;
    if (get_picture(which, url, NULL, 0)) {
        snprintf(have, 160, "%s", url);
        failed[0] = 0;
    } else {
        snprintf(failed, 160, "%s", url);
        *retry = now_s() + RETRY_PIC_S;
    }
}

static void task(void *arg)
{
    static char have[UI_PIC_COUNT][160], failed[UI_PIC_COUNT][160], map_etag[48];
    static int64_t retry[UI_PIC_COUNT];
    fr_state_t *st = heap_caps_calloc(1, sizeof *st, MALLOC_CAP_SPIRAM);
    char map_url[128] = "", sel[12], asked[12] = "";
    int64_t next_join = 0, next_refresh = 0, next_state = 0, next_beat = 0, next_map = 0, next_update = 0;
    int update_wait = RETRY_UPDATE_S;
    int backoff = 2, fails = 0;
    bool sntp = false, confirmed = false, have_dev = load_device();
    ESP_ERROR_CHECK(st ? ESP_OK : ESP_ERR_NO_MEM);

    message("WLAN startet …");
    wifi_init();
    load_wifi();
    if (wifi_ssid[0]) message("Verbinde mit dem WLAN …");

    for (;;) {
        cmd_t c;
        t_alive = now_s();
        if (xQueueReceive(cmds, &c, pdMS_TO_TICKS(100))) {
            if (c.what == CMD_SCAN) do_scan();
            else do_connect(&c);
            memset(&c, 0, sizeof c);
            next_join = next_state = 0;
            continue;
        }
        if (setup_open()) continue;
        if (!wifi_ssid[0]) {
            if (board_lock()) {
                ui_setup_open(false);
                board_unlock();
            }
            continue;
        }
        if (!online()) {
            if (now_s() >= next_join) {
                ESP_LOGI(TAG, "Verbinde mit dem WLAN (letzter Grund %d)", lost_reason);
                wifi_join(wifi_ssid, wifi_pass);
                next_join = now_s() + 15 + backoff;
                backoff = backoff < 60 ? backoff * 2 : 60;
                message("Verbinde mit dem WLAN …");
            }
            continue;
        }
        backoff = 2;
        if (!have_dev) {
            message("Gerät noch nicht eingerichtet (Serveradresse und Schlüssel fehlen)");
            vTaskDelay(pdMS_TO_TICKS(2000));
            continue;
        }
        if (!sntp) {
            esp_sntp_config_t sc = ESP_NETIF_SNTP_DEFAULT_CONFIG_MULTIPLE(2, ESP_SNTP_SERVER_LIST("ch.pool.ntp.org", "time.cloudflare.com"));
            sntp = esp_netif_sntp_init(&sc) == ESP_OK;
        }
        if (time(NULL) < 1750000000) {             // ohne Uhrzeit lässt sich kein Zertifikat prüfen
            message("Hole die Uhrzeit …");
            esp_netif_sntp_sync_wait(pdMS_TO_TICKS(1000));
            continue;
        }

        // Neue Firmware. Der Download läuft in Schritten neben der Anzeige her, auch wenn er lange dauert
        if (confirmed && (ota_active() || now_s() >= next_update)) {
            ota_t r = ota_active() ? ota_step() : check_update();
            t_alive = now_s();
            if (r == OTA_RUNNING) t_ok = now_s();          // auch das sind Daten vom Server
            if (r == OTA_READY) {
                ESP_LOGI(TAG, "Neustart mit der neuen Firmware");
                esp_restart();
            } else if (r == OTA_NONE) {
                next_update = now_s() + UPDATE_S;
                update_wait = RETRY_UPDATE_S;
            } else if (r == OTA_FAILED) {
                next_update = now_s() + update_wait;
                update_wait = update_wait * 2 < UPDATE_S ? update_wait * 2 : UPDATE_S;
            }
        }

        selection(sel);
        if (now_s() >= next_state || (!fails && strcmp(sel, asked))) {     // nach dem Antippen gleich fragen
            strcpy(asked, sel);
            int s = get_state(st, sel);
            if (s == 200) {
                t_ok = now_s();
                fails = 0;
                if (!confirmed) confirmed = esp_ota_mark_app_valid_cancel_rollback() == ESP_OK;
                if (confirmed) on_trial = false;
            } else {
                fails = fails < 6 ? fails + 1 : 6;
                message(s == 401 ? "Der Server nimmt den Geräteschlüssel nicht an" : "Server nicht erreichbar, versuche es erneut");
            }
            next_state = now_s() + (fails ? 3 << (fails - 1) : 3);       // bei Störungen bis 96 s Abstand
            if (s != 200) continue;
            const fr_nearest_t *n = st->has_selected ? &st->selected : st->has_nearest ? &st->nearest : NULL;
            if (n) {
                need_picture(UI_PIC_LOGO, n->logo_url, have[UI_PIC_LOGO], failed[UI_PIC_LOGO], &retry[UI_PIC_LOGO]);
                need_picture(UI_PIC_PROFILE, n->img_url, have[UI_PIC_PROFILE], failed[UI_PIC_PROFILE], &retry[UI_PIC_PROFILE]);
            }
            for (int i = 0; i < st->today.n; i++) {
                int k = fr_row_slot(&st->today, i, &have[UI_PIC_ROW], &failed[UI_PIC_ROW]);
                if (k < 0) continue;
                k += UI_PIC_ROW;
                need_picture((ui_pic_t)k, st->today.last[i].pic, have[k], failed[k], &retry[k]);
            }
        }
        if (fails) continue;
        if (now_s() >= next_refresh) next_refresh = now_s() + (get_config(map_url, sizeof map_url) ? REFRESH_S : 60);
        if (map_url[0] && now_s() >= next_map)
            next_map = now_s() + (get_picture(UI_PIC_MAP, map_url, map_etag, sizeof map_etag) ? REFRESH_S : 60);
        if (now_s() >= next_beat) {
            heartbeat();
            next_beat = now_s() + 60;
        }
    }
}

void net_start(void)
{
    ev = xEventGroupCreate();
    cmds = xQueueCreate(4, sizeof(cmd_t));
    t_alive = t_ok = now_s();
    esp_ota_img_states_t s;
    on_trial = esp_ota_get_state_partition(esp_ota_get_running_partition(), &s) == ESP_OK && s == ESP_OTA_IMG_PENDING_VERIFY;
    ESP_ERROR_CHECK(xTaskCreate(task, "net", 12288, NULL, 4, NULL) == pdPASS ? ESP_OK : ESP_ERR_NO_MEM);
}
