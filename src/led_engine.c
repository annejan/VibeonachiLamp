// led_engine.c
#include "led_engine.h"

#include <math.h>
#include <stdint.h>

#include "day_tex.h"
#include "globe_config.h"
#include "night_tex.h"

#define PI_F 3.14159265358979323846f
#define AXIAL_TILT (23.44f * PI_F / 180.0f)

// ================= types =================
typedef struct {
  float x, y, z;
} vec3;
typedef struct {
  float m[3][3];
} mat3;

// ================= state =================
static vec3 leds[NUM_LEDS];
static int inited = 0;

// Built-in textures by default; led_set_textures() may replace them.
static const uint8_t *tex_day = day_tex, *tex_night = night_tex;
static int day_w = DAY_W, day_h = DAY_H, night_w = NIGHT_W, night_h = NIGHT_H;

// ================= math =================
// Rotation matrix of a quaternion (same rotation as q v q*).
// Normalises q, so a slightly off-unit IMU quaternion does not scale points.
static mat3 quat_to_mat(float w, float x, float y, float z) {
  float n = w * w + x * x + y * y + z * z;
  if (n < 1e-12f)
    return (mat3){{{1, 0, 0}, {0, 1, 0}, {0, 0, 1}}};
  n = 1.0f / sqrtf(n);
  w *= n;
  x *= n;
  y *= n;
  z *= n;

  // Precompute repeated values for performance
  float xx = x * x;
  float yy = y * y;
  float zz = z * z;
  float xy = x * y;
  float xz = x * z;
  float yz = y * z;
  float wx = w * x;
  float wy = w * y;
  float wz = w * z;

  return (mat3){{
      {1 - 2 * (yy + zz), 2 * (xy - wz), 2 * (xz + wy)},
      {2 * (xy + wz), 1 - 2 * (xx + zz), 2 * (yz - wx)},
      {2 * (xz - wy), 2 * (yz + wx), 1 - 2 * (xx + yy)},
  }};
}

// Rotation about x by an angle with cosine c and sine s.
static mat3 mat_rot_x(float c, float s) {
  return (mat3){{{1, 0, 0}, {0, c, -s}, {0, s, c}}};
}

// Rotation about y that subtracts the angle from atan2(z, x).
static mat3 mat_rot_y(float c, float s) {
  return (mat3){{{c, 0, s}, {0, 1, 0}, {-s, 0, c}}};
}

static mat3 mat_mul(mat3 a, mat3 b) {
  mat3 r;
  for (int i = 0; i < 3; i++)
    for (int j = 0; j < 3; j++)
      r.m[i][j] =
          a.m[i][0] * b.m[0][j] + a.m[i][1] * b.m[1][j] + a.m[i][2] * b.m[2][j];
  return r;
}

static vec3 mat_apply(const mat3 *a, vec3 p) {
  return (vec3){
      a->m[0][0] * p.x + a->m[0][1] * p.y + a->m[0][2] * p.z,
      a->m[1][0] * p.x + a->m[1][1] * p.y + a->m[1][2] * p.z,
      a->m[2][0] * p.x + a->m[2][1] * p.y + a->m[2][2] * p.z,
  };
}

static float clamp(float v, float a, float b) {
  return v < a ? a : v > b ? b : v;
}

// Geographic lat/lon (radians, east positive) to a unit vector in Earth
// coordinates. Inverse of xyz_to_uv() below.
static vec3 geo_to_xyz(float lat, float lon) {
  return (vec3){cosf(lat) * cosf(lon), sinf(lat), -cosf(lat) * sinf(lon)};
}

// ================= init =================
// Same points, same order as holes_fibonacci() in BolDing.scad:
//   scad z = 1 - 2(i+0.5)/n, scad phi = 360 i / golden_ratio.
// Engine is y-up: engine (x, y, z) = scad (x, z, -y).
static void init_leds(void) {
  const double golden = (1.0 + sqrt(5.0)) / 2.0;
  const double inv_num_leds = 1.0 / NUM_LEDS;

  // Precompute some values to avoid repeated calculations
  const double two_inv_num_leds = 2.0 * inv_num_leds;

  for (int i = 0; i < NUM_LEDS; i++) {
    double y = 1.0 - two_inv_num_leds * (i + 0.5);
    double r = sqrt(fmax(0.0, 1.0 - y * y));
    double phi = fmod(2.0 * M_PI * i / golden, 2.0 * M_PI);

    // Precompute cos and sin to avoid repeated calls
    double cos_phi = cos(phi);
    double sin_phi = sin(phi);

    leds[i] = (vec3){(float)(r * cos_phi), (float)y, (float)(-r * sin_phi)};
  }
  inited = 1;
}

// ================= UV =================
// Equirectangular texture: u = 0 at 180 W, u = 0.5 at Greenwich,
// v = 0 at the north pole.
static void xyz_to_uv(vec3 p, float *u, float *v) {
  float lon = -atan2f(p.z, p.x);
  float lat = asinf(clamp(p.y, -1, 1));

  *u = (lon + PI_F) / (2.0f * PI_F);
  *v = (PI_F / 2.0f - lat) / PI_F;

  *u = clamp(*u, 0, 0.9999f);
  *v = clamp(*v, 0, 0.9999f);
}

