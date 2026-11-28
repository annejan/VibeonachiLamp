# Host builds of the LED engine. Firmware builds use PlatformIO (pio run -e esp32).
CC      ?= cc
CFLAGS  ?= -O2 -Wall -Wextra
INCS    := -Isrc -Igenerated

.PHONY: lib test clean

# Shared library for viewer.py
lib: lib/led_engine.so

lib/led_engine.so: src/led_engine.c src/led_engine.h src/globe_config.h
	$(CC) $(CFLAGS) $(INCS) -shared -fPIC $< -o $@ -lm

test: build/test_led_engine
	./build/test_led_engine

# The test includes led_engine.c itself, to reach the static helpers.
build/test_led_engine: test/host/test_led_engine.c src/led_engine.c src/led_engine.h src/globe_config.h
	@mkdir -p build
	$(CC) $(CFLAGS) $(INCS) test/host/test_led_engine.c -o $@ -lm

clean:
	rm -rf build
