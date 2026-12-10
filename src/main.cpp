#include <Adafruit_BNO055.h>
#include <Arduino.h>
#include <FastLED.h>
#include <Preferences.h>
#include <WebServer.h>
#include <WiFi.h>
#include <Wire.h>
#include <time.h>
#include <utility/imumaths.h>

#include "globe_config.h"
#include "led_engine.h"

// ================= CONFIG =================
// NUM_LEDS and the power budget live in globe_config.h.

// LED data: two chains, sent at the same time.
//   LED_PIN:       north chain, LEDs 0 .. NUM_LEDS/2-1 (pole to equator)
//   LED_PIN_SOUTH: south chain, LEDs NUM_LEDS/2 .. end (equator to pole)
// Remove LED_PIN_SOUTH for a single chain through all LEDs on LED_PIN.
// That doubles the frame time (40 ms at 1337 LEDs).
#define LED_PIN 5
#define LED_PIN_SOUTH 18
#define LED_TYPE WS2812B
#define COLOR_ORDER GRB
#define BRIGHTNESS 255

#define I2C_SDA 21
#define I2C_SCL 22

#define SETUP_BUTTON_PIN 0     // BOOT knop op veel ESP32's
#define SETUP_AP_SSID "EarthGlobe-Setup"
#define SETUP_AP_PASS "vibeonachi" // WPA2, at least 8 characters
#define WIFI_TIMEOUT_MS 300000 // 5 minuten, setup mode
#define WIFI_CONNECT_TIMEOUT_MS 15000 // station connect attempt
#define MAX_TIME_SCALE 1000.0f // 1000x real time: a year in 8.8 hours
#define NTP_VALID_EPOCH 1700000000 // anything earlier is "clock not set"
// ==========================================

struct Config {
  float brightness;
  float time_scale;

  bool has_utc;
  time_t utc_epoch;

  char wifi_ssid[32];
  char wifi_pass[64];
};

Config cfg;
Preferences prefs;

// The engine writes RGB bytes straight into the FastLED buffer.
CRGB leds[NUM_LEDS];
static_assert(sizeof(CRGB) == 3, "CRGB must be 3 packed bytes");

Adafruit_BNO055 bno(55, 0x28);
bool imu_ok = false; // without the IMU the map stays fixed to the ball

imu::Quaternion q_zero(1, 0, 0, 0);

// ---------- quaternion helpers ----------
imu::Quaternion quatInverse(const imu::Quaternion &q) {
  return imu::Quaternion(q.w(), -q.x(), -q.y(), -q.z());
}

imu::Quaternion quatMul(const imu::Quaternion &a, const imu::Quaternion &b) {
  return imu::Quaternion(
      a.w() * b.w() - a.x() * b.x() - a.y() * b.y() - a.z() * b.z(),
      a.w() * b.x() + a.x() * b.w() + a.y() * b.z() - a.z() * b.y(),
      a.w() * b.y() - a.x() * b.z() + a.y() * b.w() + a.z() * b.x(),
      a.w() * b.z() + a.x() * b.y() - a.y() * b.x() + a.z() * b.w());
}

// Values from the web form or from flash can be anything: negative, huge,
// or NaN. Clamp them to what the render loop and FastLED can handle.
static float clampf(float v, float lo, float hi, float fallback) {
  if (v != v) // NaN
    return fallback;
  if (v < lo)
    return lo;
  if (v > hi)
    return hi;
  return v;
}

static void clampConfig(void) {
  cfg.brightness = clampf(cfg.brightness, 0.0f, 1.0f, 0.5f);
  cfg.time_scale = clampf(cfg.time_scale, 0.0f, MAX_TIME_SCALE, 1.0f);
}

void loadConfig() {
  prefs.begin("globe", true);
  cfg.brightness = prefs.getFloat("brightness", 0.5f);
  cfg.time_scale = prefs.getFloat("time_scale", 1.0f);
  cfg.has_utc = prefs.getBool("has_utc", false);
  cfg.utc_epoch = prefs.getULong64("utc", 0);

  prefs.getString("ssid", cfg.wifi_ssid, sizeof(cfg.wifi_ssid));
  prefs.getString("pass", cfg.wifi_pass, sizeof(cfg.wifi_pass));
  prefs.end();
  clampConfig();
}

