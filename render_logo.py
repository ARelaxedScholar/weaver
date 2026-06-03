#!/usr/bin/env python3
"""Render the SwagWatch logo SVG to PNG using Pillow drawing primitives."""

import sys
sys.path.insert(0, ".")

from PIL import Image, ImageDraw
import math

SIZE = 512

def render_logo_png(output_path: str) -> None:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Black rounded-rectangle background (rx=128)
    draw.rounded_rectangle([(0, 0), (SIZE, SIZE)], radius=128, fill=(0, 0, 0, 255))

    # Outer circle at center
    cx = cy = SIZE // 2
    r = 160
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 255, 255, 230), width=24)

    # Three shutter blades (tomoe motif) rotated 0, 120, 240 degrees
    # Each is a curved wedge: arc from 0° to 120° on a circle, then cut back
    blade_r = 100
    for rotation in [0, 120, 240]:
        rad = math.radians(rotation)
        # The blade is roughly an arc segment, approximated as a pie wedge
        # Start at angle 0-60 relative to rotation, curve outward
        start_angle = -60 + rotation
        end_angle = 60 + rotation
        # Draw filled arc wedge
        draw.pieslice(
            [cx - blade_r, cy - blade_r, cx + blade_r, cy + blade_r],
            start=start_angle, end=end_angle,
            fill=(240, 240, 240, 255),
            outline=None,
        )

    # Center circle (pupil)
    pr = 24
    draw.ellipse([cx - pr, cy - pr, cx + pr, cy + pr], fill=(240, 240, 240, 255))

    # Over-draw with a slightly smaller circle in the center for the "lens" look
    pr2 = 12
    draw.ellipse([cx - pr2, cy - pr2, cx + pr2, cy + pr2], fill=(255, 255, 255, 255))

    img.save(output_path)
    print(f"Rendered logo → {output_path} ({img.size[0]}×{img.size[1]})")


if __name__ == "__main__":
    render_logo_png("assets/logo.png")