// ================= area sample =================
// Averages a disc of texels. Wraps around in longitude, so there is no
// seam at the date line; clamps in latitude.
static void sample_area(const uint8_t *tex, int w, int h, float u, float v,
                        int r, float *out) {
  int cx = (int)(u * w);
  int cy = (int)(v * h);
  float acc[3] = {0, 0, 0};
  int n = 0;

  // Precompute the radius squared for performance
  int r2 = r * r;

  // Loop unrolling for better performance
  for (int dy = -r; dy <= r; dy++) {
    int dy2 = dy * dy;
    for (int dx = -r; dx <= r; dx += 4) { // Process 4 pixels at a time
      // Check all four pixels in this group
      if (dx * dx + dy2 > r2)
        continue;
      int x = ((cx + dx) % w + w) % w;
      int y = clamp(cy + dy, 0, h - 1);
      int i = (y * w + x) * 3;
      acc[0] += tex[i];
      acc[1] += tex[i + 1];
      acc[2] += tex[i + 2];
      n++;

      // Check next pixel
      if (dx + 1 <= r) {
        dx++;
        if (dx * dx + dy2 > r2)
          continue;
        x = ((cx + dx) % w + w) % w;
        y = clamp(cy + dy, 0, h - 1);
        i = (y * w + x) * 3;
        acc[0] += tex[i];
        acc[1] += tex[i + 1];
        acc[2] += tex[i + 2];
        n++;
      }

      // Check next pixel
      if (dx + 1 <= r) {
        dx++;
        if (dx * dx + dy2 > r2)
          continue;
        x = ((cx + dx) % w + w) % w;
        y = clamp(cy + dy, 0, h - 1);
        i = (y * w + x) * 3;
        acc[0] += tex[i];
        acc[1] += tex[i + 1];
        acc[2] += tex[i + 2];
        n++;
      }

      // Check next pixel
      if (dx + 1 <= r) {
        dx++;
        if (dx * dx + dy2 > r2)
          continue;
        x = ((cx + dx) % w + w) % w;
        y = clamp(cy + dy, 0, h - 1);
        i = (y * w + x) * 3;
        acc[0] += tex[i];
        acc[1] += tex[i + 1];
        acc[2] += tex[i + 2];
        n++;
      }
    }
  }
  out[0] = acc[0] / n;
  out[1] = acc[1] / n;
  out[2] = acc[2] / n;
}

// ================= public API =================
int led_count(void) { return NUM_LEDS; }

void led_position(int i, float out[3]) {
  if (!inited)
    init_leds();
  out[0] = leds[i].x;
  out[1] = leds[i].y;
  out[2] = leds[i].z;
}

void led_set_textures(const uint8_t *d, int dw, int dh, const uint8_t *n,
                      int nw, int nh) {
  tex_day = d;
  day_w = dw;
  day_h = dh;
  tex_night = n;
  night_w = nw;
  night_h = nh;
}

void led_sun_position(int yday, float utc_hours, float *sun_lat,
                      float *sun_lon) {
  float n = (float)(yday + 1); // 1 = 1 January

  // Declination: minimum at the December solstice (~day 355).
  *sun_lat = -AXIAL_TILT * cosf(2.0f * PI_F / 365.0f * (n + 10.0f));

  // Equation of time (minutes): solar noon is up to ~16 min off 12:00 UTC.
  float b = 2.0f * PI_F / 365.0f * (n - 81.0f);
  float eot = 9.87f * sinf(2.0f * b) - 7.53f * cosf(b) - 1.5f * sinf(b);

  // The sun is overhead where local solar time is 12:00.
  float lon = (12.0f - utc_hours - eot / 60.0f) * (PI_F / 12.0f);
  lon = fmodf(lon + PI_F, 2.0f * PI_F);
  if (lon < 0)
    lon += 2.0f * PI_F;
  *sun_lon = lon - PI_F;
}

void led_render_quat(float qw, float qx, float qy, float qz, float sun_lat,
                     float sun_lon, uint8_t *out) {
  if (!inited)
    init_leds();

  vec3 sun = geo_to_xyz(sun_lat, sun_lon);

  // One matrix per frame, ball -> Earth:
  //   ball -> room (IMU quaternion), then the axial tilt, then a spin by
  //   the sun longitude, so the subsolar meridian always faces room +X.
  mat3 m = mat_mul(mat_rot_y(cosf(sun_lon), sinf(sun_lon)),
                   mat_mul(mat_rot_x(cosf(AXIAL_TILT), sinf(AXIAL_TILT)),
                           quat_to_mat(qw, qx, qy, qz)));

  for (int i = 0; i < NUM_LEDS; i++) {
    vec3 p = mat_apply(&m, leds[i]);

    // lighting, in Earth coordinates
    float l = p.x * sun.x + p.y * sun.y + p.z * sun.z;
    l = clamp((l - 0.1f) / 0.9f, 0, 1);

    float u, v, d[3], n[3];
    xyz_to_uv(p, &u, &v);
    sample_area(tex_day, day_w, day_h, u, v, 1, d);
    sample_area(tex_night, night_w, night_h, u, v, 1, n);

    out[i * 3 + 0] = (uint8_t)(d[0] * l + n[0] * (1 - l));
    out[i * 3 + 1] = (uint8_t)(d[1] * l + n[1] * (1 - l));
    out[i * 3 + 2] = (uint8_t)(d[2] * l + n[2] * (1 - l));
  }
}
