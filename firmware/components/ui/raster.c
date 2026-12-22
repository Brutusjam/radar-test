#include "raster.h"

#include <math.h>
#include <string.h>

#define RAD(d) ((d) * 0.01745329252f)
#define MAX_PTS 64

bool raster_init(raster_t *r, int size)
{
    memset(r, 0, sizeof *r);
    r->px = lv_malloc_zeroed((size_t)size * size * 4);
    if (!r->px) return false;
    r->size = size;
    r->dsc.header = (lv_image_header_t){
        .magic = LV_IMAGE_HEADER_MAGIC, .cf = LV_COLOR_FORMAT_ARGB8888, .w = size, .h = size, .stride = size * 4};
    r->dsc.data_size = (uint32_t)(size * size * 4);
    r->dsc.data = (const uint8_t *)r->px;
    return true;
}

void raster_clear(raster_t *r) { memset(r->px, 0, (size_t)r->size * r->size * 4); }
void raster_done(raster_t *r) { lv_image_cache_drop(&r->dsc); }

static float clamp01(float v) { return v < 0 ? 0 : v > 1 ? 1 : v; }

// Farbe mit Deckung a über das vorhandene Pixel legen (nicht vormultipliziert)
static void blend(uint32_t *px, uint32_t rgb, float a)
{
    if (a <= 0.004f) return;
    float a0 = (float)(*px >> 24) / 255, out = a + a0 * (1 - a);
    uint32_t res = (uint32_t)lroundf(out * 255) << 24;
    for (int s = 16; s >= 0; s -= 8) {
        float c = ((float)(rgb >> s & 255) * a + (float)(*px >> s & 255) * a0 * (1 - a)) / out;
        res |= (uint32_t)lroundf(c) << s;
    }
    *px = res;
}

void raster_poly(raster_t *r, const float (*pts)[2], int n, float scale, float deg, uint32_t fill, uint32_t stroke, float stroke_w)
{
    float p[MAX_PTS][2], si = sinf(RAD(deg)) * scale, co = cosf(RAD(deg)) * scale, mid = (float)r->size / 2;
    if (n > MAX_PTS) n = MAX_PTS;
    for (int i = 0; i < n; i++) {
        p[i][0] = mid + pts[i][0] * co - pts[i][1] * si;
        p[i][1] = mid + pts[i][0] * si + pts[i][1] * co;
    }
    for (int y = 0; y < r->size; y++) {
        for (int x = 0; x < r->size; x++) {
            // Abstand der Pixelmitte zum Rand, innen negativ: daraus folgt die Deckung an der Kante
            float qx = (float)x + 0.5f, qy = (float)y + 0.5f, d2 = 1e9f;
            bool in = false;
            for (int i = 0, j = n - 1; i < n; j = i++) {
                float ex = p[j][0] - p[i][0], ey = p[j][1] - p[i][1], wx = qx - p[i][0], wy = qy - p[i][1];
                float len = ex * ex + ey * ey, t = len > 0 ? clamp01((wx * ex + wy * ey) / len) : 0;
                float bx = wx - ex * t, by = wy - ey * t, d = bx * bx + by * by;
                if (d < d2) d2 = d;
                if ((p[i][1] > qy) != (p[j][1] > qy) && qx < ex * (qy - p[i][1]) / ey + p[i][0]) in = !in;
            }
            float d = sqrtf(d2);
            uint32_t *px = &r->px[y * r->size + x];
            if (stroke_w > 0) blend(px, stroke, in ? 1 : clamp01(0.5f + stroke_w - d));
            blend(px, fill, clamp01(0.5f - (in ? -d : d)));
        }
    }
}

void raster_ring(raster_t *r, float radius, float width, uint32_t color, float dash, float gap, float deg)
{
    float mid = (float)r->size / 2;
    for (int y = 0; y < r->size; y++) {
        for (int x = 0; x < r->size; x++) {
            float dx = (float)x + 0.5f - mid, dy = (float)y + 0.5f - mid;
            float a = clamp01(0.5f + width / 2 - fabsf(sqrtf(dx * dx + dy * dy) - radius));
            if (a > 0 && dash > 0) {
                float s = (atan2f(dy, dx) - RAD(deg) + 12.566371f) * radius;
                if (fmodf(s, dash + gap) > dash) a = 0;
            }
            blend(&r->px[y * r->size + x], color, a);
        }
    }
}

