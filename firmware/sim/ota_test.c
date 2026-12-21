// Prüft main/ota.c auf dem PC mit nachgebautem Server und Flash: Was darf umschalten und was nicht?
#include <assert.h>
#include "idf.h"
#include "../main/ota.c"

// ---------- nachgebautes Gerät ----------
static uint8_t file[20000], flash[20000];
static size_t file_len, sent, written, cut;     // cut: danach reisst die Verbindung ab
static int status, stall, chunk, booted, opened;
static int64_t length;
static bool open_ota, corrupt, rolled;
static char old_version[32], seen_url[320], seen_auth[160];
static const esp_partition_t part = {.size = sizeof flash, .label = "ota_1"};
static const esp_app_desc_t me = {.magic_word = ESP_APP_DESC_MAGIC_WORD, .version = "alt", .project_name = "flugradar"};

const esp_app_desc_t *esp_app_get_description(void) { return &me; }
const char *esp_err_to_name(esp_err_t e) { return e ? "Fehler" : "ok"; }
int64_t esp_timer_get_time(void) { static int64_t t; return t += 1000; }
const esp_partition_t *esp_ota_get_next_update_partition(const esp_partition_t *p) { (void)p; return &part; }
const esp_partition_t *esp_ota_get_last_invalid_partition(void) { return rolled ? &part : NULL; }
esp_err_t esp_ota_get_partition_description(const esp_partition_t *p, esp_app_desc_t *a)
{
    (void)p;
    strcpy(a->version, old_version);
    return ESP_OK;
}
esp_err_t bootloader_common_check_chip_validity(const esp_image_header_t *h, int type) { (void)type; return h->chip_id == 18 ? ESP_OK : ESP_FAIL; }
esp_err_t esp_ota_begin(const esp_partition_t *p, size_t n, esp_ota_handle_t *h)
{
    assert(p == &part && n == OTA_WITH_SEQUENTIAL_WRITES && !open_ota);
    open_ota = true;
    written = 0;
    *h = 7;
    return ESP_OK;
}
esp_err_t esp_ota_write(esp_ota_handle_t h, const void *data, size_t n)
{
    assert(h == 7 && open_ota && written + n <= sizeof flash);
    memcpy(flash + written, data, n);
    written += n;
    return ESP_OK;
}
esp_err_t esp_ota_abort(esp_ota_handle_t h) { assert(h == 7 && open_ota); open_ota = false; return ESP_OK; }
esp_err_t esp_ota_end(esp_ota_handle_t h) { assert(h == 7 && open_ota); open_ota = false; return corrupt ? ESP_FAIL : ESP_OK; }
esp_err_t esp_ota_set_boot_partition(const esp_partition_t *p) { assert(p == &part && !open_ota); booted++; return ESP_OK; }

esp_err_t esp_crt_bundle_attach(void *c) { (void)c; return ESP_OK; }
esp_http_client_handle_t esp_http_client_init(const esp_http_client_config_t *c)
{
    assert(c->crt_bundle_attach && c->disable_auto_redirect && !strncmp(c->url, "https://", 8));
    strcpy(seen_url, c->url);
    opened++;
    return &status;
}
void esp_http_client_cleanup(esp_http_client_handle_t h) { assert(h); opened--; }
esp_err_t esp_http_client_set_header(esp_http_client_handle_t h, const char *k, const char *v) { (void)h; (void)k; strcpy(seen_auth, v); return ESP_OK; }
esp_err_t esp_http_client_open(esp_http_client_handle_t h, int n) { (void)h; (void)n; sent = 0; return ESP_OK; }
int64_t esp_http_client_fetch_headers(esp_http_client_handle_t h) { (void)h; return length; }
int esp_http_client_get_status_code(esp_http_client_handle_t h) { (void)h; return status; }
int esp_http_client_read(esp_http_client_handle_t h, char *buf, int n)
{
    (void)h;
    if (stall) { stall--; return -ESP_ERR_HTTP_EAGAIN; }
    if (sent >= cut) return -1;
    size_t m = file_len - sent;
    if (m > (size_t)n) m = (size_t)n;
    if (m > (size_t)chunk) m = (size_t)chunk;
    memcpy(buf, file + sent, m);
    sent += m;
    return (int)m;
}

