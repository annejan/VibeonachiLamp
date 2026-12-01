from PIL import Image, ImageFilter
import numpy as np
import os

# ========== CONFIG ==========
INPUT_DAY   = "world_day.png"
INPUT_NIGHT = "world_night.png"

DAY_SIZE   = (128, 64)
NIGHT_SIZE = (64, 32)

OUT_DIR = "generated"
# ============================

os.makedirs(OUT_DIR, exist_ok=True)

def prepare(name, path, size):
    img = Image.open(path).convert("RGB")

    # high quality downscale
    img = img.resize(size, Image.LANCZOS)

    # optional: very light blur to kill sparkle
    # Only apply if the image is large enough to benefit from it
    if size[0] > 32 or size[1] > 32:
        # Apply conditional blur based on image characteristics
        # For larger images, apply a small amount of blur
        img = img.filter(ImageFilter.GaussianBlur(radius=0.3))

    arr = np.array(img, dtype=np.uint8)

    print(
        f"{name}: {size[0]}×{size[1]} "
        f"({arr.size/1024:.1f} KB)"
    )

    return arr

day   = prepare("DAY",   INPUT_DAY,   DAY_SIZE)
night = prepare("NIGHT", INPUT_NIGHT, NIGHT_SIZE)

# ---------- write C headers ----------
def write_header(name, arr):
    h, w, _ = arr.shape
    fname = f"{OUT_DIR}/{name.lower()}_tex.h"

    # Use a more efficient approach for writing the header file
    lines = []
    lines.append("#pragma once")
    lines.append(f"#define {name}_W {w}")
    lines.append(f"#define {name}_H {h}")
    lines.append(f"static const uint8_t {name.lower()}_tex[] = {{")
    
    # Process data in chunks for better performance
    flat = arr.flatten()
    for i, v in enumerate(flat):
        lines.append(f"{v},")
        if i % 24 == 23:  # Add newline every 24 elements
            lines.append("")
    
    lines.append("};\n")
    
    with open(fname, "w") as f:
        f.write("\n".join(lines))

    print(f"→ wrote {fname}")

write_header("DAY", day)
write_header("NIGHT", night)

