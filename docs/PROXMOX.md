# Flugradar auf Proxmox

Der Server läuft in einem eigenen LXC mit Docker. Das Display steht in einem anderen Netz und erreicht ihn über einen Cloudflare Tunnel. Der Tunnel wird von innen nach aussen aufgebaut: Am Router ist keine Portfreigabe nötig.

```
Display (ESP32-P4) ──HTTPS──► Cloudflare ◄──Tunnel── cloudflared ──► app (FastAPI) ──► SQLite
                                                     └────── LXC auf Proxmox ──────┘
```

Voraussetzung für den Tunnel ist eine eigene Domain, deren DNS bei Cloudflare liegt. Cloudflare entschlüsselt die Verbindung an seinem Rand und leitet sie verschlüsselt durch den Tunnel weiter, könnte die Daten also mitlesen. Für öffentliche Flugdaten ist das unkritisch.

## 1. LXC anlegen

| Einstellung | Wert |
|---|---|
| Vorlage | Debian 13 |
| Unprivilegiert | ja |
| Features | `nesting=1`, `keyctl=1` (für Docker) |
| CPU / RAM / Disk | 2 Kerne / 1 GB / 8 GB |
| Netz | feste IP oder feste DHCP-Zuweisung |
| Optionen | Start beim Booten: ja |

Im Container Docker nach der [offiziellen Anleitung für Debian](https://docs.docker.com/engine/install/debian/) installieren.

## 2. Server starten

```bash
git clone https://github.com/Brutusjam/radar-test.git /opt/flugradar
cd /opt/flugradar
cp .env.example .env && chmod 600 .env
nano .env                       # ACCESS_KEY eintragen
docker compose up -d --build
curl http://127.0.0.1:8080/healthz
```

Der Port ist absichtlich nur im LXC selbst offen, nicht im Heimnetz.

## 3. Cloudflare Tunnel

1. Im Cloudflare-Dashboard unter *Zero Trust → Networks → Tunnels* einen Tunnel vom Typ *Cloudflared* anlegen.
2. Den Token kopieren und in `.env` als `TUNNEL_TOKEN` eintragen.
3. Im Tunnel einen *Public Hostname* anlegen, zum Beispiel `radar.<domain>`, mit dem Dienst `http://app:8080`.
4. Starten: `docker compose --profile tunnel up -d --build`
5. Prüfen: `https://radar.<domain>/healthz` antwortet, `/preview` verlangt den Schlüssel.

**Bot-Schutz:** *Bot Fight Mode* kann das Display aussperren, weil es keine Browser-Prüfung lösen kann. Für diese Domain ausschalten, falls das Display 403 erhält.

**Empfohlen:** `/preview` zusätzlich mit *Cloudflare Access* schützen (Anmeldung per E-Mail-Code). `/api/` dabei nicht einschliessen, sonst kommt das Display nicht mehr durch.

## 4. Schlüssel für das Display

```bash
docker compose exec app python -m app.devices add display-1     # zeigt den Schlüssel einmal an
docker compose exec app python -m app.devices list
docker compose exec app python -m app.devices remove display-1  # sperrt das Gerät sofort
```

Ein Geräteschlüssel gilt nur für `/api/` und nur im Header `Authorization: Bearer …`. Gespeichert ist nur sein Hash.

## 5. Betrieb

- **Aktualisieren:** `git pull && docker compose --profile tunnel up -d --build`
- **Protokoll:** `docker compose logs -f app`
- **Displays überwachen:** `GET /api/v1/devices` mit dem `ACCESS_KEY` zeigt pro Gerät, vor wie vielen Sekunden es sich gemeldet hat (`age_s`).
- **Sichern:** Das normale Proxmox-Backup des LXC genügt, es enthält Datenbank und `.env`.

## Ablauf auf dem Display

1. WLAN verbinden, dann **zuerst die Uhrzeit per NTP holen**. Ohne richtige Zeit scheitert die Prüfung des Zertifikats, zum Beispiel nach einem Stromausfall.
2. `GET /api/v1/config`, dann die Karte von `map_bin` laden.
3. Alle `poll_s` Sekunden `GET /api/v1/state`. Positionen dazwischen mit `trk` und `gs_kmh` weiterrechnen.
4. Ändert sich `nearest.img_bin` oder `nearest.logo_bin`, das Bild laden. Mit `If-None-Match` antwortet der Server 304, wenn es unverändert ist.
5. Jede Minute `POST /api/v1/heartbeat`, zum Beispiel `{"fw": "0.1", "rssi": -61, "uptime_s": 3600}` (höchstens 4 KB).

Die `.bin`-Bilder sind LVGL-9-Bilder: 12 Byte `lv_image_header_t`, danach RGB565 little-endian. Dieselbe Adresse mit `.png` zeigt das Bild im Browser.

| Bild | Grösse | Daten |
|---|---|---|
| Karte | 1024 × 600 | 1,2 MB, einmal beim Start |
| Profil | bis 840 × 250 | 0,4 MB |
| Logo | bis 203 × 58 | bis 24 KB |
