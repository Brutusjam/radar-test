// Kleine gedrehte Symbole (Flugzeug, Heli, Kompassnadel) mit weichen Kanten als ARGB-Bild.
// LVGL kann gefüllte Vielecke nur mit der grossen Vektorbibliothek; für diese paar Formen reicht das hier.
#pragma once
#include <stdbool.h>
#include "lvgl.h"

typedef struct {
    lv_image_dsc_t dsc;
    int size;                  // Kantenlänge in Pixel
    uint32_t *px;              // ARGB8888
} raster_t;

bool raster_init(raster_t *r, int size);
void raster_clear(raster_t *r);
// Punkte relativ zur Bildmitte, erst mit scale vergrössert, dann um deg im Uhrzeigersinn gedreht.
// Der Rand liegt aussen um die Füllung; stroke_w ist seine Breite, 0: ohne Rand
void raster_poly(raster_t *r, const float (*pts)[2], int n, float scale, float deg, uint32_t fill, uint32_t stroke, float stroke_w);
void raster_ring(raster_t *r, float radius, float width, uint32_t color, float dash, float gap, float deg);
void raster_done(raster_t *r);      // nach dem Zeichnen: LVGL vergisst die alte Fassung

void raster_plane(raster_t *r, float scale, float deg, uint32_t fill, uint32_t stroke, float stroke_w);
void raster_heli(raster_t *r, float scale, float deg, uint32_t fill, uint32_t stroke);
void raster_needle(raster_t *r, float deg, uint32_t color);
void raster_sideplane(raster_t *r, uint32_t color);
