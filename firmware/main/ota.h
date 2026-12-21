// Firmware-Updates über das Internet. Läuft in kleinen Schritten im Netzwerk-Task, die Anzeige bleibt dabei aktuell.
#pragma once
#include <stdbool.h>

typedef enum {
    OTA_NONE,        // nichts zu tun
    OTA_RUNNING,     // Daten sind angekommen, ota_step wieder aufrufen
    OTA_STALLED,     // gerade kommt nichts, ota_step wieder aufrufen
    OTA_FAILED,      // abgebrochen und aufgeräumt, die laufende Version bleibt
    OTA_READY,       // geprüft und umgeschaltet, ein Neustart startet die neue Version
} ota_t;

const char *ota_rolled_back(void);       // Version, die beim Start gescheitert ist, sonst ""
ota_t ota_offer(const char *json, const char *base_url, const char *key);    // Antwort von /api/v1/firmware
bool ota_active(void);
ota_t ota_step(void);                    // dauert rund 1 s, bei stockender Verbindung einige Sekunden
