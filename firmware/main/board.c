// Anschlüsse und Startreihenfolge für das JC1060P470C (siehe README.md), geprüft auf einem Board mit ESP32-P4 v3.2 und Bildschirm V2.
#include "board.h"

#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "driver/ledc.h"
#include "esp_check.h"
#include "esp_lcd_mipi_dsi.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_touch_gt911.h"
#include "esp_ldo_regulator.h"
#include "esp_log.h"
#include "esp_lvgl_port.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#define W 1024
#define H 600
#define PIN_LIGHT 23
#define PIN_SDA 7
#define PIN_SCL 8
#define PIN_TP_RST 22
#define PIN_TP_INT 21

static const char *TAG = "board";

// ---------- Startbefehle des JD9165: {Befehl, Anzahl, Werte} ----------
typedef struct { uint8_t cmd, n, d[14]; } cmd_t;
#if CONFIG_FR_PANEL_V2
static const cmd_t INIT[] = {
    {0x30, 1, {0x00}}, {0xF7, 4, {0x49, 0x61, 0x02, 0x00}},
    {0x30, 1, {0x01}}, {0x04, 1, {0x0C}}, {0x05, 1, {0x08}}, {0x0B, 1, {0x11}}, {0x20, 1, {0x04}}, {0x1F, 1, {0x05}}, {0x23, 1, {0x38}},
    {0x28, 1, {0x18}}, {0x29, 1, {0x29}}, {0x2A, 1, {0x01}}, {0x2B, 1, {0x29}}, {0x2C, 1, {0x01}},
    {0x30, 1, {0x02}}, {0x00, 1, {0x05}}, {0x01, 1, {0x22}}, {0x02, 1, {0x08}}, {0x03, 1, {0x12}}, {0x04, 1, {0x16}}, {0x05, 1, {0x64}},
    {0x06, 1, {0x00}}, {0x07, 1, {0x00}}, {0x08, 1, {0x78}}, {0x09, 1, {0x00}}, {0x0A, 1, {0x04}},
    {0x0B, 11, {0x16, 0x17, 0x0B, 0x0D, 0x0D, 0x0D, 0x11, 0x10, 0x07, 0x07, 0x09}},
    {0x0C, 11, {0x09, 0x1E, 0x1E, 0x1C, 0x1C, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D}},
    {0x0D, 11, {0x0A, 0x05, 0x0B, 0x0D, 0x0D, 0x0D, 0x11, 0x10, 0x06, 0x06, 0x08}},
    {0x0E, 11, {0x08, 0x1F, 0x1F, 0x1D, 0x1D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D}},
    {0x0F, 11, {0x0A, 0x05, 0x0D, 0x0B, 0x0D, 0x0D, 0x11, 0x10, 0x1D, 0x1D, 0x1F}},
    {0x10, 11, {0x1F, 0x08, 0x08, 0x06, 0x06, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D}},
    {0x11, 11, {0x16, 0x17, 0x0D, 0x0B, 0x0D, 0x0D, 0x11, 0x10, 0x1C, 0x1C, 0x1E}},
    {0x12, 11, {0x1E, 0x09, 0x09, 0x07, 0x07, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D}},
    {0x13, 4, {0x00, 0x00, 0x00, 0x00}}, {0x14, 4, {0x00, 0x00, 0x41, 0x41}}, {0x15, 4, {0x00, 0x00, 0x00, 0x00}}, {0x17, 1, {0x00}},
    {0x18, 1, {0x85}}, {0x19, 2, {0x06, 0x09}}, {0x1A, 2, {0x05, 0x08}}, {0x1B, 2, {0x0A, 0x04}}, {0x26, 1, {0x00}}, {0x27, 1, {0x00}},
    {0x30, 1, {0x06}},
    {0x12, 14, {0x3F, 0x25, 0x27, 0x35, 0x1D, 0x1B, 0x1B, 0x1A, 0x18, 0x0A, 0x2A, 0x21, 0x19, 0x30}},
    {0x13, 14, {0x3F, 0x26, 0x27, 0x35, 0x1E, 0x1C, 0x1C, 0x1A, 0x18, 0x0B, 0x2A, 0x21, 0x19, 0x30}},
    {0x30, 1, {0x0A}}, {0x02, 1, {0x4F}}, {0x0B, 1, {0x40}},
    {0x30, 1, {0x0D}}, {0x0D, 1, {0x04}}, {0x10, 1, {0x05}}, {0x11, 1, {0x0C}}, {0x12, 1, {0x05}}, {0x13, 1, {0x0C}},
    {0x30, 1, {0x00}},
};
#else
static const cmd_t INIT[] = {
    {0x30, 1, {0x00}}, {0xF7, 4, {0x49, 0x61, 0x02, 0x00}},
    {0x30, 1, {0x01}}, {0x04, 1, {0x0C}}, {0x05, 1, {0x00}}, {0x06, 1, {0x00}}, {0x0B, 1, {0x11}}, {0x17, 1, {0x00}}, {0x20, 1, {0x04}},
    {0x1F, 1, {0x05}}, {0x23, 1, {0x00}}, {0x25, 1, {0x19}}, {0x28, 1, {0x18}}, {0x29, 1, {0x04}}, {0x2A, 1, {0x01}}, {0x2B, 1, {0x04}},
    {0x2C, 1, {0x01}},
    {0x30, 1, {0x02}}, {0x01, 1, {0x22}}, {0x03, 1, {0x12}}, {0x04, 1, {0x00}}, {0x05, 1, {0x64}}, {0x0A, 1, {0x08}},
    {0x0B, 11, {0x0A, 0x1A, 0x0B, 0x0D, 0x0D, 0x11, 0x10, 0x06, 0x08, 0x1F, 0x1D}},
    {0x0C, 11, {0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D}},
    {0x0D, 11, {0x16, 0x1B, 0x0B, 0x0D, 0x0D, 0x11, 0x10, 0x07, 0x09, 0x1E, 0x1C}},
    {0x0E, 11, {0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D}},
    {0x0F, 11, {0x16, 0x1B, 0x0D, 0x0B, 0x0D, 0x11, 0x10, 0x1C, 0x1E, 0x09, 0x07}},
    {0x10, 11, {0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D}},
    {0x11, 11, {0x0A, 0x1A, 0x0D, 0x0B, 0x0D, 0x11, 0x10, 0x1D, 0x1F, 0x08, 0x06}},
    {0x12, 11, {0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D, 0x0D}},
    {0x14, 4, {0x00, 0x00, 0x11, 0x11}}, {0x18, 1, {0x99}},
    {0x30, 1, {0x06}},
    {0x12, 14, {0x36, 0x2C, 0x2E, 0x3C, 0x38, 0x35, 0x35, 0x32, 0x2E, 0x1D, 0x2B, 0x21, 0x16, 0x29}},
    {0x13, 14, {0x36, 0x2C, 0x2E, 0x3C, 0x38, 0x35, 0x35, 0x32, 0x2E, 0x1D, 0x2B, 0x21, 0x16, 0x29}},
    {0x30, 1, {0x0A}}, {0x02, 1, {0x4F}}, {0x0B, 1, {0x40}}, {0x12, 1, {0x3E}}, {0x13, 1, {0x78}},
    {0x30, 1, {0x0D}}, {0x0D, 1, {0x04}}, {0x10, 1, {0x0C}}, {0x11, 1, {0x0C}}, {0x12, 1, {0x0C}}, {0x13, 1, {0x0C}},
    {0x30, 1, {0x00}},
};
#endif

