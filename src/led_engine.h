// led_engine.h – renders the Earth onto a Fibonacci-sphere LED layout.
#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Number of LEDs the engine was built for (NUM_LEDS in globe_config.h).
int led_count(void);

// Position of LED i on the unit sphere, in ball coordinates (y up).
// LED i sits in hole i of BolDing.scad: scad (x, y, z) == engine (x, -z, y).
void led_position(int i, float out_xyz[3]);

// Override the built-in textures (generated/day_tex.h, night_tex.h).
// Optional: the engine uses the built-in textures until this is called.
void led_set_textures(const uint8_t *day_tex, int day_w, int day_h,
                      const uint8_t *night_tex, int night_w, int night_h);

// Subsolar point for a UTC moment, in radians.
// yday: day of year, 0 = 1 January (same as struct tm.tm_yday).
// utc_hours: hours since UTC midnight, fractional.
// sun_lat: north positive. sun_lon: east positive, in [-pi, pi].
void led_sun_position(int yday, float utc_hours, float *sun_lat,
                      float *sun_lon);

// Render one frame into out_rgb (led_count() * 3 bytes, RGB order).
// (qw, qx, qy, qz): rotation from ball coordinates to room coordinates.
// sun_lat, sun_lon: subsolar point from led_sun_position().
// Lighting is computed in Earth coordinates, so the day/night line is
// geographically correct for any orientation. The map is shown with axial
// tilt and turns once a day, so the lit side keeps facing the same way in
// the room.
void led_render_quat(float qw, float qx, float qy, float qz, float sun_lat,
                     float sun_lon, uint8_t *out_rgb);

#ifdef __cplusplus
}
#endif
