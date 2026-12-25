"""Dauerhafter Speicher (SQLite): Routen und Flugzeuge, Statistik, Geräteschlüssel, Lebenszeichen, Firmware-Angebot.

Liegt in DATA_DIR/flugradar.sqlite3, die Firmware-Datei daneben in DATA_DIR/firmware/. Ohne DATA_DIR nur im Arbeitsspeicher, dann ist nach einem Neustart alles weg.
"""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

DEVICE_RE = re.compile(r'^[a-z0-9][a-z0-9-]{1,31}$')
PASSES_KEEP_S = 30 * 86400      # ältere Überflüge werden beim Start gelöscht
SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (kind TEXT, key TEXT, expires REAL, value TEXT, PRIMARY KEY (kind, key));
CREATE TABLE IF NOT EXISTS combos (site TEXT, combo TEXT, hex TEXT, first_seen REAL, PRIMARY KEY (site, combo, hex));
CREATE TABLE IF NOT EXISTS passes (site TEXT, hex TEXT, start REAL, last REAL, data TEXT, PRIMARY KEY (site, hex, start));
CREATE TABLE IF NOT EXISTS firsts (site TEXT, kind TEXT, key TEXT, first_seen REAL, PRIMARY KEY (site, kind, key));
CREATE TABLE IF NOT EXISTS devices (name TEXT PRIMARY KEY, key_hash TEXT UNIQUE, created REAL, last_seen REAL, last_body TEXT);
CREATE TABLE IF NOT EXISTS firmware (id INTEGER PRIMARY KEY CHECK (id = 1), version TEXT, size INTEGER, sha256 TEXT, created REAL);
"""


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def db_path() -> str:
    d = os.environ.get('DATA_DIR', '')
    if not d:
        return ':memory:'
    Path(d).mkdir(parents=True, exist_ok=True)
    return str(Path(d) / 'flugradar.sqlite3')


class Store:
    def __init__(self, path: str = ':memory:'):
        self.path = path
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=5)
        if path != ':memory:':
            self.db.execute('PRAGMA journal_mode=WAL')
            self.db.execute('PRAGMA synchronous=NORMAL')
        self.db.executescript(SCHEMA)
        self._q('DELETE FROM cache WHERE expires < ?', time.time())

    def _q(self, sql: str, *args) -> list:
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def close(self):
        with self.lock:
            self.db.close()

    # ---------- Zwischenspeicher für Routen und Flugzeuge ----------
    def cache_get(self, kind: str, key: str) -> tuple[float, object] | None:
        r = self._q('SELECT expires, value FROM cache WHERE kind=? AND key=? AND expires>?', kind, key, time.time())
        return (r[0][0], json.loads(r[0][1])) if r else None

    def cache_put(self, kind: str, key: str, value, expires: float):
        self._q('INSERT OR REPLACE INTO cache VALUES (?,?,?,?)', kind, key, expires, json.dumps(value))

    def cache_purge(self):
        self._q('DELETE FROM cache WHERE expires < ?', time.time())

    # ---------- Statistik ----------
    def combos(self, site: str) -> list[tuple[str, str]]:
        return self._q('SELECT combo, hex FROM combos WHERE site=?', site)

    def combo_add(self, site: str, combo: str, hex_id: str):
        self._q('INSERT OR IGNORE INTO combos VALUES (?,?,?,?)', site, combo, hex_id, time.time())

    # ---------- Überflüge im Nahbereich ----------
    def passes(self, site: str, since: float) -> list[dict]:
        self._q('DELETE FROM passes WHERE last < ?', time.time() - PASSES_KEEP_S)
        return [json.loads(r[0]) for r in self._q('SELECT data FROM passes WHERE site=? AND last>=? ORDER BY start', site, since)]

    def pass_put(self, site: str, p: dict):
        self._q('INSERT OR REPLACE INTO passes VALUES (?,?,?,?,?)', site, p['hex'], p['start'], p['last'], json.dumps(p))

    def firsts(self, site: str) -> list[tuple[str, str, float]]:
        return self._q('SELECT kind, key, first_seen FROM firsts WHERE site=?', site)

    def first_add(self, site: str, kind: str, key: str, ts: float):
        self._q('INSERT OR IGNORE INTO firsts VALUES (?,?,?,?)', site, kind, key, ts)

    # ---------- Geräte ----------
    def device_add(self, name: str) -> str:
        """Legt ein Gerät an und gibt den Schlüssel zurück. Gespeichert wird nur sein Hash."""
        if not DEVICE_RE.match(name):
            raise ValueError('Name: 2 bis 32 Zeichen, nur a-z, 0-9 und Bindestrich')
        key = secrets.token_urlsafe(32)
        try:
            self._q('INSERT INTO devices (name, key_hash, created) VALUES (?,?,?)', name, _hash(key), time.time())
        except sqlite3.IntegrityError:
            raise ValueError(f'Gerät «{name}» gibt es schon') from None
        return key

    def device_remove(self, name: str) -> bool:
        return bool(self._q('DELETE FROM devices WHERE name=? RETURNING name', name))

    def device_by_key(self, key: str) -> str | None:
        r = self._q('SELECT name FROM devices WHERE key_hash=?', _hash(key)) if key else []
        return r[0][0] if r else None

    def device_seen(self, name: str, body: dict | None):
        self._q('UPDATE devices SET last_seen=?, last_body=? WHERE name=?', time.time(), json.dumps(body), name)

    def devices(self) -> list[dict]:
        return [{'name': n, 'created': c, 'last_seen': s, 'last_body': json.loads(b) if b else None}
                for n, c, s, b in self._q('SELECT name, created, last_seen, last_body FROM devices ORDER BY name')]

    # ---------- Firmware für die Displays ----------
    def _firmware_file(self, sha256: str) -> Path:
        return Path(self.path).parent / 'firmware' / f'{sha256}.bin'

    def firmware_set(self, version: str, data: bytes) -> dict:
        """Bietet diese Firmware an. Erst liegt die Datei vollständig da, dann wechselt das Angebot."""
        if self.path == ':memory:':
            raise ValueError('Ohne DATA_DIR lässt sich keine Firmware ablegen')
        sha = hashlib.sha256(data).hexdigest()
        f = self._firmware_file(sha)
        f.parent.mkdir(exist_ok=True)
        tmp = f.with_suffix('.tmp')
        tmp.write_bytes(data)
        os.replace(tmp, f)
        self._q('INSERT OR REPLACE INTO firmware VALUES (1,?,?,?,?)', version, len(data), sha, time.time())
        self._firmware_tidy(f)
        return self.firmware()

    def firmware_remove(self) -> bool:
        gone = bool(self._q('DELETE FROM firmware RETURNING id'))
        if self.path != ':memory:':
            self._firmware_tidy(None)
        return gone

    def _firmware_tidy(self, keep: Path | None):
        for f in self._firmware_file('x').parent.glob('*'):
            if f != keep:
                try:
                    f.unlink()
                except OSError:      # wird gerade ausgeliefert (nur unter Windows ein Hindernis)
                    pass

    def firmware(self) -> dict | None:
        """Das aktuelle Angebot, None ohne Angebot oder wenn die Datei fehlt."""
        r = self._q('SELECT version, size, sha256, created FROM firmware')
        if not r:
            return None
        v, size, sha, created = r[0]
        f = self._firmware_file(sha)
        if not f.is_file() or f.stat().st_size != size:
            return None
        return {'version': v, 'size': size, 'sha256': sha, 'created': created, 'file': f}
