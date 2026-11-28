import sys

import numpy as np
import matplotlib.pyplot as plt

from globe import fibonacci_points, north_indices, scad_params, south_indices

# Usage: python wiring.py [output.png]
# Without an argument the plot opens in a window.

# =====================================================
# Parameters
# =====================================================
params = scad_params()   # from BolDing.scad
hole_count = params["hole_count"]

wiring_mode = "fibonacci"   # "fibonacci" or "nearest"

# Which data chains to show:
#   "split": two chains, as with LED_PIN_SOUTH in src/main.cpp
#            north: LED 0 (north pole) .. n/2-1 (equator), GPIO 5
#            south: LED n/2 (equator) .. n-1 (south pole), GPIO 18
#   "all":   one chain through all LEDs, GPIO 5
#   "north", "south": one half of the split version
chains_mode = "split"

US_PER_LED = 30   # WS2812B: 24 bits at 800 kHz

# =====================================================
# Derived values
# =====================================================
r_inner = params["r_inner"]

# =====================================================
# Generate Fibonacci points
# =====================================================
points = fibonacci_points(hole_count, r_inner)

# =====================================================
# Select data chains: name -> (LED indices, data pin, colour map)
# =====================================================
north = ("north", north_indices(hole_count), "GPIO 5", plt.cm.Reds)
south = ("south", south_indices(hole_count), "GPIO 18", plt.cm.Blues)
single = ("all", list(range(hole_count)), "GPIO 5", plt.cm.Purples)

chains = {
    "split": [north, south],
    "all": [single],
    "north": [north],
    "south": [south],
}[chains_mode]

# =====================================================
# Distance helper
# =====================================================
def dist(p, q):
    return np.linalg.norm(p - q)

# =====================================================
# Build wiring path per chain
# =====================================================
def build_path(indices):
    if wiring_mode == "fibonacci":
        return list(indices)

    if wiring_mode == "nearest":
        unused = set(indices)
        path = [indices[0]]
        unused.remove(indices[0])
        while unused:
            last = path[-1]
            nxt = min(unused, key=lambda i: dist(points[last], points[i]))
            path.append(nxt)
            unused.remove(nxt)
        return path

    raise ValueError("Unknown wiring_mode")


paths = {name: build_path(idx) for name, idx, _, _ in chains}
segments = {
    name: np.array([dist(points[p[i]], points[p[i + 1]])
                    for i in range(len(p) - 1)])
    for name, p in paths.items()
}

# One length scale for all chains, so the colours compare
all_seg = np.concatenate(list(segments.values()))
seg_min, seg_max = all_seg.min(), all_seg.max()

# =====================================================
# Visualization: 3D overview + one flat view per chain
# =====================================================
def seg_color(cmap, length):
    # Light = short, dark = long. Start at 0.3 so short wires stay visible.
    return cmap(0.3 + 0.7 * (length - seg_min) / (seg_max - seg_min + 1e-9))


def draw_chain_3d(ax, name, idx, pin, cmap):
    path, seg = paths[name], segments[name]
    for i in range(len(path) - 1):
        p, q = points[path[i]], points[path[i + 1]]
        ax.plot([p[0], q[0]], [p[1], q[1]], [p[2], q[2]],
                color=seg_color(cmap, seg[i]), linewidth=0.5, alpha=0.5)
    cp = points[idx]
    ax.scatter(cp[:, 0], cp[:, 1], cp[:, 2], color="black", s=3, alpha=0.4)
    start = points[path[0]]
    ax.scatter(*start, color=cmap(0.9), s=120, edgecolors="black",
               depthshade=False, zorder=10)