static void wait_ms(int ms) { vTaskDelay(pdMS_TO_TICKS(ms)); }

static void output(int pin, int level)
{
    gpio_config_t c = {.pin_bit_mask = 1ULL << pin, .mode = GPIO_MODE_OUTPUT};
    ESP_ERROR_CHECK(gpio_config(&c));
    gpio_set_level(pin, level);
}

// ---------- Beleuchtung ----------
static void light_init(void)
{
    ledc_timer_config_t t = {.speed_mode = LEDC_LOW_SPEED_MODE, .duty_resolution = LEDC_TIMER_10_BIT, .timer_num = LEDC_TIMER_0,
                             .freq_hz = 20000, .clk_cfg = LEDC_AUTO_CLK};
    ESP_ERROR_CHECK(ledc_timer_config(&t));
    ledc_channel_config_t c = {.gpio_num = PIN_LIGHT, .speed_mode = LEDC_LOW_SPEED_MODE, .channel = LEDC_CHANNEL_0,
                               .timer_sel = LEDC_TIMER_0, .duty = 0};
    ESP_ERROR_CHECK(ledc_channel_config(&c));
}

void board_backlight(int percent)
{
    percent = percent < 0 ? 0 : percent > 100 ? 100 : percent;
    ledc_set_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0, (uint32_t)percent * 1023 / 100);
    ledc_update_duty(LEDC_LOW_SPEED_MODE, LEDC_CHANNEL_0);
}

