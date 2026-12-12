"""Plan the equator seam of the globe so it weaves between the LED holes.

The seam is a closed curve near the equator, given as a latitude per
longitude sample. Below the seam the north half has a lip and the south half
a groove, so the band from the seam down to the bottom of the groove must stay
clear of the holes as well.

Distances are measured on the sphere through the middle of the wall, with
the equator unrolled flat: s along the equator, z up. Near the equator that
is accurate to well under 0.1 mm.
"""
import math

import numpy as np


def angdiff(a, b):
    """Signed difference a - b of two angles, in (-pi, pi]."""
    return (a - b + np.pi) % (2 * np.pi) - np.pi


def plan_seam(dirs, r_mid, clearance, band_below, side=None, samples=720,
              z_max=24.0, z_step=0.25, max_slope=1.0, w_slope=4.0):
    """Find the seam height z (mm, on the mid-wall sphere) per longitude.

    dirs:       (n, 3) unit vectors of the hole axes
    r_mid:      radius the seam is measured on (middle of the wall)
    clearance:  minimum distance from a hole centre to the seam band, mm
    band_below: height of the band below the seam that must stay clear
                (lip height + groove gap), mm
    side:       optional (n,) array: +1 for a hole that must end up above
                the seam (north half), -1 below, 0 either way
    Returns (phi, z): sample longitudes and seam heights, closed (z[0] is
    the height at phi[0], and the curve returns to it after phi[-1]).
    """
    lat = np.arcsin(np.clip(dirs[:, 2], -1, 1))
    lon = np.arctan2(dirs[:, 1], dirs[:, 0])
    zh = r_mid * lat
    near = np.abs(zh) < z_max + band_below + clearance + 1
    lon, zh = lon[near], zh[near]
    side = np.zeros(len(near)) if side is None else np.asarray(side)
    side = side[near]

    phi = np.linspace(-np.pi, np.pi, samples, endpoint=False)
    ds = r_mid * 2 * np.pi / samples
    levels = np.arange(-z_max, z_max + z_step / 2, z_step)
    nz = len(levels)

    # allowed[m, k]: seam at levels[k] in column m keeps every hole clear.
    # A hole at (s, zh) must lie at least `clearance` from the vertical
    # segment [z - band_below, z] that the band covers in this column.
    # Columns are ds apart, so also cover half a column either side.
    allowed = np.ones((samples, nz), bool)
    for m in range(samples):
        dsx = np.abs(r_mid * angdiff(lon, phi[m]))
        dsx = np.maximum(dsx - ds / 2, 0)
        hit = dsx < clearance
        for s_off, z_h, sd in zip(dsx[hit], zh[hit], side[hit]):
            c = math.sqrt(clearance ** 2 - s_off ** 2)
            if sd > 0:      # hole must stay above the seam
                bad = levels > z_h - c
            elif sd < 0:    # hole must stay below the band
                bad = levels < z_h + band_below + c
            else:
                bad = (levels > z_h - c) & (levels < z_h + band_below + c)
            allowed[m, bad] = False

    # Dynamic programming over columns: cost = |z| + w_slope * slope^2.
    # Steps between columns are limited to max_slope.
    max_step = int(math.floor(max_slope * ds / z_step))
    best = None
    start_cols = np.flatnonzero(allowed[0])
    # Try start heights near zero first; the loop must close on itself.
    start_cols = start_cols[np.argsort(np.abs(levels[start_cols]))][:12]
    for k0 in start_cols:
        inf = np.inf
        cost = np.full(nz, inf)
        cost[k0] = 0.0
        back = np.zeros((samples, nz), np.int32)
        for m in range(1, samples + 1):
            col = allowed[m % samples]
            new = np.full(nz, inf)
            arg = np.zeros(nz, np.int32)
            for d in range(-max_step, max_step + 1):
                shifted = np.full(nz, inf)
                if d >= 0:
                    shifted[d:] = cost[:nz - d] if d else cost
                else:
                    shifted[:d] = cost[-d:]
                step_cost = w_slope * (d * z_step / ds) ** 2
                cand = shifted + step_cost
                better = cand < new
                new[better] = cand[better]
                arg[better] = (np.arange(nz) - d)[better]
            new[~col] = inf
            new += np.abs(levels)
            cost = new
            back[m % samples] = arg
        if not np.isfinite(cost[k0]):
            continue
        # Trace back from the closing column to column 0.
        ks = np.zeros(samples, np.int32)
        k = k0
        for m in range(samples, 0, -1):
            k = back[m % samples][k]
            ks[m - 1] = k
        total = cost[k0]
        if best is None or total < best[0]:
            best = (total, ks.copy())
    if best is None:
        raise RuntimeError("no seam fits between the holes; lower clearance")
    return phi, levels[best[1]]


def seam_clearance(dirs, r_mid, phi, z, band_below, fine=20):
    """Smallest distance from any hole to the seam band, checked on the
    straight segments between samples (as the model builds them)."""
    lat = np.arcsin(np.clip(dirs[:, 2], -1, 1))
    lon = np.arctan2(dirs[:, 1], dirs[:, 0])
    zh = r_mid * lat
    n = len(phi)
    worst = np.inf
    for m in range(n):
        p0, p1 = phi[m], phi[m] + 2 * np.pi / n
        for t in np.linspace(0, 1, fine, endpoint=False):
            p = p0 + t * (p1 - p0)
            zz = z[m] + t * (z[(m + 1) % n] - z[m])
            ds = np.abs(r_mid * angdiff(lon, p))
            dz = np.where(zh > zz, zh - zz,
                          np.where(zh < zz - band_below,
                                   zz - band_below - zh, 0.0))
            worst = min(worst, float(np.min(np.hypot(ds, dz))))
    return worst
