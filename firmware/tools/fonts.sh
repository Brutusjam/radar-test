#!/usr/bin/env bash
# Erzeugt die Schriften der Anzeige aus den TTF-Dateien von Google Fonts (alle unter der SIL Open Font License).
# Nur nötig, wenn eine Grösse oder ein Zeichen fehlt:  tools/fonts.sh <Ordner mit den TTF-Dateien>
set -euo pipefail
src=$1
out=$(cd "$(dirname "$0")/.." && pwd)/components/ui/fonts
text='0x20-0x7E,0xA0-0x17F,0x218-0x21B,0x2013,0x2014,0x2019,0x2026'   # Städte von Łódź bis İstanbul
conv() { # Name Datei Grösse Zeichen...
  local name=$1 ttf=$2 size=$3; shift 3
  npx --yes lv_font_conv@1.5.3 --font "$src/$ttf.ttf" "$@" --size "$size" --bpp 4 --format lvgl --no-compress \
    --lv-include lvgl.h --lv-font-name "$name" -o "$out/$name.c"
  sed -i -E 's#^ \* Opts:.*# * Erzeugt mit tools/fonts.sh#' "$out/$name.c"
}
conv fr_sans11   Inter-400 11 -r "$text" &
conv fr_sans13   Inter-400 13 -r "$text" &
conv fr_sans15   Inter-400 15 -r "$text,0x2192" &
conv fr_sans15b  Inter-700 15 -r "$text" &
wait
conv fr_sans17b  Inter-700 17 -r "$text" &
conv fr_sans20   Inter-400 20 -r "$text" &
conv fr_sans22b  Inter-700 22 -r "$text" &
conv fr_sans30   Inter-500 30 -r "$text" &
wait
conv fr_sans30b  Inter-700 30 -r "$text" &
conv fr_sans46b  Inter-800 46 -r "$text" &
conv fr_flap62   Inter-700 62 -r 0x20-0x5A &
conv fr_mono13   IBMPlexMono-400 13 -r 0x20-0x7E &
wait
conv fr_mono13b  IBMPlexMono-600 13 -r 0x20-0x7E &
conv fr_mono15   IBMPlexMono-400 15 -r "$text" &
conv fr_mono15b  IBMPlexMono-600 15 -r 0x20-0x7E &
conv fr_mono17b  IBMPlexMono-600 17 -r 0x20-0x7E,0x2191 &
wait
conv fr_mono96b  IBMPlexMono-600 96 --symbols '0123456789:-' &
conv fr_num52    BarlowCondensed-600 52 -r 0x20-0x39,0x2013 &
conv fr_num24    BarlowCondensed-500 24 --symbols 'kmh/ ' &
wait
ls -l "$out" | awk '{print $5, $9}'