// ---------- Bildschirm ----------
static lv_display_t *display_init(void)
{
    static esp_ldo_channel_handle_t ldo;
    esp_ldo_channel_config_t lc = {.chan_id = 3, .voltage_mv = 2500};
    ESP_ERROR_CHECK(esp_ldo_acquire_channel(&lc, &ldo));
    wait_ms(120);

    esp_lcd_dsi_bus_handle_t bus;
    // ohne Taktquelle: ESP-IDF wählt sie passend, der Chip ab Revision 3.0 braucht eine andere als der ältere
    esp_lcd_dsi_bus_config_t bc = {.bus_id = 0, .num_data_lanes = 2, .lane_bit_rate_mbps = 750};
    ESP_ERROR_CHECK(esp_lcd_new_dsi_bus(&bc, &bus));
    esp_lcd_panel_io_handle_t io;
    esp_lcd_dbi_io_config_t ic = {.virtual_channel = 0, .lcd_cmd_bits = 8, .lcd_param_bits = 8};
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_dbi(bus, &ic, &io));

    output(CONFIG_FR_LCD_RST, 1);
    wait_ms(5);
    gpio_set_level(CONFIG_FR_LCD_RST, 0);
    wait_ms(10);
    gpio_set_level(CONFIG_FR_LCD_RST, 1);
    wait_ms(120);

    esp_lcd_panel_handle_t panel;
    esp_lcd_dpi_panel_config_t pc = {
        .dpi_clk_src = MIPI_DSI_DPI_CLK_SRC_DEFAULT,
        .dpi_clock_freq_mhz = CONFIG_FR_LCD_CLK_MHZ,
        .pixel_format = LCD_COLOR_PIXEL_FORMAT_RGB565,
        .num_fbs = 1,
        .video_timing = {.h_size = W, .v_size = H, .hsync_back_porch = 136, .hsync_pulse_width = 24, .hsync_front_porch = 160,
                         .vsync_back_porch = 21, .vsync_pulse_width = 2, .vsync_front_porch = 12},
        .flags.use_dma2d = true,
    };
    ESP_ERROR_CHECK(esp_lcd_new_panel_dpi(bus, &pc, &panel));
    ESP_ERROR_CHECK(esp_lcd_panel_init(panel));      // Bildstrom zuerst, dann die Startbefehle

    for (size_t i = 0; i < sizeof INIT / sizeof INIT[0]; i++)
        ESP_ERROR_CHECK(esp_lcd_panel_io_tx_param(io, INIT[i].cmd, INIT[i].d, INIT[i].n));
    const uint8_t rgb565 = 0x55, madctl = 0;
    ESP_ERROR_CHECK(esp_lcd_panel_io_tx_param(io, 0x3A, &rgb565, 1));
    ESP_ERROR_CHECK(esp_lcd_panel_io_tx_param(io, 0x36, &madctl, 1));
    ESP_ERROR_CHECK(esp_lcd_panel_io_tx_param(io, 0x20, NULL, 0));       // keine Umkehrung der Farben
    ESP_ERROR_CHECK(esp_lcd_panel_io_tx_param(io, 0x11, NULL, 0));       // aufwachen
    wait_ms(120);
    ESP_ERROR_CHECK(esp_lcd_panel_io_tx_param(io, 0x29, NULL, 0));       // Anzeige ein
    wait_ms(20);

    lvgl_port_display_cfg_t dc = {
        .io_handle = io, .panel_handle = panel, .buffer_size = W * 120, .double_buffer = true, .hres = W, .vres = H,
        .color_format = LV_COLOR_FORMAT_RGB565, .flags = {.buff_spiram = true, .sw_rotate = true}};
    lvgl_port_display_dsi_cfg_t dsi = {.flags.avoid_tearing = false};
    return lvgl_port_add_disp_dsi(&dc, &dsi);
}

