# VibeonachiLamp – LED Earth globe

A 3D-printed sphere with addressable LEDs in a Fibonacci-spiral hole pattern.
The name is vibe + Fibonacci: the LED data chain follows the spiral from pole
to pole, and that is the point of the project. An ESP32 shows the Earth on it: a day texture lit by the real sun, and city
lights on the night side. A BNO055 orientation sensor tracks the ball. When
you roll the ball, the map stays in place relative to the room.

## How it works

1. The shell (`BolDing.scad`) has one radial hole per LED. Hole `i` is point
   `i` of a Fibonacci sphere, so the holes are spread evenly.
2. The firmware knows the position of every LED. It reads the ball
   orientation from the BNO055 and turns each LED position into a point on
   the Earth.
3. It calculates the subsolar point from the UTC time (declination and
   equation of time included). Each LED blends the day texture and the night
   texture by how high the sun stands at that point.
4. The map has the 23.44° axial tilt and turns once a day, so the lit side
   keeps facing the same direction in the room.

## Repository layout

| Path | Contents |
|---|---|
| `BolDing.scad` | Globe shell, split at the equator, with magnet pockets |
| `LampDing.scad` | Older 150 mm dome lamp |
| `cad/` | SolidCraft model of the 350 mm globe in 16 parts that print without supports ([details](cad/README.md)) |
| `top400.3mf`, `bottom400.3mf` | Slicer projects for the 400-LED shell, about 23 h per half in ABS (gcode is not in git, slice these) |
| `src/main.cpp` | Firmware: IMU, time, WiFi setup page, FastLED output |
| `src/led_engine.c`, `src/led_engine.h` | Renderer, plain C, also builds on the host ([API](src/led_engine.md)) |
| `src/globe_config.h` | LED count and power budget, shared by firmware and renderer |
| `generated/*.h` | Textures as C arrays, made by `tools/prepare_textures.py` |
| `test/host/` | Host tests for the renderer |
| `viewer.py` | Desktop preview that runs the C renderer |
| `bol_sim.py` | Pure-Python simulator |
| `globe.py` | Shared geometry for the Python scripts: reads the shell parameters from `BolDing.scad` |
| `wiring.py`, `harknes.py`, `power.py`, `space.py`, `clustering.py`, `ledpos.py` | Design scripts for data wiring, power injection and free space inside |

## Hardware

| Part | Connection |
|---|---|
| ESP32 dev board (`esp32dev`) | |
| WS2812B LEDs, GRB | north chain on GPIO 5, south chain on GPIO 18 |
| BNO055, I2C address `0x28` | SDA GPIO 21, SCL GPIO 22 |
| Setup button | GPIO 0 (the BOOT button on most boards) |
| Magnets, 4 × 4 mm, 8 pieces | pockets on the equator of the shell |

### Data wiring

The data chain follows the Fibonacci spiral: LED 0 in hole 0, LED 1 in
hole 1, and so on. This is deliberate. Each data wire runs from one hole to
the next hole in the spiral, so the wires inside the shell trace the spiral
pattern. Set `show_numbers = true` in `BolDing.scad` to engrave the numbers
on the inside of the shell.

With `show_cable_entry = true` (the default) the hole closest to the south
pole is a cable entry instead of an LED hole: the power cable enters there,
and the shell keeps exactly `hole_count` holes in total. The last LED of the
south chain then has no hole of its own and is left unmounted; the chain is
one LED shorter than `hole_count`. Set `show_cable_entry = false` for a
shell where every hole is an LED hole.

Consecutive holes are about 137.5° apart around the axis, so a data wire can
be up to about 1.9 × the inner radius long near the equator. That is no
problem for WS2812B, because each LED regenerates the signal.

`wiring.py` draws the data chains and prints wire lengths and frame time
per chain. It shows the split version (two chains) by default; set
`chains_mode` to `"all"` for one chain. `python wiring.py out.png` saves the
plot instead of opening a window.

Only the power wiring is laid out for short runs; see below.

The firmware drives two chains, one per half of the shell:

- north chain: LED 0 at the north pole to LED `NUM_LEDS / 2 - 1` at the
  equator, on GPIO 5
