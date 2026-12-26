# Flugradar Erstfeld – Test-Webapp

Server und Browser-Vorschau für das 7-Zoll-Display (1024×600). Der Server holt die Daten, rechnet alles aus und liefert dem Display fertige Antworten. Die Vorschau unter `/preview` zeichnet daraus genau das, was später das ESP32 zeichnen soll. Beim Portieren wird nur die Anzeige ersetzt; der Server bleibt.

## Was drin ist

| Teil | Datei |
|---|---|
| Endpunkte, Zugangsschlüssel | `app/main.py` |
| Berechnung von `/api/v1/state` (Höhe, nächstes Flugzeug, Zeiten, Ansicht, Livery-Stufe) | `app/state.py` |
| Überflüge zählen, Tagesseite, «zum ersten Mal gesehen» | `app/today.py` |
| Pixelbilder für das Display (Karte, Profile, Logos) | `app/render.py` |
| SQLite-Speicher, Geräteschlüssel | `app/store.py`, `app/devices.py` |
| Firmware für die Displays anbieten | `app/firmware.py` |
| Datenquellen: Positionen von adsb.fi und adsb.lol (Reserve), Routen von adsb.lol und adsbdb, QNH von aviationweather.gov | `app/sources.py` |
| Simulierter Verkehr für Tests ohne Internet oder nachts | `app/demo.py` |
| Typnamen, deutsche Städtenamen, Airline-Farben | `app/names.py` |
| 51 massstabsgetreue Profile, neutral, in Musterfarben und mit gezeichneten Liveries | `app/profiles/` |
| Browser-Vorschau | `app/static/` |
| Karte erzeugen | `tools/karte.py` |
| Airliner und Businessjets nach Messpunkten zeichnen | `tools/jets.py` |
| Liveries auf die Profile zeichnen | `tools/liveries.py` |
| Verwandte Typen ableiten (Rumpf verlängern oder kürzen) | `tools/varianten.py` |
| PC-12 aus dem Modellbauplan von Pilatus (PDF, mit Werkslivery) | `tools/pc12_plan.py` |
| PC-21 aus dem Modellbauplan von Pilatus (PDF, Seitenansicht als Rasterbild) | `tools/pc21_plan.py` |
| H125 ohne Vorlage zeichnen | `tools/kleinflugzeuge.py` |
| Privatflugzeuge (Cessna, Piper, Diamond, Cirrus, Robin) zeichnen | `tools/privatflugzeuge.py` |
| Firmware des Displays | `firmware/` |

Die Karte ist ein schieferblaues Relief mit Kantonsgrenzen, Seen, Flüssen und Strassen. `tools/karte.py` erzeugt sie aus offenen Daten des Bundes (© swisstopo, BAFU, ASTRA) und legt sie als `app/static/relief.jpg` und `app/static/map_uri.json` ab. Browser und Display bekommen dasselbe fertige Bild von `/api/v1/bitmap/map`.

Die Detailansicht sagt, wohin man schauen muss, etwa «Im Westen, hoch am Himmel». Das rechnet der Server aus Richtung, Distanz und Höhe über dem Standort (`look_dir`, `look_up`). Auf dem Radar sind nur die nächsten fünf Flugzeuge beschriftet, die übrigen lassen sich antippen.

Ist eine Minute lang kein Flugzeug näher als 40 km, wechselt das Display zur Tagesseite «Heute über Erstfeld»: Zahl der Überflüge, weitestes Reiseziel, grösstes Flugzeug und die letzten fünf Überflüge mit Logo und kleinem Flugzeug. Von Hand öffnet sie das Schild «RADAR» oben links. Als Überflug zählt, was näher als 15 km kommt; nach 10 Minuten Abwesenheit zählt dasselbe Flugzeug neu. Kommt ein Typ oder eine Airline zum ersten Mal so nahe, steht das in der Detailansicht. In den ersten sieben Tagen merkt sich der Server nur, was vorbeikommt, sonst wäre fast alles neu. Lückenlos zählt er nur mit `ALWAYS_POLL=1`.

Die Firmware für das Display liegt in [firmware/](firmware/README.md).

## Endpunkte

