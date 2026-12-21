# Firmware für das Display

Für das Guition **JC1060P470C** (ESP32-P4 mit ESP32-C6 für WLAN, 7 Zoll, 1024×600, Touch). Das Display rechnet nichts selbst: Es holt alle 3 Sekunden `/api/v1/state` und die fertigen Bilder vom Server und zeigt sie an, genau wie die Browser-Vorschau.

| Teil | Ordner |
|---|---|
| Anzeige: Radar, Detailansicht, WLAN-Einrichtung, Auswerten der Serverantworten | `components/ui/` |
| Bildschirm, Touch, Beleuchtung | `main/board.c` |
| WLAN, Uhrzeit, HTTPS zum Server, Lebenszeichen | `main/net.c` |
| Start, Helligkeit, Neustart bei Stillstand | `main/main.c` |
| PC-Simulator der Anzeige | `sim/` |
| Firmware aufspielen | `tools/flash.py` |
| Serveradresse und Schlüssel aufspielen | `tools/provision.py` |

Die Anzeige ist normales C mit LVGL 9.3 und hängt nicht vom Board ab. Der Simulator übersetzt denselben Code für den PC, zeichnet die Bildschirme mit Beispieldaten des Servers als PNG und prüft dabei kaputte Antworten, Bilder und die WLAN-Einrichtung:

```bash
python sim/fixtures.py     # im Hauptordner: Beispieldaten aus dem Server-Code
firmware/sim/run.sh        # Ergebnis in firmware/sim/out/
```

## Übersetzen

Braucht nur Docker. ESP-IDF 5.5.7 kommt als Image von Espressif.

```bash
firmware/build.sh          # Ergebnis in firmware/dist/
firmware/build.sh V1       # für die ältere Ausführung des Bildschirms
firmware/build.sh rev1     # für den älteren Chip, ESP32-P4 vor Revision 3.0
```

## Erstes Aufspielen

1. Auf dem PC einmalig: `pip install esptool esp-idf-nvs-partition-gen`
2. Board per USB-C an den PC. Den Anschluss zeigt der Geräte-Manager unter «Anschlüsse (COM & LPT)», zum Beispiel `COM7`. Es ist der Eintrag, der beim Einstecken neu erscheint; «Bluetooth»-Einträge gehören nicht dazu. Erscheint keiner, das Kabel in die Buchse «USB HIGH SPEED» stecken, nicht in «USB UART».
3. Firmware aufspielen:
   ```bash
   python firmware/tools/flash.py COM7
   ```
4. Auf dem Server einen Geräteschlüssel anlegen: `docker compose exec app python -m app.devices add <name>`. Er wird nur dieses eine Mal angezeigt.
5. Serveradresse und Schlüssel aufspielen. Den Schlüssel fragt das Skript verdeckt ab, er landet weder im Code noch auf GitHub:
   ```bash
   python firmware/tools/provision.py COM7
   ```
6. Am Display das WLAN antippen und das Passwort eingeben. Später öffnet langes Drücken (2 Sekunden) die Einrichtung wieder, etwa für das WLAN beim Aufstellort.

Eine neue Firmware spielt man später mit demselben Befehl wie in Schritt 3 auf. Schlüssel und WLAN bleiben erhalten, weil `flash.py` diese Bereiche nicht anfasst. Ganz leeren lässt sich das Gerät mit `python -m esptool --chip esp32p4 --port COM7 erase_flash`; danach sind alle Schritte nötig.

## Wenn das Bild nicht stimmt

Die Angaben zum Board stammen aus Erfahrungsberichten anderer Besitzer, weil der Hersteller kaum Unterlagen liefert, und laufen so auf einem Board mit ESP32-P4 v3.2 und Bildschirm V2. Bei Abweichungen zuerst diese Einstellungen in `main/Kconfig.projbuild` bzw. per `build.sh` ändern:

| Beobachtung | Änderung |
|---|---|
| Streifen oder eine einfarbige Fläche | andere Ausführung: `build.sh V1` |
| `flash.py` bricht ab mit «requires chip revision» | älterer Chip: `build.sh rev1` |
| Bildschirm bleibt schwarz | `FR_LCD_RST` auf 27 oder 5 |
| Bild steht auf dem Kopf | `FR_ROTATE_180` umschalten |
| Farben vertauscht oder blasse Bänder | `FR_LCD_CLK_MHZ` (52 wie beim Hersteller; mit 48 flackert das Bild am Rand) |

Die serielle Ausgabe zeigt, was beim Start passiert: `python -m esptool` ist dafür nicht nötig, ein beliebiges Terminal mit 115200 Baud auf dem COM-Anschluss genügt.

## Verhalten im Betrieb

- Ohne Verbindung bleibt die Karte stehen. Nach 60 Sekunden ohne neue Daten steht oben «Daten von …», nach 10 Minuten erscheinen eine grosse Uhr und ein Hinweis.
- Hängt das Netzwerk 5 Minuten oder kommen 30 Minuten lang keine Daten, startet das Display selbst neu.
- Nachts dimmt es auf die Helligkeit aus `/api/v1/config`, auch ohne Verbindung zum Server.
- Jede Minute meldet es sich beim Server mit Version, Laufzeit, WLAN-Empfang und freiem Speicher. `/api/v1/devices` zeigt das an.
- Der Schlüssel geht nur über HTTPS hinaus, Weiterleitungen werden nicht befolgt.
- Wer das Gerät in der Hand hat, kann Schlüssel und WLAN-Passwort aus dem Speicher lesen. Den Schlüssel sperrt man dann auf dem Server mit `python -m app.devices remove <name>`.

Platz für Updates über das Internet ist vorgesehen (zwei Firmware-Bereiche, Rücksprung bei einem Fehlstart). Das Herunterladen selbst fehlt noch.
