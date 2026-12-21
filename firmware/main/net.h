// WLAN, Uhrzeit und Verbindung zum Server. Läuft in einem eigenen Task und füttert die Anzeige.
#pragma once
#include <stdbool.h>
#include <stdint.h>

void net_start(void);
// Aufträge aus der WLAN-Einrichtung, kehren sofort zurück
void net_scan(void);
void net_connect(const char *ssid, const char *pass);
int64_t net_alive_s(void);       // wann der Task zuletzt weiterlief (Sekunden seit Start)
int64_t net_ok_s(void);          // letzte gültige Antwort des Servers
bool net_on_trial(void);         // neue Firmware, die noch keine Antwort des Servers bekommen hat
