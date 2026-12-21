// Flugradar Erstfeld: Display mit ESP32-P4. Rechnen tut der Server, hier wird nur angezeigt.
#include <stdlib.h>
#include <time.h>

#include "board.h"
#include "esp_app_desc.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "net.h"
#include "nvs_flash.h"
#include "ui.h"

#define HANG_S 300                     // Netzwerk-Task steht still
#define NO_DATA_S 1800                 // so lange keine Daten trotz eingerichtetem WLAN

static const char *TAG = "main";

static double mono(void) { return (double)esp_timer_get_time() / 1e6; }

static bool clock_hm(char out[6])
{
    time_t t = time(NULL);
    struct tm tm;
    if (t < 1750000000) return false;
    localtime_r(&t, &tm);
    strftime(out, 6, "%H:%M", &tm);
    return true;
}

// Das Display steht bei jemandem, der es nicht neu starten soll: bei Stillstand macht es das selbst
static void guard(void *arg)
{
    int64_t now = esp_timer_get_time() / 1000000;
    if (now - net_alive_s() > HANG_S) {
        ESP_LOGE(TAG, "Netzwerk steht still, Neustart");
        esp_restart();
    }
}

void app_main(void)
{
    ESP_LOGI(TAG, "Flugradar %s", esp_app_get_description()->version);
    setenv("TZ", "CET-1CEST,M3.5.0,M10.5.0/3", 1);
    tzset();
    esp_err_t e = nvs_flash_init();
    if (e == ESP_ERR_NVS_NO_FREE_PAGES || e == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        e = nvs_flash_init();
    }
    ESP_ERROR_CHECK(e);
    if (nvs_flash_init_partition("fctry") != ESP_OK) ESP_LOGW(TAG, "Gerätedaten fehlen");

    board_init();
    if (board_lock()) {
        ui_init(&(ui_platform_t){.mono_s = mono, .clock_hm = clock_hm, .wifi_scan = net_scan, .wifi_connect = net_connect});
        board_unlock();
    }
    net_start();

    esp_timer_handle_t t;
    ESP_ERROR_CHECK(esp_timer_create(&(esp_timer_create_args_t){.callback = guard, .name = "guard"}, &t));
    ESP_ERROR_CHECK(esp_timer_start_periodic(t, 30 * 1000000));

    vTaskDelay(pdMS_TO_TICKS(300));    // erstes Bild fertig zeichnen, dann Licht an
    int level = 0;
    for (;;) {
        bool setup = false;
        int want = level;
        if (board_lock()) {
            setup = ui_setup_is_open();
            want = setup ? 80 : ui_brightness();
            board_unlock();
        }
        if (level != want) {           // weicher Übergang zwischen Tag und Nacht
            level += want > level ? 1 : -1;
            board_backlight(level);
        }
        if (setup && !net_on_trial()) {
            // während der Einrichtung zählt die Zeit ohne Daten nicht. Ausser nach einem Update:
            // findet die neue Firmware das WLAN nicht mehr, führt nur ein Neustart zur alten zurück
        } else if (esp_timer_get_time() / 1000000 - net_ok_s() > NO_DATA_S && esp_timer_get_time() / 1000000 > NO_DATA_S) {
            ESP_LOGE(TAG, "Lange keine Daten, Neustart");
            esp_restart();
        }
        vTaskDelay(pdMS_TO_TICKS(level == want ? 500 : 15));
    }
}