void saveConfig() {
  prefs.begin("globe", false);
  prefs.putFloat("brightness", cfg.brightness);
  prefs.putFloat("time_scale", cfg.time_scale);
  prefs.putBool("has_utc", cfg.has_utc);
  prefs.putULong64("utc", cfg.utc_epoch);
  prefs.putString("ssid", cfg.wifi_ssid);
  prefs.putString("pass", cfg.wifi_pass);
  prefs.end();
}

WebServer server(80);
bool setupMode = false;
unsigned long setupStartTime = 0;

const char PAGE_HTML[] PROGMEM = R"rawliteral(
<!DOCTYPE html>
<html>
<head><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body>
<h2>Earth Globe Setup</h2>

<form action="/save" method="POST">
Brightness:<br>
<input type="range" min="0" max="1" step="0.01" name="brightness" value="%BRIGHT%"><br><br>

Time scale (1 = real time):<br>
<input type="number" step="any" min="0" max="1000" name="time" value="%TIME%"><br><br>

<button type="submit">Save & Reboot</button>
</form>

<br>
<form action="/recenter" method="POST">
<button type="submit">Recenter IMU</button>
</form>

<hr>
<h3>WiFi / Time</h3>

<form action="/wifi" method="POST">
SSID:<br>
<input name="ssid"><br>
Password:<br>
<input name="pass" type="password"><br><br>
<button type="submit">Save WiFi</button>
</form>

<br>
<form action="/ntp" method="POST">
<button type="submit">Sync NTP Now</button>
</form>

</body>
</html>
)rawliteral";

String page() {
  String p = PAGE_HTML;
  p.replace("%BRIGHT%", String(cfg.brightness));
  p.replace("%TIME%", String(cfg.time_scale));
  return p;
}

bool connectWiFiClient() {
  if (strlen(cfg.wifi_ssid) == 0)
    return false;

  // In setup mode keep the access point up while the station connects.
  WiFi.mode(setupMode ? WIFI_AP_STA : WIFI_STA);
  WiFi.begin(cfg.wifi_ssid, cfg.wifi_pass);

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED) {
    delay(250);
    if (millis() - start > WIFI_CONNECT_TIMEOUT_MS)
      return false;
  }
  return true;
}

// Connect with the stored credentials, sync the clock over NTP, disconnect.
// On success the system clock is set and the epoch is saved as a fallback.
bool syncNTP() {
  if (!connectWiFiClient()) {
    WiFi.disconnect(true);
    return false;
  }

  configTime(0, 0, "pool.ntp.org", "time.nist.gov");

  time_t now = 0;
  int retries = 20;
  while (retries-- && time(&now) < NTP_VALID_EPOCH) {
    delay(500);
  }
  WiFi.disconnect(true);

  if (now < NTP_VALID_EPOCH)
    return false;

  cfg.utc_epoch = now;
  cfg.has_utc = true;
  saveConfig();
  return true;
}

// Simulated time: real time since sync, sped up by cfg.time_scale.
time_t time_base = 0;
uint32_t time_base_ms = 0;

void resetTimeBase() {
  time(&time_base);
  time_base_ms = millis();
}

void startSetupWiFi() {
  setupMode = true;
  setupStartTime = millis();

  WiFi.mode(WIFI_AP);
  WiFi.softAP(SETUP_AP_SSID, SETUP_AP_PASS);

  server.on("/", []() { server.send(200, "text/html", page()); });

  server.on("/save", HTTP_POST, []() {
    cfg.brightness = server.arg("brightness").toFloat();
    cfg.time_scale = server.arg("time").toFloat();
    clampConfig();
    saveConfig();
    server.send(200, "text/plain", "Saved. Rebooting...");
    delay(500);
    ESP.restart();
  });

  server.on("/recenter", HTTP_POST, []() {
    if (!imu_ok) {
      server.send(503, "text/plain", "No IMU detected");
      return;
    }
    q_zero = bno.getQuat();
    server.send(200, "text/plain", "IMU recentered");
  });

  server.on("/ntp", HTTP_POST, []() {
    if (syncNTP())
      server.send(200, "text/plain", "NTP synced & saved");
    else
      server.send(500, "text/plain", "WiFi connect or NTP failed");
  });

  server.on("/wifi", HTTP_POST, []() {
    strlcpy(cfg.wifi_ssid, server.arg("ssid").c_str(), sizeof(cfg.wifi_ssid));
    strlcpy(cfg.wifi_pass, server.arg("pass").c_str(), sizeof(cfg.wifi_pass));
    saveConfig();
    server.send(200, "text/plain", "WiFi saved");
  });

  server.begin();
  Serial.println("🌐 Setup WiFi active @ 192.168.4.1");
}

