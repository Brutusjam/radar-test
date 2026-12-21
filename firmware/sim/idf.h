// Was main/ota.c von ESP-IDF braucht, gerade genug für ota_test.c
#pragma once
#include <mbedtls/sha256.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// mbedTLS 2 auf dem PC, 3 in ESP-IDF
#define mbedtls_sha256_starts mbedtls_sha256_starts_ret
#define mbedtls_sha256_update mbedtls_sha256_update_ret
#define mbedtls_sha256_finish mbedtls_sha256_finish_ret

typedef int esp_err_t;
#define ESP_OK 0
#define ESP_FAIL (-1)
#define ESP_ERR_HTTP_EAGAIN 0x7007
#define ESP_LOGI(tag, ...) ((void)(tag), (void)snprintf(NULL, 0, __VA_ARGS__))
#define ESP_LOGW ESP_LOGI
const char *esp_err_to_name(esp_err_t e);
int64_t esp_timer_get_time(void);

#define ESP_IMAGE_HEADER_MAGIC 0xE9
#define ESP_APP_DESC_MAGIC_WORD 0xABCD5432
#define ESP_IMAGE_APPLICATION 1
typedef struct { uint8_t magic, a[11]; uint16_t chip_id; uint8_t b[10]; } esp_image_header_t;
typedef struct { uint32_t addr, len; } esp_image_segment_header_t;
typedef struct { uint32_t magic_word, a[3]; char version[32], project_name[32]; uint8_t b[144]; } esp_app_desc_t;
const esp_app_desc_t *esp_app_get_description(void);
esp_err_t bootloader_common_check_chip_validity(const esp_image_header_t *h, int type);

typedef struct { size_t size; char label[17]; } esp_partition_t;
typedef uint32_t esp_ota_handle_t;
#define OTA_WITH_SEQUENTIAL_WRITES 0xfffffffe
const esp_partition_t *esp_ota_get_last_invalid_partition(void);
const esp_partition_t *esp_ota_get_next_update_partition(const esp_partition_t *p);
esp_err_t esp_ota_get_partition_description(const esp_partition_t *p, esp_app_desc_t *a);
esp_err_t esp_ota_begin(const esp_partition_t *p, size_t n, esp_ota_handle_t *h);
esp_err_t esp_ota_write(esp_ota_handle_t h, const void *data, size_t n);
esp_err_t esp_ota_end(esp_ota_handle_t h);
esp_err_t esp_ota_abort(esp_ota_handle_t h);
esp_err_t esp_ota_set_boot_partition(const esp_partition_t *p);

typedef void *esp_http_client_handle_t;
typedef struct {
    const char *url, *user_agent;
    esp_err_t (*crt_bundle_attach)(void *);
    int timeout_ms, buffer_size, buffer_size_tx;
    bool disable_auto_redirect;
} esp_http_client_config_t;
esp_err_t esp_crt_bundle_attach(void *c);
esp_http_client_handle_t esp_http_client_init(const esp_http_client_config_t *c);
void esp_http_client_cleanup(esp_http_client_handle_t h);
esp_err_t esp_http_client_set_header(esp_http_client_handle_t h, const char *k, const char *v);
esp_err_t esp_http_client_open(esp_http_client_handle_t h, int n);
int64_t esp_http_client_fetch_headers(esp_http_client_handle_t h);
int esp_http_client_get_status_code(esp_http_client_handle_t h);
int esp_http_client_read(esp_http_client_handle_t h, char *buf, int n);
