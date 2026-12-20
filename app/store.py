"""Dauerhafter Speicher (SQLite): Routen und Flugzeuge, Statistik, Geräteschlüssel, Lebenszeichen.

Liegt in DATA_DIR/flugradar.sqlite3. Ohne DATA_DIR nur im Arbeitsspeicher, dann ist nach einem Neustart alles weg.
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
SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (kind TEXT, key TEXT, expires REAL, value TEXT, PRIMARY KEY (kind, key));
CREATE TABLE IF NOT EXISTS combos (site TEXT, combo TEXT, hex TEXT, first_seen REAL, PRIMARY KEY (site, combo, hex));
CREATE TABLE IF NOT EXISTS devices (name TEXT PRIMARY KEY, key_hash TEXT UNIQUE, created REAL, last_seen REAL, last_body TEXT);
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
