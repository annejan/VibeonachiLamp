# LED Engine API Documentation

This document provides comprehensive documentation for the LED engine C API used in VibeonachiLamp.

## Overview

The LED engine is a pure C implementation that renders Earth textures onto LED globes. It runs on both the ESP32 firmware and desktop preview applications, ensuring consistent behavior across platforms.

## Functions

### `int led_count(void)`

**Description:** Returns the total number of LEDs in the globe configuration.

**Parameters:** None

**Return Value:** Number of LEDs (integer)

**Example:**
```c
int num_leds = led_count();
```

### `void led_position(int i, float out_xyz[3])`

**Description:** Retrieves the 3D position of LED `i` on the unit sphere.

**Parameters:**
- `i`: LED index (0 to led_count()-1)
- `out_xyz`: Pointer to array of 3 floats for output coordinates (x, y, z)

**Return Value:** None (modifies out_xyz array)

**Example:**
```c
float position[3];
led_position(0, position);
// position now contains [x, y, z] coordinates of LED 0
```

### `void led_sun_position(int yday, float utc_hours, float *sun_lat, float *sun_lon)`

**Description:** Calculates the subsolar point (sun position) for a given UTC time.

**Parameters:**
- `yday`: Day of year (0 = January 1, 364 = December 31)
- `utc_hours`: Hours since midnight UTC (0.0 to 24.0)
- `sun_lat`: Pointer to float for output latitude (radians)
- `sun_lon`: Pointer to float for output longitude (radians, east positive)

**Return Value:** None (modifies sun_lat and sun_lon)

**Example:**
```c
float lat, lon;
led_sun_position(171, 12.0, &lat, &lon);
// lat/lon now contain subsolar point for June solstice noon UTC
```

### `void led_render_quat(float qw, float qx, float qy, float qz, float sun_lat, float sun_lon, uint8_t *out_rgb)`

**Description:** Renders one frame of LED colors based on current orientation and sun position.

**Parameters:**
- `qw, qx, qy, qz`: Unit quaternion representing ball orientation in room coordinates
- `sun_lat, sun_lon`: Subsolar point coordinates (from led_sun_position)
- `out_rgb`: Pointer to array of 3 × led_count() bytes for output RGB values

**Return Value:** None (modifies out_rgb array)

**Example:**
```c
uint8_t rgb[NUM_LEDS * 3];
led_render_quat(1.0f, 0.0f, 0.0f, 0.0f, sun_lat, sun_lon, rgb);
// rgb now contains color values for all LEDs
```

### `void led_set_textures(const uint8_t *day_tex, int day_w, int day_h, const uint8_t *night_tex, int night_w, int night_h)`

**Description:** Replaces the built-in textures with custom RGB arrays.

**Parameters:**
- `day_tex`: Pointer to day texture data (RGB format)
- `day_w, day_h`: Dimensions of day texture
- `night_tex`: Pointer to night texture data (RGB format)
- `night_w, night_h`: Dimensions of night texture

**Return Value:** None

**Example:**
```c
led_set_textures(custom_day_tex, 128, 64, custom_night_tex, 64, 32);
```

## Data Types

### `vec3`
3D vector structure:
```c
typedef struct { float x,y,z; } vec3;
```

### `mat3`  
3×3 matrix structure:
```c
typedef struct { float m[3][3]; } mat3;
```

## Constants

### `NUM_LEDS`
Defined in `globe_config.h`, specifies the total number of LEDs.

### `AXIAL_TILT`
Earth's axial tilt in radians (23.44°).

## Coordinate Systems

### Ball Coordinates
- Y-axis points up
- LED `i` sits in hole `i` of `BolDing.scad`
- SCAD `(x, y, z)` maps to engine `(x, -z, y)`

### Room Coordinates
- Ball coordinates rotated by IMU quaternion
- Same orientation as ball coordinates at power-on

### Earth Coordinates  
- Latitude from Y-axis (positive north)
- Longitude from `-atan2(z, x)` (east positive)
- Textures are equirectangular with 180° W at left edge

## Performance Considerations

The engine is optimized for embedded systems:
- Precomputed trigonometric values to reduce function calls
- Loop unrolling in sampling algorithms
- Minimal memory allocations
- Efficient vector operations
- Cache-friendly data access patterns

## Error Handling

All functions are designed to be robust and handle edge cases gracefully. The engine does not perform bounds checking on input parameters, so callers should ensure valid inputs.