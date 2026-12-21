#include "ota.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#include "bootloader_common.h"
#include "cJSON.h"
#include "esp_app_desc.h"
#include "esp_app_format.h"
#include "esp_crt_bundle.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_ota_ops.h"
#include "esp_timer.h"
#include "mbedtls/sha256.h"

static const char *TAG = "ota";

#define BLOCK 4096                     // ein Sektor im Flash
#define STEP_US 1000000
#define READ_MS 5000
#define MAX_STALLS 12                  // so oft hintereinander READ_MS ohne ein einziges Byte: aufgeben

typedef struct {
    esp_image_header_t image;
    esp_image_segment_header_t segment;
    esp_app_desc_t app;
} head_t;                              // so beginnt jede Firmware-Datei
_Static_assert(sizeof(head_t) <= BLOCK && offsetof(head_t, app) == 32, "Aufbau der Firmware-Datei");

static struct {
    esp_http_client_handle_t http;
    const esp_partition_t *part;
    esp_ota_handle_t ota;              // gilt, sobald got > 0
    mbedtls_sha256_context sha;
    uint8_t *buf;
    size_t size, got, fill;            // Grösse, im Flash, im Puffer
    int stalls;
    char version[32], sha256[65];
} d;

static char bad[32];
static bool bad_known;

// Das weiss der Bootloader: Er merkt sich in otadata, welcher Bereich nicht bis zur Bestätigung kam
const char *ota_rolled_back(void)
{
    if (!bad_known) {
        esp_app_desc_t a;
        const esp_partition_t *p = esp_ota_get_last_invalid_partition();
        if (p && esp_ota_get_partition_description(p, &a) == ESP_OK) {
            snprintf(bad, sizeof bad, "%.31s", a.version);
            ESP_LOGW(TAG, "Version %s ist beim Start gescheitert und wird nicht nochmals geladen", bad);
        }
        bad_known = true;
    }
    return bad;
}

bool ota_active(void) { return d.buf; }

static void cleanup(void)
{
    if (d.http) esp_http_client_cleanup(d.http);
    mbedtls_sha256_free(&d.sha);
    free(d.buf);
    memset(&d, 0, sizeof d);
}

static ota_t fail(const char *why)
{
    ESP_LOGW(TAG, "Update auf %s abgebrochen nach %u von %u Bytes: %s", d.version, (unsigned)d.got, (unsigned)d.size, why);
    if (d.got) esp_ota_abort(d.ota);
    cleanup();
    return OTA_FAILED;
}

ota_t ota_offer(const char *json, const char *base_url, const char *key)
{
    if (ota_active()) return OTA_RUNNING;
    char url[320] = "", auth[160];
    double size = 0;
    memset(&d, 0, sizeof d);
    cJSON *o = cJSON_Parse(json);
    const char *ver = cJSON_GetStringValue(cJSON_GetObjectItem(o, "version"));
    const char *sum = cJSON_GetStringValue(cJSON_GetObjectItem(o, "sha256"));
    const char *path = cJSON_GetStringValue(cJSON_GetObjectItem(o, "url"));
    const cJSON *n = cJSON_GetObjectItem(o, "size");
    bool any = ver && ver[0];
    bool ok = any && strlen(ver) < sizeof d.version && sum && strlen(sum) == 64 && cJSON_IsNumber(n) && path && path[0] == '/'
              && !strncmp(base_url, "https://", 8) && snprintf(url, sizeof url, "%s%s", base_url, path) < (int)sizeof url;
    if (ok) {
        strcpy(d.version, ver);
        strcpy(d.sha256, sum);
        size = n->valuedouble;
    }
    cJSON_Delete(o);
    if (!any) return OTA_NONE;
    if (!ok) {
        ESP_LOGW(TAG, "Angebot des Servers unbrauchbar");
        return OTA_FAILED;
    }
    if (!strcmp(d.version, esp_app_get_description()->version) || !strcmp(d.version, ota_rolled_back())) return OTA_NONE;

    mbedtls_sha256_init(&d.sha);
    d.part = esp_ota_get_next_update_partition(NULL);
    if (!d.part || size < BLOCK || size > d.part->size) return fail("Grösse passt nicht");
    d.size = (size_t)size;
    d.buf = malloc(BLOCK);
    esp_http_client_config_t c = {
        .url = url, .crt_bundle_attach = esp_crt_bundle_attach, .timeout_ms = READ_MS, .buffer_size = 4096, .buffer_size_tx = 1024,
        .disable_auto_redirect = true,           // sonst ginge der Schlüssel an eine fremde Adresse mit
        .user_agent = "Flugradar-Display",
    };
    d.http = d.buf ? esp_http_client_init(&c) : NULL;
    if (!d.http || mbedtls_sha256_starts(&d.sha, 0)) return fail("zu wenig Speicher");
    snprintf(auth, sizeof auth, "Bearer %s", key);
    esp_http_client_set_header(d.http, "Authorization", auth);
    if (esp_http_client_open(d.http, 0) != ESP_OK) return fail("keine Verbindung");
    int64_t len = esp_http_client_fetch_headers(d.http);
    if (len < 0 || esp_http_client_get_status_code(d.http) != 200) return fail("Datei nicht erhalten");
    if (len > 0 && len != (int64_t)d.size) return fail("andere Grösse als angekündigt");
    ESP_LOGI(TAG, "Lade Version %s, %u Bytes, nach %s", d.version, (unsigned)d.size, d.part->label);
    return OTA_RUNNING;
}

