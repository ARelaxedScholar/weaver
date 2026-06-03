#!/usr/bin/env python3
"""Generate a sample pin composite using mock data — no engine or Pinterest needed."""

import sys
sys.path.insert(0, ".")

from PIL import Image, ImageDraw, ImageFont
from pathlib import Path


# ── Inline constants (mirrors composer.py without pydantic dependency) ──
CANVAS_W = 1200
CANVAS_H = 1800
SOURCE_RATIO = 0.65
MATCH_RATIO = 0.35
SOURCE_H = int(CANVAS_H * SOURCE_RATIO)
MATCH_H = int(CANVAS_H * MATCH_RATIO)
NUM_MATCHES = 3
GRID_PAD = 16
GUTTER = 10
CARD_W = (CANVAS_W - 2 * GRID_PAD - GUTTER * (NUM_MATCHES - 1)) // NUM_MATCHES
CARD_TOP_OFFSET = 10
LOGO_WIDTH = 140
LOGO_MARGIN = 40
FONT_SIZE_MATCH_NAME = 26
FONT_SIZE_MATCH_PRICE = 22
FONT_SIZE_CTA = 34
CTA_TEXT = "Get the dupes \u2794  "
CTA_BUTTON_PAD = (40, 14)
CTA_Y_FRAC = 0.82

BRAND_WHITE = (255, 255, 255)
ACCENT = (200, 200, 200)


def _resolve_font(bold: bool = True):
    import subprocess
    name = "DejaVu Sans Bold" if bold else "DejaVu Sans"
    try:
        result = subprocess.run(
            ["fc-match", "--format=%{file}", name],
            capture_output=True, text=True, timeout=5,
        )
        path = result.stdout.strip()
        if path and Path(path).exists():
            return str(Path(path))
    except Exception:
        pass
    for candidate in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    ]:
        if Path(candidate).exists():
            return candidate
    return None


