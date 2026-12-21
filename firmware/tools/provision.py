"""Schreibt Serveradresse und Geräteschlüssel auf das Display (Bereich «fctry», bleibt bei Updates erhalten).

    pip install esptool esp-idf-nvs-partition-gen
    python tools/provision.py COM7

Der Schlüssel wird verdeckt abgefragt und nur in eine temporäre Datei geschrieben, die danach gelöscht wird.
Einen Schlüssel erzeugt man auf dem Server mit:  python -m app.devices add <name>
"""
import getpass
import os
import subprocess
import sys
import tempfile
from pathlib import Path

OFFSET, SIZE = '0x11000', '0x6000'      # wie partitions.csv


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    port = sys.argv[1]
    url = input('Serveradresse (https://…): ').strip().rstrip('/')
    if not url.startswith('https://') or len(url) > 120:
        sys.exit('Die Adresse muss mit https:// beginnen.')
    key = getpass.getpass('Geräteschlüssel (Eingabe unsichtbar): ').strip()
    if not 20 <= len(key) <= 120 or any(c in key for c in ',"\n'):
        sys.exit('Das sieht nicht nach einem Geräteschlüssel aus.')
    with tempfile.TemporaryDirectory() as d:
        csv, bin_ = Path(d) / 'fctry.csv', Path(d) / 'fctry.bin'
        csv.write_text(f'key,type,encoding,value\nradar,namespace,,\nurl,data,string,{url}\nkey,data,string,{key}\n', encoding='utf-8')
        os.chmod(csv, 0o600)
        subprocess.run([sys.executable, '-m', 'esp_idf_nvs_partition_gen', 'generate', str(csv), str(bin_), SIZE],
                       check=True, stdout=subprocess.DEVNULL)
        subprocess.run([sys.executable, '-m', 'esptool', '--chip', 'esp32p4', '--port', port, 'write_flash', OFFSET, str(bin_)],
                       check=True)
    print('Fertig. Das Display startet neu und meldet sich beim Server.')


if __name__ == '__main__':
    main()
