# Host builds of the LED engine. Firmware builds use PlatformIO (pio run -e esp32).
CC      ?= cc
CFLAGS  ?= -O2 -Wall -Wextra
INCS    := -Isrc -Igenerated

# Override the LED count for host builds: make lib NUM_LEDS=1337
ifdef NUM_LEDS
CFLAGS  += -DNUM_LEDS=$(NUM_LEDS)
endif

.PHONY: lib test clean cad cad-fast cad-test

# Shared library for viewer.py
lib: lib/led_engine.so

# Always rebuild: NUM_LEDS may differ from the last build.
.PHONY: lib/led_engine.so

lib/led_engine.so: src/led_engine.c src/led_engine.h src/globe_config.h
	$(CC) $(CFLAGS) $(INCS) -shared -fPIC $< -o $@ -lm

test: build/test_led_engine
	./build/test_led_engine

# The test includes led_engine.c itself, to reach the static helpers.
build/test_led_engine: test/host/test_led_engine.c src/led_engine.c src/led_engine.h src/globe_config.h
	@mkdir -p build
	$(CC) $(CFLAGS) $(INCS) test/host/test_led_engine.c -o $@ -lm

# Printable globe parts from BolDing.scad's size and hole count, built with
# SolidCraft (cad/README.md). Set SOLIDCRAFT_CLI if solidcraft-cli is not on PATH.
# CAD_JOBS solidcraft-cli processes run side by side, each making some parts.
PYTHON ?= python3
CAD_JOBS ?= 8
cad:
	$(PYTHON) cad/globe_cad.py --jobs $(CAD_JOBS)

# The same without the engraved LED numbers: builds much faster
cad-fast:
	$(PYTHON) cad/globe_cad.py --no-numbers --jobs $(CAD_JOBS)

# A short stretch of the seam, to test LED, magnet, dowel and lip fit
cad-test:
	$(PYTHON) cad/globe_cad.py --test-piece

clean:
	rm -rf build