// ================= SETUP =================
void setup() {
  Serial.begin(115200);
  delay(500);

  Wire.begin(I2C_SDA, I2C_SCL);

  imu_ok = bno.begin();
  if (imu_ok)
    bno.setExtCrystalUse(true);
  else
    Serial.println("⚠ BNO055 not detected, map stays fixed to the ball");

#ifdef LED_PIN_SOUTH
  FastLED.addLeds<LED_TYPE, LED_PIN, COLOR_ORDER>(leds, 0, NUM_LEDS / 2);
  FastLED.addLeds<LED_TYPE, LED_PIN_SOUTH, COLOR_ORDER>(
      leds, NUM_LEDS / 2, NUM_LEDS - NUM_LEDS / 2);
#else
  FastLED.addLeds<LED_TYPE, LED_PIN, COLOR_ORDER>(leds, NUM_LEDS);
#endif
  FastLED.setMaxPowerInVoltsAndMilliamps(LED_VOLTS, LED_MAX_MILLIAMPS);
  FastLED.setBrightness(BRIGHTNESS);
  FastLED.clear();

  // initial orientation = reference
  if (imu_ok)
    q_zero = bno.getQuat();

  loadConfig();

  FastLED.setBrightness(cfg.brightness * 255);
  pinMode(SETUP_BUTTON_PIN, INPUT_PULLUP);
  if (digitalRead(SETUP_BUTTON_PIN) == LOW) {
    startSetupWiFi();
  } else if (syncNTP()) {
    Serial.println("⏱ Clock set from NTP");
  } else if (cfg.has_utc) {
    // The ESP32 clock does not survive power-off. The last NTP time is
    // better than 1970, but it is stale: configure WiFi for correct time.
    struct timeval tv;
    tv.tv_sec = cfg.utc_epoch;
    tv.tv_usec = 0;
    settimeofday(&tv, nullptr);
    Serial.println("⚠ No NTP, clock set from last sync (stale)");
  } else {
    Serial.println("⚠ No NTP and no stored time, clock not set");
  }
  resetTimeBase();

  Serial.println("✅ Earth Globe started");
}

// ================= LOOP =================
void loop() {
  // ---------- SETUP MODE (WiFi config) ----------
  if (setupMode) {
    server.handleClient();

    if (millis() - setupStartTime > WIFI_TIMEOUT_MS) {
      Serial.println("⏱ Setup timeout, rebooting");
      ESP.restart();
    }
    return; // do NOT render while configuring
  }

  // ---------- TIME ----------
  // Real time since the time base, sped up by time_scale (1 = real time).
  double elapsed = (millis() - time_base_ms) * 0.001 * cfg.time_scale;
  time_t now = time_base + (time_t)elapsed;
  float frac = (float)(elapsed - floor(elapsed));
  struct tm utc;
  gmtime_r(&now, &utc);

  float utc_hours =
      utc.tm_hour + utc.tm_min / 60.0f + (utc.tm_sec + frac) / 3600.0f;

  // ---------- SUN POSITION ----------
  float sun_lat, sun_lon;
  led_sun_position(utc.tm_yday, utc_hours, &sun_lat, &sun_lon);

  // ---------- IMU ----------
  imu::Quaternion q_view(1, 0, 0, 0);
  if (imu_ok) {
    imu::Quaternion q_imu = bno.getQuat();

    // relative orientation to startup reference
    imu::Quaternion q_rel = quatMul(q_imu, quatInverse(q_zero));

    // camera quaternion = inverse
    q_view = quatInverse(q_rel);
  }

  // ---------- RENDER ----------
  led_render_quat(q_view.w(), q_view.x(), q_view.y(), q_view.z(), sun_lat,
                  sun_lon, (uint8_t *)leds);

  FastLED.show();

  // ---------- FRAME RATE (serial, every 10 s) ----------
  static uint32_t fps_start = millis();
  static uint32_t frames = 0;
  frames++;
  if (millis() - fps_start >= 10000) {
    Serial.printf("%.1f fps\n", frames * 1000.0f / (millis() - fps_start));
    fps_start = millis();
    frames = 0;
  }
}
