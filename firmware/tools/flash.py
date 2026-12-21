"""Spielt die Firmware aus dist/ auf das Display. Geräteschlüssel und WLAN bleiben dabei erhalten.

    pip install esptool
    python tools/flash.py COM7
"""
import subprocess
import sys
from pathlib import Path

DIST = Path(__file__).resolve().parent.parent / 'dist'
KEEP = ((0x9000, 0xF000, 'WLAN'), (0x11000, 0x17000, 'Geräteschlüssel'))      # wie partitions.csv
SECTOR = 0x1000                                                              # so viel löscht der Flash mindestens


def parts(dist: Path = DIST) -> tuple[list[str], list[tuple[int, Path]]]:
    """Optionen und Dateien aus flash_args, das ESP-IDF beim Übersetzen schreibt."""
    words = (dist / 'flash_args').read_text(encoding='utf-8').split()
    first = next(i for i, w in enumerate(words) if w.startswith('0x'))
    files = [(int(words[i], 16), dist / words[i + 1]) for i in range(first, len(words), 2)]
    for start, f in files:
        end = -(-(start + f.stat().st_size) // SECTOR) * SECTOR
        for a, b, name in KEEP:
            if start < b and end > a:
                sys.exit(f'Abgebrochen: {f.name} würde den Bereich «{name}» überschreiben.')
    return words[:first], files


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if not (DIST / 'flash_args').exists():
        sys.exit('In dist/ liegt keine Firmware, zuerst build.sh ausführen.')
    opts, files = parts()
    cmd = [sys.executable, '-m', 'esptool', '--chip', 'esp32p4', '--port', sys.argv[1], '-b', '460800', 'write_flash', *opts]
    for start, f in files:
        cmd += [hex(start), str(f)]
    sys.exit(subprocess.run(cmd).returncode)


if __name__ == '__main__':
    main()
