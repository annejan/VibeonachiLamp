// globe_config.h – single source of truth for the firmware build.
// Both main.cpp and led_engine.c include this, so they can never disagree.
#pragma once

// Number of LEDs in the shell. Must match `hole_count` in BolDing.scad for
// the shell you actually printed (the committed gcode is the 400 version).
#define NUM_LEDS 400

// Power budget for the LED supply. FastLED scales brightness down so the
// estimated draw stays under this. Set it to what your 5 V supply and wiring
// can carry continuously. Worst case is ~60 mA per LED at full white.
#define LED_VOLTS 5
#define LED_MAX_MILLIAMPS 3000