// ---------- Touch: ohne ihn läuft die Anzeige trotzdem ----------
static void touch_init(lv_display_t *disp)
{
    i2c_master_bus_handle_t i2c;
    i2c_master_bus_config_t bc = {.i2c_port = I2C_NUM_0, .sda_io_num = PIN_SDA, .scl_io_num = PIN_SCL, .clk_source = I2C_CLK_SRC_DEFAULT,
                                  .glitch_ignore_cnt = 7, .flags.enable_internal_pullup = true};
    ESP_ERROR_CHECK(i2c_new_master_bus(&bc, &i2c));

    output(PIN_TP_INT, 0);             // INT tief beim Loslassen von RST: Adresse 0x5D
    output(PIN_TP_RST, 0);
    wait_ms(20);
    gpio_set_level(PIN_TP_RST, 1);
    wait_ms(10);
    gpio_set_direction(PIN_TP_INT, GPIO_MODE_INPUT);
    wait_ms(100);

    uint8_t addr = 0;
    for (int i = 0; i < 6 && !addr; i++) {
        uint8_t a = i % 2 ? ESP_LCD_TOUCH_IO_I2C_GT911_ADDRESS_BACKUP : ESP_LCD_TOUCH_IO_I2C_GT911_ADDRESS;
        if (i2c_master_probe(i2c, a, 100) == ESP_OK) addr = a;
        else if (i % 2) wait_ms(300);
    }
    if (!addr) {
        ESP_LOGE(TAG, "Touch antwortet nicht");
        return;
    }
    esp_lcd_panel_io_handle_t io;
    esp_lcd_panel_io_i2c_config_t ic = ESP_LCD_TOUCH_IO_I2C_GT911_CONFIG();
    ic.dev_addr = addr;
    ic.scl_speed_hz = 400000;
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_i2c(i2c, &ic, &io));
    esp_lcd_touch_handle_t tp;
    esp_lcd_touch_config_t tc = {.x_max = W, .y_max = H, .rst_gpio_num = GPIO_NUM_NC, .int_gpio_num = GPIO_NUM_NC};
    if (esp_lcd_touch_new_i2c_gt911(io, &tc, &tp) != ESP_OK) {
        ESP_LOGE(TAG, "Touch lässt sich nicht starten");
        return;
    }
    lvgl_port_touch_cfg_t lt = {.disp = disp, .handle = tp};
    lv_indev_t *in = lvgl_port_add_touch(&lt);
    if (in && board_lock()) {
        lv_indev_set_long_press_time(in, 2000);      // so lange halten öffnet die WLAN-Einrichtung
        board_unlock();
    }
    ESP_LOGI(TAG, "Touch bereit, Adresse 0x%02x", addr);
}

bool board_lock(void) { return lvgl_port_lock(0); }
void board_unlock(void) { lvgl_port_unlock(); }

void board_init(void)
{
    light_init();
    lvgl_port_cfg_t pc = ESP_LVGL_PORT_INIT_CONFIG();
    pc.task_stack = 16384;
    ESP_ERROR_CHECK(lvgl_port_init(&pc));
    lv_display_t *disp = display_init();
    ESP_ERROR_CHECK(disp ? ESP_OK : ESP_FAIL);
#if CONFIG_FR_ROTATE_180
    if (board_lock()) {
        lv_display_set_rotation(disp, LV_DISPLAY_ROTATION_180);
        board_unlock();
    }
#endif
    touch_init(disp);
}