- south chain: LED `NUM_LEDS / 2` at the equator to the last LED at the
  south pole, on GPIO 18

Both chains are sent at the same time. WS2812B needs about 30 µs per LED, so
a frame of 1337 LEDs takes 20 ms with two chains, and 40 ms with one. For a
single chain, remove `LED_PIN_SOUTH` in `src/main.cpp`.

With an odd LED count, the middle LED sits exactly on the equator, on the
split line of the shell, and belongs to the south chain.

The firmware prints the frame rate on the serial port every 10 seconds.

### Power

At full white a WS2812B draws about 60 mA, so 1337 LEDs can draw 80 A at
5 V.
The firmware limits the estimated current to `LED_MAX_MILLIAMPS` in
`src/globe_config.h` (3000 mA by default). Set this value to what your supply
and wiring can carry. Inject power at several points; `power.py` suggests
where.

## Configuration

Change these values together:

- `NUM_LEDS` in `src/globe_config.h`
- `hole_count` in `BolDing.scad`

Both are set to 1337. The LED positions depend on the total count, so
firmware built for one count shows a scrambled map on a shell with another.
For the printed 400-LED shell (`top400.3mf`, `bottom400.3mf`), set both to
400.

The Python scripts read `diameter`, `thickness_x10` and `hole_count` from
`BolDing.scad` through `globe.py`, so they always describe the shell in the
SCAD file.

## Building

Firmware (PlatformIO):

```sh
pio run -e esp32
pio run -e esp32 -t upload
```

Only the `esp32` environment builds the current firmware. The
`nanoatmega328` and `d1mini` environments are from an earlier version.
The `esp32` environment is pinned to `platformio/espressif32` 6.x. Without
the pin, PlatformIO picks the highest installed version, which can be a
pioarduino release that this project does not build with.

Rendering the shell: OpenSCAD 2021.01 cannot CGAL-render the full 1337-hole
pattern; it dies with "CGAL Cache insert failed". Use a newer OpenSCAD
snapshot (2025.12 or later) for that. Up to a few hundred holes, 2021.01 is
fine.

Textures, after changing `world_day.png` or `world_night.png`:

```sh
python tools/prepare_textures.py
```

Renderer tests and the desktop preview:

```sh
make test          # host tests
make lib                 # lib/led_engine.so for viewer.py, 1337 LEDs
make lib NUM_LEDS=400    # same, for another LED count
python viewer.py         # 2 simulated hours per second
python bol_sim.py        # pure-Python version
```

In `viewer.py`, drag with the left mouse button to turn the ball. The map
stays in place, as the IMU makes it do on the globe. The left and right
arrow keys move the camera around the globe. Esc or Q quits.
`python viewer.py --snapshot out.png` also saves a frame after 3 seconds.
The viewer gamma-encodes the LED values, because LED brightness is linear
and screen pixels are not.

In `bol_sim.py`, drag with the mouse to turn the globe, and use WASD or the
arrow keys to move the camera. Esc or Q quits.

The Python tools need `pygame`, `Pillow`, `numpy` and `matplotlib`.

## Using the globe

At power-on the globe connects to the stored WiFi network and sets its clock
over NTP. Without WiFi it uses the time of the last NTP sync. That time is
stale, because the ESP32 clock stops when the power is off.

The orientation of the ball at power-on is the reference position. If the
BNO055 is not detected, the globe still runs, but the map stays fixed to the
ball instead of to the room. The serial port shows a warning.

### Setup mode

1. Hold the BOOT button and switch on the globe.
2. Connect to the WiFi network `EarthGlobe-Setup` with the password
   `vibeonachi`. Change `SETUP_AP_PASS` in `src/main.cpp` to use your own
   password (at least 8 characters).
3. Open `http://192.168.4.1`.

On the setup page you can:

- set the brightness and the time scale (1 = real time, 240 = one day in
  6 minutes)
- enter the WiFi network for NTP
- sync the clock now
- make the current orientation the reference ("Recenter IMU")

"Save & Reboot" stores the settings. Setup mode ends after 5 minutes and the
globe restarts.
