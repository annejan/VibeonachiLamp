# Printable globe in 16 parts

`globe_cad.py` builds the LED globe shell with
[SolidCraft](https://solidcraft.app) and exports 16 printable parts. It reads
the diameter and hole count from `BolDing.scad` (through `globe.py`), so
hole `i` is LED `i` of the firmware, as in the SCAD shell. The wall is 5 mm
(`WALL` in `globe_cad.py`), not the 8 mm of `BolDing.scad`: this uses about
35 % less filament and print time.

```sh
make cad        # all features, about PARTS_TIME_FULL
make cad-fast   # no engraved LED numbers, about 5 min, 15 GB RAM
make cad-test   # test piece: a 60 mm stretch of the seam, about 3 min
SOLIDCRAFT_CLI=/path/to/solidcraft-cli make cad
make cad CAD_JOBS=4   # fewer processes side by side: slower, less RAM
```

SolidCraft models on one CPU core, and the GPU does not help: it only
renders. So the build runs `CAD_JOBS` (default 8) `solidcraft-cli`
processes side by side. Each one makes the shared shell, seam and halves,
then only its own parts.

`SOLIDCRAFT_CLI` is the command that starts `solidcraft-cli`; it can be a
small wrapper script around the AppImage. The output goes to `cad/out/`:

| File | Contents |
|---|---|
| `North-ENE.3mf` … `South-ESE.3mf` | The 16 parts, each lying on a meridian face (z = 0) |
| `North-ENE.step` … `South-ESE.step` | The same parts in place (assembled), for other CAD programs |
| `globe-1.sc` … | The SolidCraft design of each job, with its timeline |
| `globe-1.json` … | The command script of each job |
| `globe.result.json` | Volume and bounding box of each part |

## The parts

The shell is cut at the equator and along 8 meridians, 45° apart. The
parts are named after the compass direction of their middle (ENE is
longitude 0° to 45°). With the 350 mm shell, each part is about
175 × 183 × 124 mm and fits on an UltiMaker 2 (223 × 223 × 205 mm).

- **Equator seam.** The seam is not flat. It weaves between the LED holes
  (`seam.py`), so no hole is cut in two. It also keeps LEDs 0 to n/2 − 1
  (the north chain) above it and the others (the south chain) below it, so
  no data wire crosses the seam that opens. The north half has a lip on the
  inside of the wall; the south half has a matching rabbet. 8 magnets
  (4 × 4 mm) in pockets on the seam hold the halves together. Where a magnet
  is, the lip and rabbet stop, and a small boss on the inside of the wall
  keeps 1.2 mm of plastic around the pocket.
- **Meridian seams.** Glue these. Each meridian face has 3 dowel holes for
  1.75 mm filament (1.9 mm holes, 6 mm deep each side). Glue the 8 parts of
  one half together before you put LEDs in: the data wires between
  consecutive holes cross the meridian seams.
- **LED seats.** Each hole is 5.3 mm through, for a 5 mm through-hole LED
  (for example PL9823-F5), with a 6.3 mm × 1.2 mm recess on the inside for
  the LED's base flange. In the 5 mm wall the LED dome stands about 3.8 mm
  out.
- **LED numbers.** The number of each hole is engraved on the inside of the
  wall, 7 mm from the hole, on the side away from the equator seam. North is
  up when you read them from the centre.

The values are at the top of `globe_cad.py`.

## Printing

Each part lies on its western meridian face. A part spans 45° of longitude,
so the inside of the wall never overhangs more than 45° and no supports are
necessary. The outside, which you see, does not overhang at all.

## Checks

The script stops if the seam comes closer than the seat radius plus
`SEAM_MARGIN` to a hole, or if it finds no place for a magnet or a dowel.
`globe.result.json` lists the volume and bounding box of each part.

## Test piece first

`make cad-test` builds 2 small pieces into `cad/out/test/`: 60 mm of the
equator seam around a magnet, with the lip and rabbet, LED seats, engraved
numbers and a dowel hole in one side face. Print them in the same material
and orientation as the real parts, and check:

- a 5 mm LED goes in from the inside and its flange sits in the recess;
- a magnet presses into each pocket, and the two pieces close at the seam;
- the lip slides into the rabbet without force and without play;
- 1.75 mm filament fits the dowel hole.

Change the values at the top of `globe_cad.py` if a fit is wrong.
