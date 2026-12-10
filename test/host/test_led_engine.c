// Host test for src/led_engine.c. Run with: make test
// Includes the engine source, so the static helpers can be tested too.
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "led_engine.c"

#define DEG (3.14159265358979323846f / 180.0f)
#define MAX_LEDS 4096

static int failures = 0;

static void check(int ok, const char *what) {
    printf("%s  %s\n", ok ? "ok  " : "FAIL", what);
    if (!ok) failures++;
}

static int near(float a, float b, float tol) { return fabsf(a - b) <= tol; }

// Reference: rotate v by unit quaternion q as q v q*.
static vec3 ref_rotate(float w, float x, float y, float z, vec3 v) {
    // t = 2 (q.xyz x v); v' = v + w t + q.xyz x t
    float tx = 2 * (y * v.z - z * v.y);
    float ty = 2 * (z * v.x - x * v.z);
    float tz = 2 * (x * v.y - y * v.x);
    return (vec3){v.x + w * tx + (y * tz - z * ty),
                  v.y + w * ty + (z * tx - x * tz),
                  v.z + w * tz + (x * ty - y * tx)};
}

static float frand(void) { return 2.0f * rand() / (float)RAND_MAX - 1.0f; }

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

    // --- quaternion matrix matches q v q* ---
    float worst = 0;
    srand(1);
    for (int k = 0; k < 1000; k++) {
        float w = frand(), x = frand(), y = frand(), z = frand();
        float n = sqrtf(w * w + x * x + y * y + z * z);
        w /= n; x /= n; y /= n; z /= n;
        vec3 v = {frand(), frand(), frand()};
        mat3 m = quat_to_mat(w * 1.01f, x * 1.01f, y * 1.01f, z * 1.01f);
        vec3 a = mat_apply(&m, v), b = ref_rotate(w, x, y, z, v);
        float e = fabsf(a.x - b.x) + fabsf(a.y - b.y) + fabsf(a.z - b.z);
        if (e > worst) worst = e;
    }
    check(worst < 1e-5f, "quaternion matrix equals q v q* (and normalises q)");

    // --- texture sampling wraps at the date line ---
    {
        uint8_t t[4 * 2 * 3] = {0};
        t[0] = 255;                        // texel (0, 0) red
        float c[3];
        sample_area(t, 4, 2, 0.9999f, 0.0f, 1, c);  // texel (3, 0)
        check(c[0] > 0, "sampling at the east edge reaches the west edge");
    }

    // --- sample_area averages exactly the disc of texels ---
    // Patterns are non-linear in x and y, so a wrong sample count or a
    // dropped row changes the mean. For r = 1 the disc is the 5-texel
    // cross {(0,0), (+-1,0), (0,+ -1)} around the centre texel.
    {
        uint8_t t[8 * 8 * 3];
        for (int y = 0; y < 8; y++)
            for (int x = 0; x < 8; x++) {
                uint8_t *p = &t[(y * 8 + x) * 3];
                p[0] = x * x + 1;
                p[1] = y * y * 8 + 2;
                p[2] = x * x + y * y * 8;
            }
        float c[3];

        // Centre texel (4, 4): R mean of x*x+1 over x in {3,4,5,4,4}
        // = 17.4; G mean of y*y*8+2 over y in {4,4,4,3,5} = 133.2;
        // B mean of x*x+y*y*8 over the cross = 147.6.
        sample_area(t, 8, 8, 0.5f, 0.5f, 1, c);
        check(near(c[0], 17.4f, 0.01f), "sample_area r=1 averages the cross (R)");
        check(near(c[1], 133.2f, 0.01f), "sample_area r=1 averages the cross (G)");
        check(near(c[2], 147.6f, 0.01f), "sample_area r=1 averages the cross (B)");

        // East edge: cx = 7 wraps to x in {6,7,0} for the +-1 columns.
        sample_area(t, 8, 8, 0.9999f, 0.5f, 1, c);
        check(near(c[0], 37.6f, 0.01f), "sample_area r=1 wraps in longitude (R)");
        check(near(c[1], 133.2f, 0.01f), "sample_area r=1 wraps in longitude (G)");
        check(near(c[2], 167.8f, 0.01f), "sample_area r=1 wraps in longitude (B)");

        // North pole: cy = 0 clamps the dy = -1 row onto y = 0, so the
        // y = 0 row is counted four times and y = 1 once.
        sample_area(t, 8, 8, 0.5f, 0.0f, 1, c);
        check(near(c[0], 17.4f, 0.01f), "sample_area r=1 clamps in latitude (R)");
        check(near(c[1], 3.6f, 0.01f), "sample_area r=1 clamps in latitude (G)");
        check(near(c[2], 18.0f, 0.01f), "sample_area r=1 clamps in latitude (B)");
    }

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