def _fit_to_canvas(img: Image.Image, tw: int, th: int) -> Image.Image:
    sw, sh = img.size
    scale = max(tw / sw, th / sh)
    nw, nh = int(sw * scale), int(sh * scale)
    r = img.resize((nw, nh), Image.LANCZOS)
    return r.crop(((nw - tw) // 2, (nh - th) // 2, (nw + tw) // 2, (nh + th) // 2)).convert("RGBA")


def _draw_vertical_gradient(img: Image.Image, start, end):
    w, h = img.size
    for y in range(h):
        t = y / max(h - 1, 1)
        color = tuple(int(s + (e - s) * t) for s, e in zip(start, end))
        for x in range(w):
            img.putpixel((x, y), color)


def _make_placeholder(w: int, h: int, color: tuple, label: str) -> Image.Image:
    img = Image.new("RGB", (w, h), color)
    draw = ImageDraw.Draw(img)
    try:
        fp = _resolve_font()
        font = ImageFont.truetype(fp, 60) if fp else ImageFont.load_default()
    except (OSError, IOError):
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), label, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((w - tw) // 2, (h - th) // 2), label, fill=(255, 255, 255), font=font)
    return img


def main():
    # ── Load logo ──────────────────────────────────────────────
    logo = None
    for name in ("assets/logo.png", "assets/logo.svg"):
        p = Path(name)
        if p.exists():
            try:
                logo = Image.open(p).convert("RGBA")
                print(f"Logo loaded from {name}")
                break
            except Exception:
                continue
    if logo is None:
        print("Logo not found — compositing without it")

    # ── Mock source image ──────────────────────────────────────
    source = _make_placeholder(1200, 1800, (120, 40, 60), "RUNWAY LOOK")
    draw = ImageDraw.Draw(source)
    draw.ellipse([(500, 100), (700, 400)], fill=(200, 160, 140))
    draw.rectangle([(550, 400), (650, 1000)], fill=(80, 30, 50))

    # ── Mock matches ───────────────────────────────────────────
    matches = [
        {"name": "Tailored Blazer", "brand": "ZARA", "price_current": "89.90", "currency": "\u20ac", "score": 0.92},
        {"name": "Wide-Leg Trousers", "brand": "H&M", "price_current": "39.99", "currency": "$", "score": 0.87},
        {"name": "Leather Loafers", "brand": "MASSIMO DUTTI", "price_current": "129.00", "currency": "$", "score": 0.81},
    ]

    # ── Build canvas ───────────────────────────────────────────
    canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 255))

    # Source (top 65%)
    src_layer = _fit_to_canvas(source, CANVAS_W, SOURCE_H)
    canvas.paste(src_layer, (0, 0))

    # Match grid (bottom 35%)
    match_layer = Image.new("RGBA", (CANVAS_W, MATCH_H), (20, 20, 20, 255))
    md = ImageDraw.Draw(match_layer)

    fp = _resolve_font()
    try:
        font_name = ImageFont.truetype(fp, FONT_SIZE_MATCH_NAME) if fp else ImageFont.load_default()
        font_price = ImageFont.truetype(fp, FONT_SIZE_MATCH_PRICE) if fp else ImageFont.load_default()
    except (OSError, IOError):
        font_name = font_price = ImageFont.load_default()

    match_colors = [(180, 60, 60), (50, 80, 140), (40, 40, 40)]
    match_labels = ["Tailored\nBlazer", "Wide-Leg\nTrousers", "Leather\nLoafers"]

    for i in range(NUM_MATCHES):
        col = i % NUM_MATCHES
        x = GRID_PAD + col * (CARD_W + GUTTER)
        y = CARD_TOP_OFFSET

        # Card background
        md.rounded_rectangle([(x, y), (x + CARD_W, y + 620)], radius=8, fill=(30, 30, 30, 230))

        # Thumbnail
        thumb = _make_placeholder(CARD_W - 8, CARD_W - 8, match_colors[i], match_labels[i])
        thumb_rgba = thumb.convert("RGBA")
        match_layer.paste(thumb_rgba, (x + 4, y + 4), thumb_rgba)

        # Name
        name = (matches[i].get("name") or "Fashion Find")[:40]
        md.text((x + 6, y + CARD_W + 6), name, fill=BRAND_WHITE, font=font_name)

        # Brand
        brand = (matches[i].get("brand") or "").upper()
        if brand:
            md.text((x + 6, y + CARD_W + 42), brand, fill=ACCENT, font=font_price)

        # Price (right-aligned)
        price_str = f"{matches[i].get('currency', '')} {matches[i].get('price_current', '')}".strip()
        if price_str:
            _, _, pw, _ = md.textbbox((0, 0), price_str, font=font_price)
            md.text((x + CARD_W - 6 - pw, y + CARD_W + 42), price_str, fill=BRAND_WHITE, font=font_price)

    canvas.paste(match_layer, (0, SOURCE_H))

    # ── Overlay ────────────────────────────────────────────────
    overlay = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))

    # Gradient over match strip
    grad = Image.new("RGBA", (CANVAS_W, MATCH_H + 40))
    _draw_vertical_gradient(grad, (0, 0, 0, 0), (0, 0, 0, 230))
    overlay.paste(grad, (0, SOURCE_H - 40), grad)

    od = ImageDraw.Draw(overlay)

    # Logo
    if logo:
        lw = LOGO_WIDTH
        lh = int(logo.height * (lw / logo.width))
        logo_resized = logo.resize((lw, lh), Image.LANCZOS)
        overlay.paste(logo_resized, (LOGO_MARGIN, LOGO_MARGIN), logo_resized)

    # CTA button
    try:
        font_cta = ImageFont.truetype(fp, FONT_SIZE_CTA) if fp else ImageFont.load_default()
    except (OSError, IOError):
        font_cta = ImageFont.load_default()

    cta_bbox = od.textbbox((0, 0), CTA_TEXT, font=font_cta)
    cta_w = cta_bbox[2] - cta_bbox[0]
    cta_h = cta_bbox[3] - cta_bbox[1]
    bpx, bpy = CTA_BUTTON_PAD
    btn_x = (CANVAS_W - cta_w - bpx * 2) // 2
    btn_y = SOURCE_H + int(MATCH_H * CTA_Y_FRAC)
    od.rounded_rectangle(
        [(btn_x, btn_y), (btn_x + cta_w + bpx * 2, btn_y + cta_h + bpy)],
        radius=10, fill=None, outline=BRAND_WHITE, width=3,
    )
    od.text((btn_x + bpx, btn_y + (cta_h + bpy - cta_h) // 2), CTA_TEXT, fill=BRAND_WHITE, font=font_cta)

    canvas = Image.alpha_composite(canvas, overlay)

    # ── Save ───────────────────────────────────────────────────
    output = "sample_pin.png"
    canvas.convert("RGB").save(output, quality=95)
    print(f"Saved \u2192 {output}  ({CANVAS_W}\u00d7{CANVAS_H})")


if __name__ == "__main__":
    main()
