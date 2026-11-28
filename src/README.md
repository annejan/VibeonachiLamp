# Firmware

| File | Contents |
|---|---|
| `main.cpp` | ESP32 firmware: BNO055, clock and NTP, WiFi setup page, FastLED output |
| `led_engine.c`, `led_engine.h` | Renderer, see [led_engine.md](led_engine.md) |
| `globe_config.h` | `NUM_LEDS` and the LED power budget, shared by both |

Pins and other hardware settings are at the top of `main.cpp`. Build and
setup instructions are in the [main README](../README.md).
