#!/usr/bin/env bash
# Baut und startet den Simulator:  sim/run.sh   (braucht Docker). Bilder liegen danach in sim/out/
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS_NO_PATHCONV=1
root=$(pwd -W 2>/dev/null || pwd)
docker build -q -t flugradar-sim -f sim/Dockerfile . >/dev/null
mkdir -p sim/out
docker run --rm --security-opt seccomp=unconfined -v "$root:/fw:ro" -v "$root/sim/out:/out" flugradar-sim bash -c '
  set -e
  mkdir -p /tmp/o; cd /tmp/o
  printf "%s\n" /fw/sim/sim.c /fw/components/ui/*.c /fw/components/ui/fonts/*.c | xargs -P 8 -n 1 \
    cc -c -std=gnu11 -g -O1 -Wall -Wextra -Wno-missing-field-initializers -fsanitize=address,undefined -fno-sanitize-recover=undefined \
       -I/lvgl -I/usr/include/cjson -I/fw/components/ui
  cc -fsanitize=address,undefined *.o $(find /lvgl-build -name "liblvgl.a") -lcjson -lm -o /tmp/sim
  cd /fw/sim && ASAN_OPTIONS=detect_leaks=0 timeout 90 setarch -R /tmp/sim /fw/sim/data /out
  python3 - <<P
import glob,os
from PIL import Image
for f in sorted(glob.glob("/out/*.raw")):
    Image.frombytes("RGB",(1024,600),open(f,"rb").read()).save(f[:-4]+".png"); os.remove(f)
P'
