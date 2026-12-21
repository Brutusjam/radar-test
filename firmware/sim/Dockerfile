# PC-Simulator der Anzeige: gleicher Code wie auf dem Gerät, Ergebnis als PNG
FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev git ca-certificates libcjson-dev python3-pil \
 && rm -rf /var/lib/apt/lists/*
RUN git clone -q --depth 1 -b v9.3.0 https://github.com/lvgl/lvgl /lvgl
COPY sim/lv_conf.h /lv_conf.h
RUN mkdir /lvgl-build && cd /lvgl-build && find /lvgl/src -name '*.c' \
  | xargs -P 8 -I{} sh -c 'cc -c -O2 -I/lvgl "{}" -o "$(echo {} | tr / _).o"' && ar rcs liblvgl.a *.o && rm *.o
# für ota_test.c
RUN apt-get update && apt-get install -y --no-install-recommends libmbedtls-dev && rm -rf /var/lib/apt/lists/*