// ---------- Formen, Masse wie in der Browser-Vorschau ----------
static int bezier(float (*out)[2], int n, const float a[2], const float b[2], const float c[2], const float d[2])
{
    for (int i = 1; i <= 4; i++, n++) {
        float t = (float)i / 4, u = 1 - t;
        for (int k = 0; k < 2; k++)
            out[n][k] = u * u * u * a[k] + 3 * u * u * t * b[k] + 3 * u * t * t * c[k] + t * t * t * d[k];
    }
    return n;
}

void raster_plane(raster_t *r, float scale, float deg, uint32_t fill, uint32_t stroke, float stroke_w)
{
    static const float nose[2] = {0, -13}, r1[2] = {1.6f, -13}, r2[2] = {2.2f, -11}, r3[2] = {2.2f, -8};
    static const float l3[2] = {-2.2f, -8}, l2[2] = {-2.2f, -11}, l1[2] = {-1.6f, -13};
    static const float body[][2] = {{2.2f, -3}, {13, 3.4f}, {13, 5.8f}, {2.2f, 2.6f}, {2, 8.6f}, {5.6f, 11.2f}, {5.6f, 13.2f},
        {0, 11.8f}, {-5.6f, 13.2f}, {-5.6f, 11.2f}, {-2, 8.6f}, {-2.2f, 2.6f}, {-13, 5.8f}, {-13, 3.4f}, {-2.2f, -3}, {-2.2f, -8}};
    float p[MAX_PTS][2];
    int n = bezier(p, 0, nose, r1, r2, r3);
    memcpy(p[n], body, sizeof body);
    n += (int)(sizeof body / sizeof body[0]);
    n = bezier(p, n, l3, l2, l1, nose);
    raster_poly(r, (const float (*)[2])p, n, scale, deg, fill, stroke, stroke_w);
}

void raster_heli(raster_t *r, float scale, float deg, uint32_t fill, uint32_t stroke)
{
    static const float boom[][2] = {{-1.1f, 5}, {1.1f, 5}, {1.1f, 15}, {-1.1f, 15}};
    static const float tail[][2] = {{-4, 13}, {4, 13}, {4, 15.2f}, {-4, 15.2f}};
    float e[20][2];
    for (int i = 0; i < 20; i++) {
        e[i][0] = 4.6f * cosf(RAD(18 * i));
        e[i][1] = 6.6f * sinf(RAD(18 * i));
    }
    raster_ring(r, 12 * scale, 4 * scale, stroke, 0, 0, 0);
    raster_ring(r, 12 * scale, 1.6f * scale, fill, 4 * scale, 3 * scale, deg);
    for (int k = 0; k < 2; k++) {              // zuerst alle Ränder, dann die Füllungen darüber
        uint32_t c = k ? fill : stroke;
        float w = k ? 0 : scale;
        raster_poly(r, boom, 4, scale, deg, c, stroke, w);
        raster_poly(r, tail, 4, scale, deg, c, stroke, w);
        raster_poly(r, (const float (*)[2])e, 20, scale, deg, c, stroke, w);
    }
}

void raster_needle(raster_t *r, float deg, uint32_t color)
{
    static const float p[][2] = {{0, -15}, {4, -6}, {1.4f, -6}, {1.4f, 9}, {-1.4f, 9}, {-1.4f, -6}, {-4, -6}};
    raster_poly(r, p, 7, 1, deg, color, 0, 0);
}

void raster_sideplane(raster_t *r, uint32_t color)
{
    static const float p[][2] = {{21, 12}, {14, 10}, {10, 3}, {8, 3}, {10, 10}, {5, 10}, {3, 7}, {2, 7}, {3, 12}, {2, 17}, {3, 17},
        {5, 14}, {10, 14}, {8, 21}, {10, 21}, {14, 14}};
    float q[16][2];
    for (int i = 0; i < 16; i++) {
        q[i][0] = p[i][0] - 12;
        q[i][1] = p[i][1] - 12;
    }
    raster_poly(r, (const float (*)[2])q, 16, 22.0f / 24, 0, color, 0, 0);
}