// ---------- Prüfungen ----------
static char offer[600];
static void reset(void)                // brauchbare Firmware «neu» und passendes Angebot
{
    uint8_t sum[32];
    char hex[65];
    for (size_t i = 0; i < sizeof file; i++) file[i] = (uint8_t)(i * 7 + i / 256);
    head_t h = {.image = {.magic = 0xE9, .chip_id = 18}, .app = {.magic_word = ESP_APP_DESC_MAGIC_WORD, .version = "neu", .project_name = "flugradar"}};
    memcpy(file, &h, sizeof h);
    file_len = 13000;
    length = (int64_t)file_len;
    cut = sizeof file;
    status = 200;
    chunk = 1000;
    stall = booted = 0;
    corrupt = rolled = bad_known = false;
    bad[0] = 0;
    mbedtls_sha256_context c;
    mbedtls_sha256_init(&c);
    mbedtls_sha256_starts(&c, 0);
    mbedtls_sha256_update(&c, file, file_len);
    mbedtls_sha256_finish(&c, sum);
    for (int i = 0; i < 32; i++) sprintf(hex + 2 * i, "%02x", sum[i]);
    snprintf(offer, sizeof offer, "{\"version\":\"neu\",\"size\":%zu,\"sha256\":\"%s\",\"url\":\"/api/v1/firmware/x.bin\"}", file_len, hex);
}

static ota_t run(void)
{
    ota_t r = ota_offer(offer, "https://radar.test", "schluessel");
    for (int i = 0; i < 200 && (r == OTA_RUNNING || r == OTA_STALLED); i++) r = ota_step();
    assert(!ota_active() && !opened && !open_ota);       // in jedem Fall aufgeräumt
    assert(booted == (r == OTA_READY));
    return r;
}

static void change(const char *from, const char *to)
{
    char *p = strstr(offer, from), tail[600];
    assert(p);
    strcpy(tail, p + strlen(from));
    strcpy(p, to);
    strcat(offer, tail);
}

#define CHECK(what, want) do { ota_t r_ = run(); printf("%-52s %s\n", what, r_ == (want) ? "ok" : "FALSCH"); assert(r_ == (want)); } while (0)

int main(void)
{
    head_t *h = (head_t *)file;
    reset(); CHECK("neue Version", OTA_READY);
    assert(written == file_len && !memcmp(file, flash, file_len));
    assert(!strcmp(seen_url, "https://radar.test/api/v1/firmware/x.bin") && !strcmp(seen_auth, "Bearer schluessel"));
    reset(); length = 0; CHECK("ohne Längenangabe des Servers", OTA_READY);
    reset(); stall = MAX_STALLS - 1; CHECK("stockende Verbindung", OTA_READY);
    reset(); chunk = 1; CHECK("Byte für Byte", OTA_READY);

    reset(); change("\"neu\"", "\"alt\""); CHECK("gleiche Version", OTA_NONE);
    reset(); change("\"neu\"", "null"); CHECK("kein Angebot", OTA_NONE);
    reset(); rolled = true; strcpy(old_version, "neu"); CHECK("zurückgerollte Version", OTA_NONE);
    CHECK("zurückgerollte Version, nächste Nachfrage", OTA_NONE);
    reset(); rolled = true; strcpy(old_version, "aelter"); CHECK("andere Version nach einem Rücksprung", OTA_READY);

    written = 0;
    reset(); h->image.chip_id = 9; CHECK("anderer Chip", OTA_FAILED);
    reset(); strcpy(h->app.project_name, "blink"); CHECK("anderes Projekt", OTA_FAILED);
    reset(); strcpy(h->app.version, "neuer"); CHECK("andere Version in der Datei", OTA_FAILED);
    reset(); h->image.magic = 0; CHECK("keine Firmware-Datei", OTA_FAILED);
    reset(); status = 302; CHECK("Weiterleitung", OTA_FAILED);
    reset(); length = 12999; CHECK("andere Grösse", OTA_FAILED);
    reset(); change("13000", "30000"); CHECK("zu gross für den Bereich", OTA_FAILED);
    reset(); change("13000", "\"13000\""); CHECK("unbrauchbares Angebot", OTA_FAILED);
    reset(); change("\"/api", "\"https://fremd.test/api"); CHECK("fremde Adresse", OTA_FAILED);
    assert(written == 0);                                // bis hier wurde der Flash nicht angefasst

    reset(); file[12000] ^= 1; CHECK("falsche Prüfsumme", OTA_FAILED);
    reset(); cut = 9000; CHECK("Verbindung reisst ab", OTA_FAILED);
    reset(); CHECK("danach neuer Versuch", OTA_READY);
    reset(); stall = MAX_STALLS; CHECK("es kommt nichts mehr", OTA_FAILED);
    reset(); corrupt = true; CHECK("Flash fehlerhaft", OTA_FAILED);
    reset(); strcpy(offer, "kein JSON"); CHECK("Antwort ohne JSON", OTA_NONE);
    return 0;
}
