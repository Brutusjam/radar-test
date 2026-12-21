idf_component_register(SRCS main.c board.c net.c ota.c INCLUDE_DIRS .
    REQUIRES ui nvs_flash esp_wifi esp_netif esp_event esp_http_client esp-tls mbedtls esp_timer app_update esp_app_format bootloader_support
             esp_lcd esp_driver_i2c esp_driver_gpio esp_driver_ledc esp_hw_support json)