// Vor dem ersten Schreiben: Ist das unsere Firmware, für diesen Chip und in der angekündigten Version?
static const char *check_head(void)
{
    head_t h;
    const esp_app_desc_t *me = esp_app_get_description();
    memcpy(&h, d.buf, sizeof h);
    if (h.image.magic != ESP_IMAGE_HEADER_MAGIC || h.app.magic_word != ESP_APP_DESC_MAGIC_WORD) return "keine Firmware-Datei";
    if (bootloader_common_check_chip_validity(&h.image, ESP_IMAGE_APPLICATION) != ESP_OK) return "für einen anderen Chip";
    if (strncmp(h.app.project_name, me->project_name, sizeof h.app.project_name)) return "anderes Projekt";
    // sonst würde sie nach dem Neustart wieder als «andere Version» gelten und endlos neu geladen
    if (strncmp(h.app.version, d.version, sizeof h.app.version)) return "andere Version als angekündigt";
    return NULL;
}

static ota_t finish(void)
{
    uint8_t sum[32];
    char hex[65];
    if (mbedtls_sha256_finish(&d.sha, sum)) return fail("Prüfsumme nicht berechnet");
    for (int i = 0; i < 32; i++) snprintf(hex + 2 * i, 3, "%02x", sum[i]);
    if (strcasecmp(hex, d.sha256)) return fail("Prüfsumme stimmt nicht");
    esp_err_t e = esp_ota_end(d.ota);            // liest alles aus dem Flash zurück und prüft es nochmals
    d.got = 0;                                   // die OTA-Sitzung ist damit in jedem Fall zu
    if (e == ESP_OK) e = esp_ota_set_boot_partition(d.part);
    if (e != ESP_OK) return fail(esp_err_to_name(e));
    ESP_LOGI(TAG, "Version %s ist bereit", d.version);
    cleanup();
    return OTA_READY;
}

ota_t ota_step(void)
{
    if (!ota_active()) return OTA_NONE;
    for (int64_t end = esp_timer_get_time() + STEP_US; esp_timer_get_time() < end;) {
        size_t rest = d.size - d.got, want = rest < BLOCK ? rest : BLOCK;
        int n = esp_http_client_read(d.http, (char *)d.buf + d.fill, (int)(want - d.fill));
        if (n == -ESP_ERR_HTTP_EAGAIN) return ++d.stalls < MAX_STALLS ? OTA_STALLED : fail("es kommt nichts mehr");
        if (n <= 0) return fail("Verbindung getrennt");
        d.stalls = 0;
        d.fill += (size_t)n;
        if (d.fill < want) continue;
        if (!d.got) {
            const char *why = check_head();
            if (why) return fail(why);
            // löscht laufend statt alles auf einmal, und vergisst eine früher gescheiterte Version
            esp_err_t e = esp_ota_begin(d.part, OTA_WITH_SEQUENTIAL_WRITES, &d.ota);
            if (e != ESP_OK) return fail(esp_err_to_name(e));
            bad[0] = 0;
        }
        esp_err_t e = esp_ota_write(d.ota, d.buf, d.fill);
        d.got += d.fill;
        d.fill = 0;
        if (e != ESP_OK) return fail(esp_err_to_name(e));
        if (mbedtls_sha256_update(&d.sha, d.buf, want)) return fail("Prüfsumme nicht berechnet");
        if (d.got % (512 * 1024) == 0) ESP_LOGI(TAG, "%u von %u KB", (unsigned)(d.got / 1024), (unsigned)(d.size / 1024));
        if (d.got == d.size) return finish();
    }
    return OTA_RUNNING;
}
