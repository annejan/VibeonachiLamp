// Host test for src/led_engine.c. Run with: make test
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "led_engine.h"

#define DEG (3.14159265358979323846f / 180.0f)
#define MAX_LEDS 4096

static int failures = 0;

static void check(int ok, const char *what) {
    printf("%s  %s\n", ok ? "ok  " : "FAIL", what);
    if (!ok) failures++;
}

static int near(float a, float b, float tol) { return fabsf(a - b) <= tol; }

// Marker texture: R = western hemisphere, G = eastern, B = northern.
// Night texture is black, so only lit LEDs show a colour.
#define TW 64
#define TH 32
static uint8_t marker[TW * TH * 3], black[TW * TH * 3];

static void make_marker(void) {
    for (int y = 0; y < TH; y++)
        for (int x = 0; x < TW; x++) {
            uint8_t *p = &marker[(y * TW + x) * 3];
            p[0] = x < TW / 2 ? 255 : 0;
            p[1] = x >= TW / 2 ? 255 : 0;
            p[2] = y < TH / 2 ? 255 : 0;
        }
}

// Sum of lit colour per channel over all LEDs.
static void render_sums(int yday, float hours, float q[4], double sum[3]) {
    static uint8_t out[MAX_LEDS * 3];
    float lat, lon;
    led_sun_position(yday, hours, &lat, &lon);
    led_render_quat(q[0], q[1], q[2], q[3], lat, lon, out);
    sum[0] = sum[1] = sum[2] = 0;
    for (int i = 0; i < led_count() * 3; i += 3) {
        sum[0] += out[i];
        sum[1] += out[i + 1];
        sum[2] += out[i + 2];
    }
}

int main(void) {
    float lat, lon;

    // --- sun model ---
    led_sun_position(171, 12.0f, &lat, &lon);  // 21 June, 12:00 UTC
    check(near(lat, 23.44f * DEG, 0.3f * DEG), "June solstice declination +23.4");
    check(near(lon, 0.0f, 2.5f * DEG), "noon UTC: sun over Greenwich (+-EoT)");

    led_sun_position(354, 12.0f, &lat, &lon);  // 21 December
    check(near(lat, -23.44f * DEG, 0.3f * DEG), "December solstice declination -23.4");

    led_sun_position(78, 12.0f, &lat, &lon);   // 20 March
    check(near(lat, 0.0f, 1.5f * DEG), "March equinox declination ~0");

    led_sun_position(171, 18.0f, &lat, &lon);
    check(near(lon, -90.0f * DEG, 2.5f * DEG), "18:00 UTC: sun at 90 W");

    led_sun_position(171, 6.0f, &lat, &lon);
    check(near(lon, 90.0f * DEG, 2.5f * DEG), "06:00 UTC: sun at 90 E");

    led_sun_position(306, 12.0f, &lat, &lon);  // 3 Nov, EoT ~ +16.4 min
    check(near(lon, -4.1f * DEG, 0.5f * DEG), "equation of time in November");

    // --- rendering with built-in textures (no led_set_textures call) ---
    static uint8_t out[MAX_LEDS * 3];
    memset(out, 0, sizeof out);
    led_render_quat(1, 0, 0, 0, 0, 0, out);
    int nonzero = 0;
    for (int i = 0; i < led_count() * 3; i++) nonzero += out[i] != 0;
    check(nonzero > 0, "renders with built-in textures");

    // --- LED layout matches BolDing.scad hole 0 and hole n-1 ---
    float p[3];
    int n = led_count();
    led_position(0, p);
    check(near(p[1], 1.0f - 1.0f / n, 1e-5f), "LED 0 at scad z = 1 - 1/n");
    led_position(n - 1, p);
    check(near(p[1], -1.0f + 1.0f / n, 1e-5f), "LED n-1 at scad z = -1 + 1/n");

    // --- day side lands on the right part of the map ---
    make_marker();
    led_set_textures(marker, TW, TH, black, TW, TH);
    float ident[4] = {1, 0, 0, 0};
    float tilted[4] = {0.8f, 0.36f, 0.48f, 0.0f};  // arbitrary unit quaternion
    double s[3];

    render_sums(171, 18.0f, ident, s);
    check(s[0] > 3 * s[1], "18:00 UTC: day side is the western hemisphere");
    render_sums(171, 6.0f, ident, s);
    check(s[1] > 3 * s[0], "06:00 UTC: day side is the eastern hemisphere");
    render_sums(171, 12.0f, tilted, s);
    check(s[2] > 0.6 * (s[0] + s[1]), "June: mostly north lit (any ball orientation)");
    render_sums(354, 12.0f, tilted, s);
    check(s[2] < 0.4 * (s[0] + s[1]), "December: mostly south lit (any ball orientation)");

    printf("%s\n", failures ? "FAILED" : "all passed");
    return failures != 0;
}
