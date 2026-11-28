# LED engine

`led_engine.c` renders the Earth onto the LEDs of the globe. It is plain C
with no dependencies other than `libm`, so the same code runs on the ESP32,
in the host tests (`make test`) and in `viewer.py` (`make lib`).

The LED count comes from `NUM_LEDS` in `globe_config.h`. The built-in
textures come from `generated/day_tex.h` and `generated/night_tex.h`.

## Coordinates

- Ball coordinates: y up. LED `i` sits in hole `i` of `BolDing.scad`.
  SCAD `(x, y, z)` is engine `(x, -z, y)`.
- Room coordinates: ball coordinates turned by the IMU quaternion.
- Earth coordinates: latitude from `y`, east longitude from `-atan2(z, x)`.
  The textures are equirectangular, with 180° W at the left edge.

## API

All declarations are in `led_engine.h`. Angles are in radians.

```c
int  led_count(void);
void led_position(int i, float out_xyz[3]);
```

Number of LEDs, and the position of LED `i` on the unit sphere in ball
coordinates.

```c
void led_sun_position(int yday, float utc_hours,
                      float *sun_lat, float *sun_lon);
```

Subsolar point for a UTC moment. `yday` is 0 for 1 January, the same as
`struct tm.tm_yday`. `sun_lon` is east positive, in [-π, π].

```c
void led_render_quat(float qw, float qx, float qy, float qz,
                     float sun_lat, float sun_lon, uint8_t *out_rgb);
```

Renders one frame. The quaternion turns ball coordinates into room
coordinates. `out_rgb` receives `led_count() * 3` bytes in RGB order.

Lighting is calculated in Earth coordinates, so the day/night line is
correct for every orientation of the ball.

```c
void led_set_textures(const uint8_t *day_tex, int day_w, int day_h,
                      const uint8_t *night_tex, int night_w, int night_h);
```

Optional. Replaces the built-in textures with RGB arrays of the given size.

## Example

```c
#include <time.h>
#include "globe_config.h"
#include "led_engine.h"

uint8_t rgb[NUM_LEDS * 3];

void frame(float qw, float qx, float qy, float qz) {
    time_t now = time(NULL);
    struct tm utc;
    gmtime_r(&now, &utc);

    float lat, lon;
    led_sun_position(utc.tm_yday,
                     utc.tm_hour + utc.tm_min / 60.0f + utc.tm_sec / 3600.0f,
                     &lat, &lon);
    led_render_quat(qw, qx, qy, qz, lat, lon, rgb);
}
```
