#!/usr/bin/env bash
# Übersetzt die Firmware in Docker, ohne Installation auf dem PC. Ergebnis in dist/, aufspielen mit tools/flash.py
#   ./build.sh              normal
#   ./build.sh V1           für die ältere Ausführung des Bildschirms
#   ./build.sh rev1         für den älteren Chip, ESP32-P4 vor Revision 3.0 (auch zusammen: V1 rev1)
# Der Zwischenstand liegt im Docker-Volume flugradar-build, der zweite Lauf geht deshalb viel schneller.
set -euo pipefail
cd "$(dirname "$0")"
export MSYS_NO_PATHCONV=1
root=$(pwd -W 2>/dev/null || pwd)
ver=$(git describe --always --dirty 2>/dev/null || echo dev)
panel=V2; rev1=
for a in "$@"; do
  case $a in
    V1 | V2) panel=$a ;;
    rev1) rev1=1 ;;
    *) echo "Unbekannte Angabe: $a" >&2; exit 1 ;;
  esac
done
# Der Name gehört zur Version: Displays laden nur eine Firmware mit anderer Version
[ "$panel" = V2 ] || ver=$ver-$panel
[ -z "$rev1" ] || ver=$ver-rev1
mkdir -p dist
docker run --rm -v "$root:/src:ro" -v "$root/dist:/dist" -v flugradar-build:/work -e VER="$ver" -e PANEL="$panel" -e REV1="$rev1" espressif/idf:v5.5.7 bash -c '
  set -e
  tar -C /src --exclude=./dist --exclude=./dist-original --exclude=./sim --exclude=./build --exclude=./sdkconfig --exclude=./managed_components -cf - . | tar -C /work -xf -
  cd /work
  echo "$VER" > version.txt
  cat sdkconfig.defaults ${REV1:+sdkconfig.rev1} > sdkconfig.build; echo "CONFIG_FR_PANEL_$PANEL=y" >> sdkconfig.build
  cat sdkconfig.build main/Kconfig.projbuild > sdkconfig.now      # sonst blieben alte Vorgaben im Zwischenstand stehen
  if ! cmp -s sdkconfig.now sdkconfig.last; then rm -f sdkconfig; cp sdkconfig.now sdkconfig.last; fi
  idf.py -DIDF_TARGET=esp32p4 -DSDKCONFIG_DEFAULTS=sdkconfig.build build
  # einzelne Teile statt einer Gesamtdatei: die würde WLAN und Geräteschlüssel mit Leerraum überschreiben
  rm -rf /dist/*
  cd build && cp --parents flash_args $(grep -oE "[^ ]+\.bin" flash_args) /dist/ && cp ../dependencies.lock /dist/
  grep -E "^CONFIG_(ESP_HOSTED_SDIO_(PIN|CLOCK|GPIO_RESET_SL)|ESP32P4_REV_(MIN|MAX)_FULL|ESP_DEFAULT_CPU_FREQ_MHZ|SPIRAM_SPEED|FR_|LV_USE_CLIB)" /work/sdkconfig > /dist/config.txt'
ls -lR dist
