"""Build the LED globe shell in SolidCraft, as 16 printable parts.

Reads diameter and hole count from BolDing.scad (through globe.py), writes
a SolidCraft command script and runs it with solidcraft-cli. Hole i is
LED i of the firmware, as in BolDing.scad. The wall is WALL thick, not
the thickness in BolDing.scad.

The globe is cut at the equator and along meridians every 45 degrees
into 16 parts that fit an UltiMaker 2 bed. Each part spans 45 degrees of
longitude, so laid on a meridian face no overhang is steeper than 45
degrees and no part needs supports:
- The equator seam weaves between the LED holes (cad/seam.py), with the
  north chain's LEDs above it and the south chain's below. The north
  half has a lip on the inside of the wall, the south half a matching
  rabbet, and 8 magnets hold them together. This seam opens.
- The meridian seams are glued: filament dowels (1.75 mm) in pin holes
  line the parts up. A hole on a meridian seam is whole again once glued.

Usage:
  python cad/globe_cad.py [--no-numbers] [--jobs N] [--script-only]
                          [--out-dir DIR]
  SOLIDCRAFT_CLI=/path/to/solidcraft-cli python cad/globe_cad.py
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from globe import fibonacci_points, north_indices, scad_params  # noqa: E402
from seam import angdiff, plan_seam  # noqa: E402

# =====================================================
# Design values (mm). Shell size and hole count come from BolDing.scad.
# =====================================================
WALL = 5.0             # wall thickness (BolDing.scad has 8 mm)
LED_HOLE_D = 5.3       # through hole for a 5 mm LED body
SEAT_D = 6.3           # recess for the LED's base flange, from the inside
SEAT_DEPTH = 1.2       # flange recess depth: the LED dome stands ~3.8 mm out

LIP_W = 2.4            # lip thickness, on the inside of the wall
LIP_H = 3.0            # lip height below the seam
GAP = 0.25             # clearance between lip and rabbet
SEAM_MARGIN = 1.2      # extra space between a seat and the seam band
SEAM_SIMPLIFY = 0.15   # max deviation when merging seam samples

MAGNET_D = 4.2         # pocket for a 4 x 4 mm magnet
MAGNET_DEPTH = 2.1     # pocket depth in each half
MAGNET_KEEP = 5.5      # no lip or rabbet within this radius of a magnet
MAGNET_HOLE_CLEAR = 6.8  # magnet centre to LED hole centre, at least
MAGNET_SKIN = 1.2      # wall left around a magnet pocket
BOSS_H = 4.5           # boss on the inside at each magnet: height each side
HOLE_IN = 4.0          # LED hole cutters start this far inside the wall

PIN_D = 1.9            # dowel hole for 1.75 mm filament
PIN_DEPTH = 6.0        # dowel hole depth in each part
PINS_PER_FACE = 3

TEST_HALF_WIDTH = 10.0   # test piece: degrees of longitude each side
TEST_HALF_HEIGHT = 22.0  # test piece: mm above and below the equator

NUM_HEIGHT = 3.5       # engraved hole numbers: cap height
NUM_OFFSET = 7.0       # from the hole centre, towards the nearest pole
NUM_DEPTH = 0.8

WEDGE_L = 500.0        # size of the seam wedges, well outside the shell
EPS = 2.0              # cutters start this far outside the faces they cut

SECTORS = 8            # parts per half, each 360 / SECTORS degrees wide
SECTOR_NAMES = ["ENE", "NNE", "NNW", "WNW", "WSW", "SSW", "SSE", "ESE"]
MERIDIANS = np.radians(np.arange(SECTORS) * 360.0 / SECTORS)
COLORS = ["#d9733b", "#3b8fd9", "#e0b23a", "#4db36b"]


def cmd(command, **params):
    return {"command": command, "params": params}


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def geo(lat, lon, r=1.0):
    return r * np.array([math.cos(lat) * math.cos(lon),
                         math.cos(lat) * math.sin(lon), math.sin(lat)])


# =====================================================
# Geometry planning (pure Python)
# =====================================================
def simplify_seam(phi, z, tol, r_mid):
    """Merge seam samples where the seam stays within tol (mm) of a
    straight run (Douglas-Peucker on the closed curve). Returns the indices
    of the samples kept, in order."""
    n = len(phi)
    # unroll the loop from a sample on the equator, and close it
    start = int(np.argmin(np.abs(z)))
    order = (np.arange(n + 1) + start) % n
    s = r_mid * (np.arange(n + 1) * 2 * np.pi / n)
    pts = np.column_stack([s, z[order]])

    keep = [0]
    stack = [(0, n)]
    while stack:
        i0, i1 = stack.pop()
        if i1 - i0 < 2:
            continue
        a, b = pts[i0], pts[i1]
        ab = b - a
        q = pts[i0 + 1:i1] - a
        d = np.abs(ab[0] * q[:, 1] - ab[1] * q[:, 0]) / np.hypot(*ab)
        k = int(np.argmax(d))
        if d[k] > tol:
            m = i0 + 1 + k
            keep.append(m)
            stack += [(i0, m), (m, i1)]
    return [int(order[i]) for i in sorted(keep)]


def seam_vertices(phi, z, keep, r_mid):
    """3D unit directions of the seam polygon vertices."""
    return [geo(z[k] / r_mid, phi[k]) for k in keep]


def geodesic_clearance(verts, dirs, r_mid, band_below, steps=40):
    """Smallest distance from a hole to the seam band, on the seam as built:
    great-circle arcs between the vertices."""
    lat = np.arcsin(np.clip(dirs[:, 2], -1, 1))
    lon = np.arctan2(dirs[:, 1], dirs[:, 0])
    zh = r_mid * lat
    worst = np.inf
    n = len(verts)
    for k in range(n):
        a, b = verts[k], verts[(k + 1) % n]
        om = math.acos(np.clip(a @ b, -1, 1))
        for t in np.linspace(0, 1, steps, endpoint=False):
            if om < 1e-9:
                p = a
            else:
                p = (math.sin((1 - t) * om) * a + math.sin(t * om) * b) \
                    / math.sin(om)
            pl, pp = math.asin(p[2]), math.atan2(p[1], p[0])
            zz = r_mid * pl
            ds = np.abs(r_mid * angdiff(lon, pp))
            dz = np.where(zh > zz, zh - zz,
                          np.where(zh < zz - band_below,
                                   zz - band_below - zh, 0.0))
            worst = min(worst, float(np.min(np.hypot(ds, dz))))
    return worst


def seam_z_at(phi_s, z_s, lon):
    """Seam height (mm on the mid sphere) at longitude lon, linear between
    samples."""
    n = len(phi_s)
    f = (lon - phi_s[0]) % (2 * np.pi) / (2 * np.pi) * n
    i = np.floor(f).astype(int) % n
    t = f - np.floor(f)
    return z_s[i] * (1 - t) + z_s[(i + 1) % n] * t


def choose_magnets(phi_s, z_s, dirs, r_mid, count=8, min_gap_deg=20):
    """Magnet spots on the seam: flat seam, far from holes and from the
    meridian seams, spread around the equator. Returns (lon, z_mm) pairs."""
    lat = np.arcsin(np.clip(dirs[:, 2], -1, 1))
    lon = np.arctan2(dirs[:, 1], dirs[:, 0])
    zh = r_mid * lat
    n = len(phi_s)
    ds = 2 * np.pi * r_mid / n
    k = int(round(5 / ds))
    meridians = MERIDIANS
    cands = []
    for m in range(n):
        p = phi_s[m] % (2 * np.pi)
        if np.min(np.abs(r_mid * angdiff(p, meridians))) < 15:
            continue
        span = z_s[[(m + j) % n for j in range(-k, k + 1)]]
        if np.ptp(span) > 0.5:
            continue
        d = np.min(np.hypot(r_mid * angdiff(lon, p), zh - z_s[m]))
        if d >= MAGNET_HOLE_CLEAR:
            cands.append((p, z_s[m]))
    # the spot nearest each of `count` evenly spaced longitudes, kept
    # min_gap_deg away from the spots already taken
    spots = []
    gap = math.radians(min_gap_deg)
    for q in range(count):
        target = 2 * np.pi * (q + 0.5) / count
        ok = [c for c in cands
              if all(abs(angdiff(c[0], s_[0])) >= gap for s_ in spots)]
        if not ok:
            raise RuntimeError("no magnet spot near %.0f deg"
                               % math.degrees(target))
        spots.append(min(ok, key=lambda c: abs(angdiff(c[0], target))))
    return spots


def choose_pins(dirs, ri, R, hemisphere, n_pins):
    """Dowel spots on each meridian half-plane of one hemisphere.
    Returns a list of (plane_lon, lat)."""
    clear = PIN_D / 2 + SEAT_D / 2 + 0.8
    lo, hi = 14.0, 78.0
    out = []
    for plane_lon in MERIDIANS:
        cands = []
        for latd in np.arange(lo, hi, 0.5):
            lat = math.radians(latd) * hemisphere
            best = pin_clearance(dirs, ri, R, plane_lon, lat)
            if best >= clear:
                cands.append((latd, best))
        # spread n_pins over the range, the best spot in each part
        bounds = np.linspace(lo, hi, n_pins + 1)
        for b0, b1 in zip(bounds[:-1], bounds[1:]):
            # not on the window edges, so two dowels never meet there
            win = [c for c in cands if b0 + 3 <= c[0] < b1 - 3]
            if not win:
                raise RuntimeError("no dowel spot at lon %.0f, lat %.0f-%.0f"
                                   % (math.degrees(plane_lon), b0, b1))
            latd = max(win, key=lambda c: c[1])[0]
            out.append((plane_lon, math.radians(latd) * hemisphere))
    return out


def pin_clearance(dirs, ri, R, plane_lon, lat):
    """Smallest distance from a dowel hole axis on the meridian plane at
    plane_lon, at latitude lat, to any LED hole axis."""
    r_mid = (ri + R) / 2
    normal = np.array([-math.sin(plane_lon), math.cos(plane_lon), 0])
    c = geo(lat, plane_lon, r_mid)
    best = np.inf
    for p in c + np.outer(np.linspace(-PIN_DEPTH, PIN_DEPTH, 13), normal):
        t = np.clip(dirs @ p, ri - EPS, R + EPS)
        best = min(best, float(np.linalg.norm(p - dirs * t[:, None],
                                              axis=1).min()))
    return best


def test_pin(dirs, ri, R, plane_lons, hemisphere):
    """Dowel spot on one of the test piece's side faces: 6 to 20 mm from
    the equator, as far from the LED holes as it gets.
    Returns (plane_lon, lat)."""
    r_mid = (ri + R) / 2
    spots = [(pl, math.asin(zz / r_mid) * hemisphere)
             for pl in plane_lons for zz in np.arange(6.0, 20.0, 0.25)]
    best = max(spots, key=lambda sp: pin_clearance(dirs, ri, R, *sp))
    if pin_clearance(dirs, ri, R, *best) < PIN_D / 2 + SEAT_D / 2 + 0.8:
        raise RuntimeError("no dowel spot on the test piece")
    return best


def in_sector(p, lon_a, lon_b, margin):
    """True when a point (or anything within margin of it) reaches the
    sector between the meridian half-planes at lon_a and lon_b (less than
    180 degrees apart)."""
    na = np.array([-math.sin(lon_a), math.cos(lon_a)])
    nb = np.array([math.sin(lon_b), -math.cos(lon_b)])
    return na @ p[:2] > -margin and nb @ p[:2] > -margin


def magnet_centre(mlon, mz, R):
    """Magnet pocket axis point: MAGNET_SKIN inside the outer wall."""
    c = geo(0, mlon, R - MAGNET_SKIN - MAGNET_D / 2)
    c[2] = mz
    return c


def near_boss(p, magnets, R, margin):
    """True when p is within margin of a magnet boss (as a vertical
    cylinder, BOSS_H high each side of the seam)."""
    for mlon, mz in magnets:
        c = magnet_centre(mlon, mz, R)
        if (np.hypot(p[0] - c[0], p[1] - c[1]) < MAGNET_D / 2 + MAGNET_SKIN
                + margin and abs(p[2] - mz) < BOSS_H + margin):
            return True
    return False


def number_frame(d, ri, in_north, flip=False):
    """Sketch plane for the number of the hole along d: on the inside of
    the wall, NUM_OFFSET away from the hole, readable from the centre with
    north up. The number goes towards the pole of the hole's own half, away
    from the equator seam; near a pole it goes towards the equator instead.
    flip puts it on the other side of the hole.
    Returns (direction of the number centre, x_dir, y_dir)."""
    e = np.cross([0, 0, 1.0], d)
    e /= np.linalg.norm(e)
    up = np.cross(d, e)                 # towards the north pole
    sgn = 1.0 if in_north else -1.0
    pole_dist = ri * math.acos(min(1.0, abs(d[2])))
    if pole_dist < NUM_OFFSET + NUM_HEIGHT:
        sgn = -sgn
    if flip:
        sgn = -sgn
    c = unit(ri * d + sgn * NUM_OFFSET * up)
    e2 = np.cross([0, 0, 1.0], c)
    e2 /= np.linalg.norm(e2)
    y_dir = np.cross(c, e2)             # north, along the wall
    x_dir = np.cross(c, y_dir)          # right, seen from the centre
    return c, x_dir, y_dir


# =====================================================
# Command script
# =====================================================
def build_script(numbers=True, export_dir=None, test_piece=False, only=None,
                 log=print):
    """The command script. only: names of the parts to make (all if None)."""
    p = scad_params()
    R, t, n = p["R"], WALL, p["hole_count"]
    ri = R - t
    r_mid = R - t / 2
    dirs = fibonacci_points(n)
    lat = np.arcsin(np.clip(dirs[:, 2], -1, 1))
    lon = np.arctan2(dirs[:, 1], dirs[:, 0])

    # --- seam ---
    band = LIP_H + GAP
    clear = SEAT_D / 2 + SEAM_MARGIN
    # LED i goes in the north half exactly when it is on the north chain, so
    # no data wire crosses the seam that opens
    side = -np.ones(n)
    side[list(north_indices(n))] = 1
    phi_s, z_s = plan_seam(dirs, r_mid, clear + 0.3, band, side=side)
    keep = simplify_seam(phi_s, z_s, SEAM_SIMPLIFY, r_mid)
    verts = seam_vertices(phi_s, z_s, keep, r_mid)
    got = geodesic_clearance(verts, dirs, r_mid, band)
    log("seam: %d samples -> %d wedges, z %.1f..%.1f mm, clearance %.2f mm"
        " (need %.2f)" % (len(phi_s), len(verts), z_s.min(), z_s.max(),
                          got, clear))
    if got < clear - 0.05:
        raise RuntimeError("seam too close to a hole")

    north = r_mid * lat > seam_z_at(phi_s, z_s, lon)
    if np.any(north != (side > 0)):
        raise RuntimeError("seam does not follow the chain split")
    magnets = choose_magnets(phi_s, z_s, dirs, r_mid)
    pins = {+1: choose_pins(dirs, ri, R, +1, PINS_PER_FACE),
            -1: choose_pins(dirs, ri, R, -1, PINS_PER_FACE)}
    log("holes: %d north, %d south; %d magnets; %d dowels"
        % (north.sum(), (~north).sum(), len(magnets),
           sum(len(v) for v in pins.values())))

    c = []
    add = c.append
    # --- shell ---
    add(cmd("solid.sphere", radius=R, body_name="Shell", name="Shell outer"))
    add(cmd("solid.sphere", radius=ri, operation="cut", targets=["Shell"],
            name="Shell inner"))

    # --- seam region: everything above the seam, as wedges from the centre
    add(cmd("sketch.create", plane="XY", name="Apex"))
    add(cmd("sketch.point", point=[0, 0]))
    add(cmd("sketch.finish"))
    top = np.array([0, 0, WEDGE_L])
    wedge_names = []
    for k, a in enumerate(verts):
        b = verts[(k + 1) % len(verts)]
        A, B = WEDGE_L * a, WEDGE_L * b
        x = unit(B - A)
        v = top - A
        y = unit(v - x * (v @ x))
        add(cmd("sketch.create", name=f"Seam{k}",
                plane={"origin": A.tolist(), "x_dir": x.tolist(),
                       "y_dir": y.tolist()}))
        add(cmd("sketch.line", closed=True,
                points=[[0, 0], [float((B - A) @ x), 0],
                        [float(v @ x), float(v @ y)]]))
        add(cmd("sketch.finish"))
        add(cmd("solid.loft", body_name=f"W{k}", name=f"Seam wedge {k}",
                sections=[{"sketch": f"Seam{k}"},
                          {"sketch": "Apex", "point": "p1"}]))
        wedge_names.append(f"W{k}")
    add(cmd("solid.combine", target="W0", tools=wedge_names[1:],
            operation="join", name="Above seam"))
    add(cmd("body.rename", body="W0", name="Above"))
    add(cmd("solid.move", bodies=["Above"], copy=True,
            translate=[0, 0, -LIP_H], body_name="AboveLip", name="Lip line"))
    add(cmd("solid.move", bodies=["Above"], copy=True,
            translate=[0, 0, -band], body_name="AboveRabbet",
            name="Rabbet line"))

    # --- lip (north) and rabbet (south), interrupted at the magnets ---
    add(cmd("solid.sphere", radius=ri + LIP_W, body_name="Lip",
            name="Lip ring"))
    add(cmd("solid.sphere", radius=ri, operation="cut", targets=["Lip"],
            name="Lip ring inside"))
    add(cmd("solid.combine", target="Lip", tools=["AboveLip"],
            operation="intersect", name="Lip band"))
    add(cmd("solid.sphere", radius=ri + LIP_W + GAP, body_name="Rabbet",
            name="Rabbet ring"))
    add(cmd("solid.sphere", radius=ri - 1, operation="cut",
            targets=["Rabbet"], name="Rabbet ring inside"))
    add(cmd("solid.combine", target="Rabbet", tools=["AboveRabbet"],
            operation="intersect", name="Rabbet band"))
    keep_names = []
    for m, (mlon, mz) in enumerate(magnets):
        base = geo(0, mlon, ri + LIP_W / 2)
        base[2] = mz - band - 3
        for part in ("Lip", "Rabbet"):
            nm = f"Keep{part}{m}"
            add(cmd("solid.cylinder", radius=MAGNET_KEEP, height=band + 6,
                    base=base.tolist(), operation="new", body_name=nm,
                    name=f"Magnet keep-out {part} {m}"))
            keep_names.append((part, nm))
    add(cmd("solid.combine", target="Lip",
            tools=[nm for part, nm in keep_names if part == "Lip"],
            operation="cut", name="Lip gaps"))
    add(cmd("solid.combine", target="Rabbet",
            tools=[nm for part, nm in keep_names if part == "Rabbet"],
            operation="cut", name="Rabbet gaps"))

    # --- magnet bosses: the wall is thinner than the magnet with skin on
    # both sides, so each magnet gets a boss on the inside. The halves
    # split it like the wall ---
    boss_r = MAGNET_D / 2 + MAGNET_SKIN
    if R - 2 * MAGNET_SKIN - MAGNET_D < ri:
        bosses = []
        for m, (mlon, mz) in enumerate(magnets):
            # the axis a little further in, so the boss stays inside the
            # outer sphere and does not touch it
            base = magnet_centre(mlon, mz, R - 0.5)
            base[2] = mz - BOSS_H
            nm = f"Boss{m}"
            add(cmd("solid.cylinder", radius=boss_r, height=2 * BOSS_H,
                    base=base.tolist(), operation="new", body_name=nm,
                    name=f"Magnet boss {m}"))
            bosses.append(nm)
        add(cmd("solid.combine", target="Shell", tools=bosses,
                operation="join", name="Shell bosses"))

    # --- halves ---
    add(cmd("solid.move", bodies=["Shell"], copy=True, body_name="North",
            name="North copy"))
    add(cmd("solid.combine", target="North", tools=["Above"],
            operation="intersect", keep_tools=True, name="North half"))
    add(cmd("solid.combine", target="North", tools=["Lip"], operation="join",
            name="North lip"))
    add(cmd("body.rename", body="Shell", name="South"))
    add(cmd("solid.combine", target="South", tools=["Above", "Rabbet"],
            operation="cut", name="South half"))

    # --- magnet pockets ---
    for half in ("North", "South"):
        tools = []
        for m, (mlon, mz) in enumerate(magnets):
            base = magnet_centre(mlon, mz, R)
            base[2] = mz - MAGNET_DEPTH
            nm = f"Mag{half}{m}"
            add(cmd("solid.cylinder", diameter=MAGNET_D,
                    height=2 * MAGNET_DEPTH, base=base.tolist(),
                    operation="new", body_name=nm, name=f"Magnet {half} {m}"))
            tools.append(nm)
        add(cmd("solid.combine", target=half, tools=tools, operation="cut",
                name=f"{half} magnet pockets"))

    def sector_region(body, lon_a, lon_b, height):
        far = 2 * R
        add(cmd("sketch.create", plane="XY", name=f"{body}Sketch"))
        add(cmd("sketch.line", closed=True, points=[
            [0, 0], [far * math.cos(lon_a), far * math.sin(lon_a)],
            [far * math.cos(lon_b), far * math.sin(lon_b)]]))
        add(cmd("sketch.finish"))
        add(cmd("solid.extrude", sketch=f"{body}Sketch", distance=height,
                direction="symmetric", operation="new", body_name=body,
                name=f"{body} region"))

    # --- parts ---
    # Each part: name, hemisphere, colour, reach(point, margin) telling
    # whether a feature at that point can touch it, its dowel spots, and the
    # turns that lay it on its print face.
    parts = []
    if not test_piece:
        # 16 parts: each half cut into sectors between the meridians. Each
        # lies on its western meridian face, so it stands R sin(45 deg)
        # high and no overhang is steeper than 45 degrees.
        wanted = [(half, k) for half in ("North", "South")
                  for k in range(SECTORS)
                  if only is None or f"{half}-{SECTOR_NAMES[k]}" in only]
        sectors = sorted({k for _, k in wanted})
        for k in sectors:
            lon_a = float(MERIDIANS[k])
            lon_b = lon_a + 2 * math.pi / SECTORS
            sector_region(f"Sector{k}", lon_a, lon_b, 4 * R)
        for half, hs in (("North", 1), ("South", -1)):
            for k in sorted(k for h, k in wanted if h == half):
                lon_a = float(MERIDIANS[k])
                lon_b = lon_a + 2 * math.pi / SECTORS
                name = f"{half}-{SECTOR_NAMES[k]}"
                parts.append(dict(
                    name=name, hs=hs, color=COLORS[k % len(COLORS)],
                    reach=lambda p_, m, a=lon_a, b=lon_b: in_sector(p_, a, b, m),
                    pins=pins[hs],
                    lay=[([0, 0, 1], -math.degrees(lon_a)),
                         ([1, 0, 0], 90)]))
                add(cmd("solid.move", bodies=[half], copy=True,
                        body_name=name, name=f"{name} copy"))
                add(cmd("solid.combine", target=name, tools=[f"Sector{k}"],
                        operation="intersect", keep_tools=True,
                        name=f"{name} sector"))
            add(cmd("solid.remove", bodies=[half], name=f"{half} used up"))
        add(cmd("solid.remove", bodies=[f"Sector{k}" for k in sectors],
                name="Sectors used up"))
    else:
        # Test piece: a short stretch of the seam around the first magnet,
        # between two meridian planes, with a dowel hole in one side face.
        mlon = magnets[0][0]
        lon_a = mlon - math.radians(TEST_HALF_WIDTH)
        lon_b = mlon + math.radians(TEST_HALF_WIDTH)
        sector_region("Region", lon_a, lon_b, 2 * TEST_HALF_HEIGHT)

        def reach(p_, m):
            lon_p = math.atan2(p_[1], p_[0])
            d = R * max(angdiff(lon_a, lon_p), angdiff(lon_p, lon_b), 0)
            return d < m + 1 and abs(p_[2]) < TEST_HALF_HEIGHT + m + 1

        for half, hs, qi in (("North", 1, 0), ("South", -1, 1)):
            name = f"Test-{half}"
            spot = test_pin(dirs, ri, R, (lon_a, lon_b), hs)
            parts.append(dict(name=name, hs=hs, color=COLORS[qi], reach=reach,
                              pins=[spot],
                              lay=[([0, 0, 1], -math.degrees(lon_a)),
                                   ([1, 0, 0], 90)]))
            add(cmd("body.rename", body=half, name=name))
            add(cmd("solid.combine", target=name, tools=["Region"],
                    operation="intersect", keep_tools=True,
                    name=f"{name} region"))
        add(cmd("solid.remove", bodies=["Region"], name="Region used up"))

    # --- holes, numbers and dowels per part ---
    hole_r = SEAT_D / 2 + 0.5
    for part in parts:
        name, hs, reach = part["name"], part["hs"], part["reach"]
        tools = []
        for i in range(n):
            if bool(north[i]) != (hs > 0):
                continue
            u = dirs[i]
            if not reach(u * R, hole_r):
                continue
            base = ((ri - HOLE_IN) * u).tolist()
            add(cmd("solid.cylinder", diameter=LED_HOLE_D,
                    height=HOLE_IN + t + EPS, base=base, axis=u.tolist(),
                    operation="new", body_name=f"H{name}{i}"))
            add(cmd("solid.cylinder", diameter=SEAT_D,
                    height=HOLE_IN + SEAT_DEPTH, base=base, axis=u.tolist(),
                    operation="new", body_name=f"S{name}{i}"))
            tools += [f"H{name}{i}", f"S{name}{i}"]
            if numbers:
                # not on a magnet boss: there it would be buried
                for flip in (False, True):
                    cdir, x_dir, y_dir = number_frame(u, ri, bool(north[i]),
                                                      flip)
                    if not near_boss(cdir * ri, magnets, R, 5):
                        break
                else:
                    log("no room for number %d" % i)
                    continue
                if not reach(cdir * ri, 8):
                    continue
                o = (ri - 0.3) * cdir
                sk = f"Num{name}{i}"
                add(cmd("sketch.create", name=sk,
                        plane={"origin": o.tolist(), "x_dir": x_dir.tolist(),
                               "y_dir": y_dir.tolist()}))
                add(cmd("sketch.text", text=str(i), at=[0, 0],
                        height=NUM_HEIGHT, align="center",
                        vertical_align="middle"))
                add(cmd("sketch.finish"))
                # one body per digit: name them all, or only the first
                # digit gets cut
                glyphs = [f"N{name}{i}_{k}" for k in range(len(str(i)))]
                add(cmd("solid.extrude", sketch=sk, distance=0.3 + NUM_DEPTH,
                        direction="negative", operation="new",
                        body_names=glyphs))
                tools += glyphs
        # dowels on the meridian faces of this part
        for plane_lon, plat in part["pins"]:
            normal = np.array([-math.sin(plane_lon), math.cos(plane_lon), 0])
            cpt = geo(plat, plane_lon, r_mid)
            if not reach(cpt, 1):
                continue
            base = cpt - PIN_DEPTH * normal
            nm = f"P{name}{len(tools)}"
            add(cmd("solid.cylinder", diameter=PIN_D, height=2 * PIN_DEPTH,
                    base=base.tolist(), axis=normal.tolist(),
                    operation="new", body_name=nm))
            tools.append(nm)
        add(cmd("solid.combine", target=name, tools=tools, operation="cut",
                name=f"{name} holes"))
        add(cmd("appearance.assign", bodies=[name], color=part["color"]))

    if export_dir:
        export_dir = Path(export_dir)
        # each part in place (assembled), for other CAD programs
        for part in parts:
            add(cmd("file.export", bodies=[part["name"]],
                    path=str(export_dir / f"{part['name']}.step")))
        # Each part lies on a meridian face: turn it so that face is on the
        # bed (z = 0) and the part stands above it.
        for part in parts:
            for axis, deg in part["lay"]:
                add(cmd("solid.move", bodies=[part["name"]], axis=axis,
                        origin=[0, 0, 0], angle=f"{deg} deg",
                        name=f"{part['name']} on its print face"))
            add(cmd("file.export", bodies=[part["name"]],
                    path=str(export_dir / f"{part['name']}.3mf")))
    return {"commands": c}, [part["name"] for part in parts]


def find_cli():
    env = os.environ.get("SOLIDCRAFT_CLI")
    if env:
        return env.split()
    for name in ("solidcraft-cli",):
        if shutil.which(name):
            return [name]
    raise SystemExit("solidcraft-cli not found: set SOLIDCRAFT_CLI")


def part_names():
    return [f"{half}-{q}" for half in ("North", "South") for q in SECTOR_NAMES]


def run_jobs(cli, out, scripts):
    """Run the scripts side by side, one solidcraft-cli each. Returns the
    exit codes and merges the result files into globe.result.json."""
    procs = []
    for spath in scripts:
        stem = spath.stem
        log = open(out / f"{stem}.log", "w")
        procs.append((stem, time.time(), log, subprocess.Popen(
            cli + ["run", str(spath), "--save", str(out / f"{stem}.sc"),
                   "--json-out", str(out / f"{stem}.result.json")],
            stdout=log, stderr=subprocess.STDOUT)))
    codes = []
    for stem, t0, log, proc in procs:
        codes.append(proc.wait())
        log.close()
        print("%s: %.0f s, exit %d" % (stem, time.time() - t0, codes[-1]),
              flush=True)
    bodies = []
    for spath in scripts:
        rpath = out / f"{spath.stem}.result.json"
        if rpath.exists():
            bodies += json.loads(rpath.read_text()).get("bodies", [])
    (out / "globe.result.json").write_text(json.dumps({"bodies": bodies},
                                                      indent=1))
    return codes


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out-dir", default=str(HERE / "out"))
    ap.add_argument("--no-numbers", action="store_true",
                    help="leave out the engraved hole numbers (much faster)")
    ap.add_argument("--test-piece", action="store_true",
                    help="only a short stretch of the seam, to test the "
                         "fit of LEDs, magnets, dowels and lip")
    ap.add_argument("--jobs", type=int, default=1,
                    help="run this many solidcraft-cli processes side by "
                         "side, each making some of the parts")
    ap.add_argument("--script-only", action="store_true",
                    help="write the command script, do not run it")
    args = ap.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    jobs = 1 if args.test_piece else max(1, min(args.jobs, 2 * SECTORS))
    if jobs == 1:
        groups = [None]
        stems = ["test" if args.test_piece else "globe"]
    else:
        names = part_names()
        groups = [names[j::jobs] for j in range(jobs)]
        stems = [f"globe-{j + 1}" for j in range(jobs)]
    scripts = []
    for group, stem in zip(groups, stems):
        script, parts = build_script(numbers=not args.no_numbers,
                                     export_dir=out.resolve(),
                                     test_piece=args.test_piece, only=group,
                                     log=print if not scripts else
                                     (lambda *a: None))
        spath = out / f"{stem}.json"
        spath.write_text(json.dumps(script))
        print("script: %s (%d commands: %s)"
              % (spath, len(script["commands"]), ", ".join(parts)))
        scripts.append(spath)
    if args.script_only:
        return
    cli = find_cli()
    t0 = time.time()
    if jobs == 1:
        stem = stems[0]
        code = subprocess.run(cli + [
            "run", str(scripts[0]), "--save", str(out / f"{stem}.sc"),
            "--json-out", str(out / f"{stem}.result.json")]).returncode
    else:
        code = max(run_jobs(cli, out, scripts))
    print("build took %.0f s, exit %d" % (time.time() - t0, code))
    sys.exit(code)


if __name__ == "__main__":
    main()