def draw_chain_flat(ax, name, idx, pin, cmap):
    """Chain seen along the z axis: north from above, south from below."""
    path, seg = paths[name], segments[name]
    flip = -1 if np.mean(points[idx][:, 2]) < 0 else 1
    xy = points[:, :2] * np.array([flip, 1])   # mirror x when seen from below
    for i in range(len(path) - 1):
        a, b = xy[path[i]], xy[path[i + 1]]
        ax.plot([a[0], b[0]], [a[1], b[1]],
                color=seg_color(cmap, seg[i]), linewidth=0.4, alpha=0.6)
    cp = xy[idx]
    ax.scatter(cp[:, 0], cp[:, 1], color="black", s=2, alpha=0.5)

    start, end = xy[path[0]], xy[path[-1]]
    ax.scatter(*start, color=cmap(0.9), s=120, edgecolors="black", zorder=10)
    ax.scatter(*end, color="white", s=60, edgecolors="black", zorder=10)
    ax.annotate(f"DIN: LED {path[0]} ({pin})", start, xytext=(8, 8),
                textcoords="offset points", weight="bold", color=cmap(0.9),
                bbox=dict(facecolor="white", alpha=0.8, edgecolor="none"))
    ax.annotate(f"end: LED {path[-1]}", end, xytext=(8, -14),
                textcoords="offset points",
                bbox=dict(facecolor="white", alpha=0.8, edgecolor="none"))

    ax.add_patch(plt.Circle((0, 0), r_inner, fill=False, linestyle="--",
                            color="black", alpha=0.6))
    lim = r_inner * 1.1
    ax.set_xlim(-lim, lim)
    ax.set_ylim(-lim, lim)
    ax.set_aspect("equal")
    view = "from below" if flip < 0 else "from above"
    ax.set_title(f"{name} chain, {len(path)} LEDs, seen {view}\n"
                 f"dashed = equator")
    ax.set_xlabel("X (mm)" + (", mirrored" if flip < 0 else ""))
    ax.set_ylabel("Y (mm)")


fig = plt.figure(figsize=(6 + 6 * len(chains), 7))
ax3d = fig.add_subplot(1, 1 + len(chains), 1, projection="3d")

used = set()
for chain in chains:
    used.update(chain[1])
    draw_chain_3d(ax3d, *chain)

# LEDs not on a shown chain (context only)
other = np.array([p for i, p in enumerate(points) if i not in used])
if len(other):
    ax3d.scatter(other[:, 0], other[:, 1], other[:, 2],
                 color="gray", s=4, alpha=0.05)

u = np.linspace(0, 2 * np.pi, 80)
ax3d.plot(r_inner * np.cos(u), r_inner * np.sin(u), np.zeros_like(u),
          color="black", linewidth=1, linestyle="--", alpha=0.6)

lim = r_inner * 1.1
ax3d.set_xlim(-lim, lim)
ax3d.set_ylim(-lim, lim)
ax3d.set_zlim(-lim, lim)
ax3d.set_box_aspect([1, 1, 1])
ax3d.view_init(elev=15, azim=35)
ax3d.set_title(
    f"{hole_count} LEDs – {wiring_mode} data wiring ({chains_mode})\n"
    f"big dot = data in, dashed = equator (shell split)"
)
ax3d.set_xlabel("X (mm)")
ax3d.set_ylabel("Y (mm)")
ax3d.set_zlabel("Z (mm)")

for k, chain in enumerate(chains):
    ax = fig.add_subplot(1, 1 + len(chains), 2 + k)
    draw_chain_flat(ax, *chain)
    sm = plt.cm.ScalarMappable(
        cmap=chain[3], norm=plt.Normalize(seg_min, seg_max))
    fig.colorbar(sm, ax=ax, shrink=0.7, pad=0.02,
                 label="segment length (mm), light = short")

plt.tight_layout()
if len(sys.argv) > 1:
    plt.savefig(sys.argv[1], dpi=100)
else:
    plt.show()

# =====================================================
# Stats
# =====================================================
print("=== Wiring statistics ===")
print("Mode:", wiring_mode)
print("Chains:", chains_mode)
frame_ms = 0.0
for name, idx, pin, _ in chains:
    path, seg = paths[name], segments[name]
    ms = len(path) * US_PER_LED / 1000
    frame_ms = max(frame_ms, ms)
    print(f"\n[{name}] data in at LED {path[0]} ({pin})")
    print(f"  LED count:         {len(path)}")
    print(f"  Min segment:       {seg.min():.1f} mm")
    print(f"  Max segment:       {seg.max():.1f} mm")
    print(f"  Avg segment:       {seg.mean():.1f} mm")
    print(f"  Total wire length: {seg.sum() / 1000:.2f} m")
    print(f"  Send time:         {ms:.1f} ms")

print(f"\nFrame time (chains in parallel): {frame_ms:.1f} ms "
      f"(max {1000 / frame_ms:.0f} fps)")