| Endpunkt | Zweck |
|---|---|
| `GET /preview` | Vorschau im Browser, mit Umschaltern für Ansicht, Nacht und Datenquelle |
| `GET /api/v1/state` | Kontakte, nächstes Flugzeug, empfohlene Ansicht. `?source=demo` erzwingt Demo-Daten, `?sel=<id>` liefert unter `selected` die Einzelheiten eines angetippten Flugzeugs |
| `GET /api/v1/img/<TYP>_<FARBE>.svg?reg=HB-JCA` | Profilbild, Registrierung auf dem Rumpf |
| `GET /api/v1/config` | Schwellen, Nachtzeiten, Radar-Massstab |
| `GET /api/v1/stats` | Gesehene Kombinationen aus Airline und Typ, mit der Livery-Stufe, die heute greift |
| `GET /api/v1/bitmap/{map,img/…,logo/…,row}.bin` | Fertige Bilder für das Display (LVGL 9, RGB565), mit `.png` zum Anschauen |
| `POST /api/v1/heartbeat` | Lebenszeichen eines Displays |
| `GET /api/v1/devices` | Wann sich welches Display zuletzt gemeldet hat |
| `GET /api/v1/firmware` | Angebotene Firmware mit Grösse, SHA-256 und Adresse der Datei, nur mit Geräteschlüssel |
| `GET /healthz` | Gesundheitscheck für fly.io, ohne Schlüssel |

## Lokal starten

```bash
pip install -r requirements.txt
DATA_SOURCE=demo uvicorn app.main:app --reload --port 8080
# dann http://localhost:8080/preview öffnen
pytest -q
```

Umgebungsvariablen: `DATA_SOURCE` (`live` oder `demo`, Standard `live`), `ACCESS_KEY` (leer = offen), `POLL_S` (Abstand der Abrufe der Positionen, Standard 10 s), `DATA_DIR` (Ordner für SQLite-Datenbank und Firmware-Datei; leer = nur im Arbeitsspeicher), `ALWAYS_POLL=1` (auch ohne Anfragen Daten holen, für die Statistik), `FONT_DIR` (Ordner mit der Schrift Inter; leer = Schriften des Systems).

## Zugang

Ist `ACCESS_KEY` gesetzt, braucht jeder Aufruf den Schlüssel: als Header `Authorization: Bearer <key>`, als Cookie oder einmalig im Link `/preview?key=<key>` (danach merkt sich der Browser den Schlüssel 30 Tage).

Displays bekommen einen eigenen Schlüssel, der einzeln gesperrt werden kann: `python -m app.devices add <name>`.

## Betrieb auf Proxmox

Docker Compose mit Cloudflare Tunnel, Anleitung in [docs/PROXMOX.md](docs/PROXMOX.md).

## Deploy auf fly.io

Jeder Push auf `main` startet `.github/workflows/deploy.yml`: zuerst die Tests, dann `flyctl deploy`. Gebaut wird auf dem Remote-Builder von fly.io.

Einmalig einrichten:

1. Konto bei fly.io anlegen (Zahlungsmittel nötig; eine kleine Maschine, die bei Nichtgebrauch stoppt, kostet wenige Franken im Monat).
2. Token erstellen: im fly.io-Dashboard unter *Account → Access Tokens* (oder auf dem eigenen Rechner mit `fly auth token`).
3. Im GitHub-Repo unter *Settings → Secrets and variables → Actions* zwei Secrets anlegen:
   - `FLY_API_TOKEN`: der Token aus Schritt 2
   - `ACCESS_KEY`: ein selbst gewähltes, langes Passwort für die Vorschau
4. Falls `radar-test-viw9sw` bei fly.io schon vergeben ist: in `fly.toml` einen anderen App-Namen eintragen.
5. Workflow starten (Push auf `main` oder *Actions → Run workflow*). Die App ist danach unter `https://radar-test-viw9sw.fly.dev/preview?key=<ACCESS_KEY>` erreichbar.

## Was getestet werden soll

- Stimmen Höhe, Geschwindigkeit, Distanz und Richtung mit Flightradar24 überein? Höhe auf ± 30 m.
- Wie oft fehlen Routen bei adsb.lol und adsbdb, wie oft sind sie falsch?
- Wie gut treffen die geschätzten Zeiten?
- Wie oft wechselt die Ansicht, und ist die Schwelle von 15 km richtig?
- Welche Kombinationen aus Airline und Typ kommen über Erstfeld am häufigsten vor (`/api/v1/stats`)?
