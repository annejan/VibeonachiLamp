"""Shared geometry for the design scripts and simulators.

The shell parameters come from BolDing.scad, so every script works on the
same globe as the shell you print. The hole positions are generated exactly
as holes_fibonacci() in BolDing.scad generates them.

Coordinates are SCAD coordinates (z up, mm) unless stated otherwise.
"""
import math
import re
from pathlib import Path

import numpy as np

SCAD_FILE = Path(__file__).with_name("BolDing.scad")
GOLDEN = (1 + math.sqrt(5)) / 2


def scad_params(path=SCAD_FILE):
    """Read diameter, wall thickness and hole count from BolDing.scad."""
    text = Path(path).read_text()

    def value(name):
        m = re.search(rf"^\s*{name}\s*=\s*([-0-9.]+)\s*;", text, re.M)
        if not m:
            raise ValueError(f"{name} not found in {path}")
        return float(m.group(1))

    diameter = value("diameter")
    thickness = value("thickness_x10") / 10
    return {
        "diameter": diameter,
        "thickness": thickness,
        "hole_count": int(value("hole_count")),
        "R": diameter / 2,
        "r_inner": diameter / 2 - thickness,
    }


def fibonacci_points(n, r=1.0):
    """Hole i of BolDing.scad as an (n, 3) array on a sphere of radius r."""
    i = np.arange(n)
    z = 1 - 2 * (i + 0.5) / n
    rho = np.sqrt(1 - z * z)
    phi = 2 * np.pi * i / GOLDEN
    return r * np.column_stack([rho * np.cos(phi), rho * np.sin(phi), z])


def to_engine_frame(p):
    """SCAD (x, y, z) to the y-up frame of src/led_engine.c: (x, z, -y)."""
    p = np.asarray(p)
    return np.column_stack([p[:, 0], p[:, 2], -p[:, 1]])


def north_indices(n):
    """LEDs on the northern data chain: 0 .. n//2 - 1.

    Same split as LED_PIN_SOUTH in src/main.cpp. With an odd count the
    middle LED lies exactly on the equator and belongs to the south chain.
    """
    return list(range(n // 2))


def south_indices(n):
    """LEDs on the southern data chain: n//2 .. n-1."""
    return list(range(n // 2, n))
