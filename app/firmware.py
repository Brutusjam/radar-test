"""Firmware für die Displays anbieten:  python -m app.firmware add <flugradar.bin> | list | remove

«add -» liest die Datei von der Standardeingabe, so muss sie nicht zuerst in den Container kopiert werden.
Das Angebot gilt für alle Geräte. Ein Display mit einer anderen Version lädt es innerhalb einer Stunde.
"""
import hashlib
import struct
import sys
import time

from .store import Store, db_path

MAX_SIZE = 0x600000        # so gross ist ein Firmware-Bereich, siehe firmware/partitions.csv
CHIP_ESP32P4 = 18          # esp_chip_id_t
PROJECT = 'flugradar'


def parse(data: bytes) -> str:
    """Prüft das Abbild (esp_image_header_t, dann esp_app_desc_t) und gibt seine Version zurück."""
    if len(data) > MAX_SIZE:
        raise ValueError('Die Datei ist grösser als der Platz auf dem Display (6 MB)')
    if len(data) < 4096 or data[0] != 0xE9 or struct.unpack_from('<I', data, 32)[0] != 0xABCD5432:
        raise ValueError('Das ist keine Firmware-Datei. Richtig ist firmware/dist/flugradar.bin')
    if struct.unpack_from('<H', data, 12)[0] != CHIP_ESP32P4:
        raise ValueError('Diese Firmware ist für einen anderen Chip, nicht für den ESP32-P4')
    version, project = (data[a:a + 32].split(b'\0')[0].decode('utf-8', 'replace') for a in (48, 80))
    if project != PROJECT or not version:
        raise ValueError(f'Diese Firmware gehört zu einem anderen Projekt («{project}»)')
    if data[23] != 1 or hashlib.sha256(data[:-32]).digest() != data[-32:]:
        raise ValueError('Die Datei ist beschädigt oder unvollständig')
    return version


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ('add', 'list', 'remove') or len(argv) != (2 if argv[0] == 'add' else 1):
        print(__doc__)
        return 2
    path = db_path()
    if path == ':memory:':
        print('DATA_DIR ist nicht gesetzt, die Firmware würde nicht gespeichert.', file=sys.stderr)
        return 1
    st = Store(path)
    try:
        if argv[0] == 'add':
            if argv[1] == '-':
                data = sys.stdin.buffer.read(MAX_SIZE + 1)
            else:
                with open(argv[1], 'rb') as f:
                    data = f.read(MAX_SIZE + 1)
            version = parse(data)
            st.firmware_set(version, data)
            if '-dirty' in version:
                print('Achtung: aus nicht eingecheckten Änderungen übersetzt. Ein späterer solcher Stand kann gleich heissen, '
                      'dann laden ihn die Displays nicht.', file=sys.stderr)
        elif argv[0] == 'remove':
            if not st.firmware_remove():
                print('Es wird keine Firmware angeboten.', file=sys.stderr)
                return 1
            print('Das Angebot ist zurückgezogen. Schon aktualisierte Displays behalten ihre Version.')
            return 0
        f = st.firmware()
        print(f"Angeboten wird {f['version']}, {f['size']} Bytes, seit "
              f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(f['created']))}\nSHA-256 {f['sha256']}"
              if f else 'Es wird keine Firmware angeboten.')
    except (ValueError, OSError) as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        st.close()
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
