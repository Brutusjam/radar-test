"""Firmware-Updates für die Displays: Ablegen, Angebot, Auslieferung."""
import hashlib
import io
import struct

import pytest
from fastapi.testclient import TestClient

from app import firmware
from test_container import app_main  # noqa: F401


def image(version='abc1234', project='flugradar', chip=18, size=9000):
    b = bytearray(size)
    b[0], b[23] = 0xE9, 1
    struct.pack_into('<H', b, 12, chip)
    struct.pack_into('<I', b, 32, 0xABCD5432)
    b[48:48 + len(version)] = version.encode()
    b[80:80 + len(project)] = project.encode()
    return bytes(b) + hashlib.sha256(b).digest()


def test_parse():
    assert firmware.parse(image()) == 'abc1234'
    good = image()
    for bad, why in ((b'', 'keine Firmware'), (b'x' * 5000, 'keine Firmware'), (image(chip=9), 'anderen Chip'),
                     (image(project='blink'), 'anderen Projekt'), (image(version=''), 'anderen Projekt'),
                     (good[:-100], 'unvollständig'), (good[:5000] + b'x' + good[5001:], 'beschädigt'),
                     (image(size=firmware.MAX_SIZE), 'grösser')):
        with pytest.raises(ValueError, match=why):
            firmware.parse(bad)


def test_offer_and_download(app_main):  # noqa: F811
    st = app_main.store
    h = {'Authorization': f"Bearer {st.device_add('display-1')}"}
    a, b = image('v1'), image('v2')
    sha = hashlib.sha256(a).hexdigest()
    with TestClient(app_main.app) as c:
        assert c.get('/api/v1/firmware').status_code == 401
        assert c.get('/api/v1/firmware', headers={'Authorization': 'Bearer geheim123'}).status_code == 403
        assert c.get('/api/v1/firmware', headers=h).json() == {'version': None, 'size': None, 'sha256': None, 'url': None}

        st.firmware_set('v1', a)
        r = c.get('/api/v1/firmware', headers=h)
        o = r.json()
        assert o == {'version': 'v1', 'size': len(a), 'sha256': sha, 'url': f'/api/v1/firmware/{sha}.bin'}
        assert 'no-store' in r.headers['cache-control']
        r = c.get(o['url'], headers=h)
        assert r.content == a and r.headers['content-length'] == str(len(a))
        assert 'no-store' in r.headers['cache-control'] and 'private' in r.headers['cache-control']
        assert c.get(o['url']).status_code == 401
        assert c.get(o['url'], headers={'Authorization': 'Bearer geheim123'}).status_code == 403
        assert c.get('/api/v1/firmware/..%2f..%2fflugradar.sqlite3.bin', headers=h).status_code == 404

        st.firmware_set('v2', b)                                     # neues Angebot löst das alte ab
        assert c.get('/api/v1/firmware', headers=h).json()['version'] == 'v2'
        assert c.get(o['url'], headers=h).status_code == 404
        f = st.firmware()['file']
        assert [x.name for x in f.parent.iterdir()] == [f.name]      # die alte Datei ist weg

        f.unlink()                                                   # Datei fehlt: kein Angebot statt Fehler
        assert c.get('/api/v1/firmware', headers=h).json()['version'] is None
        st.firmware_set('v2', b)
        st.device_remove('display-1')
        assert c.get('/api/v1/firmware', headers=h).status_code == 401


def test_cli(monkeypatch, tmp_path, capsys):
    f = tmp_path / 'flugradar.bin'
    f.write_bytes(image('v1'))
    monkeypatch.delenv('DATA_DIR', raising=False)
    assert firmware.main(['add', str(f)]) == 1
    monkeypatch.setenv('DATA_DIR', str(tmp_path / 'data'))
    assert firmware.main([]) == 2 and firmware.main(['add']) == 2 and firmware.main(['list', 'x']) == 2
    assert firmware.main(['add', str(tmp_path / 'fehlt.bin')]) == 1
    assert firmware.main(['remove']) == 1
    capsys.readouterr()
    assert firmware.main(['add', str(f)]) == 0
    out = capsys.readouterr()
    assert 'v1' in out.out and hashlib.sha256(f.read_bytes()).hexdigest() in out.out and not out.err

    f.write_bytes(b'kaputt')                                         # Unbrauchbares lässt das Angebot stehen
    assert firmware.main(['add', str(f)]) == 1
    assert firmware.main(['list']) == 0 and 'v1' in capsys.readouterr().out

    monkeypatch.setattr('sys.stdin', io.TextIOWrapper(io.BytesIO(image('v2-dirty'))))
    assert firmware.main(['add', '-']) == 0
    out = capsys.readouterr()
    assert 'v2-dirty' in out.out and 'Achtung' in out.err
    assert firmware.main(['remove']) == 0
    assert not list((tmp_path / 'data' / 'firmware').iterdir())
    assert firmware.main(['list']) == 0 and 'keine Firmware' in capsys.readouterr().out
