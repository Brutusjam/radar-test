"""Holt Beispieldaten für den Simulator aus dem Server-Code (Demo-Quelle, ohne Internet).

Start im Hauptordner des Projekts:  python firmware/sim/fixtures.py
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT))
from fastapi.testclient import TestClient  # noqa: E402
from app import main  # noqa: E402

# Fester Zeitpunkt, denn sim.c tippt auf feste Stellen: SWR1730 ist am nächsten, EDW262 steht bei (887, 251)
time.time = lambda: 1766680039.0

OUT = Path(__file__).parent / 'data'
OUT.mkdir(exist_ok=True)
with TestClient(main.app) as c:
    s = c.get('/api/v1/state?source=demo').json()
    (OUT / 'state.json').write_text(json.dumps(s, ensure_ascii=False), encoding='utf-8')
    (OUT / 'config.json').write_text(c.get('/api/v1/config').text, encoding='utf-8')
    n = s['nearest']
    for name, url in (('map', '/api/v1/bitmap/map.bin'), ('profile', n and n['img_bin']), ('logo', n and n['logo_bin'])):
        if url:
            (OUT / f'{name}.bin').write_bytes(c.get(url).content)
    print(s['count'], 'Kontakte, naechster:', n and (n['cs'], n['kind'], n['type_icao'], n['img_bin']))
