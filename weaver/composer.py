"""Image compositing — hybrid split-screen layout for Pinterest pins.

Layout (1200×1800):
┌──────────────────────────┐
│                          │  ─┐
│    Source Pinterest      │   │ 65%
│    Image (centre-crop)   │   │ = 1170px
│                          │  ─┘
├──────────────────────────┤
│ ┌──────┐┌──────┐┌──────┐ │
│ │Match1││Match2││Match3│ │  ─┐
│ │ img  ││ img  ││ img  │ │   │ 35%
│ │ name ││ name ││ name │ │   │ = 630px
│ │price ││price ││price │ │  ─┘
│ │  Get the dupes →       │
└──────────────────────────┘

The bottom strip uses a transparent gradient overlay (template approach):
- Logo sits top-left of the full canvas
- Product match thumbnails fill the bottom section
- Gradient overlay + CTA covers the bottom strip
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from weaver.config import ASSETS_DIR

logger = logging.getLogger(__name__)

# ── Canvas ──────────────────────────────────────────────────
CANVAS_W = 1200
CANVAS_H = 1800
SOURCE_RATIO = 0.65  # top 65% = source image
MATCH_RATIO = 0.35   # bottom 35% = match grid
SOURCE_H = int(CANVAS_H * SOURCE_RATIO)  # 1170
MATCH_H = int(CANVAS_H * MATCH_RATIO)    # 630
NUM_MATCHES = 3

# ── Brand colours ───────────────────────────────────────────
BRAND_WHITE = (255, 255, 255)
ACCENT = (200, 200, 200)
OVERLAY_GRADIENT_START = (0, 0, 0, 0)
OVERLAY_GRADIENT_END = (0, 0, 0, 230)

# ── Match grid layout (inside the bottom strip) ─────────────
GRID_PAD = 16           # outer padding for the grid
GUTTER = 10             # between match cards
CARD_W = (CANVAS_W - 2 * GRID_PAD - GUTTER * (NUM_MATCHES - 1)) // NUM_MATCHES  # ~386
CARD_TOP_OFFSET = 10    # cards start slightly inside the match strip

# ── Logo ────────────────────────────────────────────────────
LOGO_WIDTH = 140
LOGO_MARGIN = 40

# ── Font sizes ──────────────────────────────────────────────
FONT_SIZE_MATCH_NAME = 26
FONT_SIZE_MATCH_PRICE = 22
FONT_SIZE_CTA = 34

# ── CTA button ──────────────────────────────────────────────
CTA_TEXT = "Get the dupes →  "
CTA_BUTTON_PAD = (40, 14)
CTA_Y_FRAC = 0.82  # vertical position within match strip


def _resolve_font(bold: bool = True) -> Path | None:
    import subprocess
    name = "DejaVu Sans Bold" if bold else "DejaVu Sans"
    try:
        result = subprocess.run(
            ["fc-match", "--format=%{file}", name],
            capture_output=True, text=True, timeout=5,
        )
        path = result.stdout.strip()
        if path and Path(path).exists():
            return Path(path)
    except Exception:
        pass
    # manual fallback
    for candidate in [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "/nix/store/*/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]:
        expanded = Path(candidate).expanduser()
        if expanded.exists():
            return expanded
    logger.warning("No bold font found; falling back to default")
    return None


def _load_logo() -> Image.Image | None:
    # Prefer pre-rendered PNG, then SVG, then give up
    for name in ("logo.png", "logo.svg"):
        path = ASSETS_DIR / name
        if path.exists():
            try:
                logo = Image.open(path).convert("RGBA")
                return logo
            except Exception:
                logger.warning("Failed to load %s", path)
                continue
    logger.warning("No logo found in %s", ASSETS_DIR)
    return None


# ── Public API ──────────────────────────────────────────────


def compose_pin_image(
    source_image: Image.Image,
    matches: list[dict[str, Any]],
) -> Image.Image:
    """Create a Pinterest-optimised split-screen composite.

    Parameters
    ----------
    source_image:
        The original trending Pinterest image.
    matches:
        Up to 3 product match dicts from the engine visual search.
        Each should have ``image_url``, ``name``, ``brand``,
        ``price_current``, ``currency``.

    Returns
    -------
    RGBA Image (1200×1800).
    """
    canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 255))

    # ── 1. Source image (top 65%) ──────────────────────────
    src_layer = _fit_to_canvas(source_image, CANVAS_W, SOURCE_H)
    canvas.paste(src_layer, (0, 0))

    # ── 2. Match images (bottom 35%) ──────────────────────
    match_layer = Image.new("RGBA", (CANVAS_W, MATCH_H), (20, 20, 20, 255))
    _draw_match_grid(match_layer, matches)

    # Stitch: paste match grid below source
    canvas.paste(match_layer, (0, SOURCE_H))

    # ── 3. Overlay elements (gradient + logo + CTA) ───────
    overlay = _build_overlay(matches)
    canvas = Image.alpha_composite(canvas, overlay)

    return canvas


# ── Match grid ──────────────────────────────────────────────


def _draw_match_grid(grid_canvas: Image.Image, matches: list[dict[str, Any]]) -> None:
    """Draw product match thumbnails + labels onto the grid layer."""
    draw = ImageDraw.Draw(grid_canvas)

    # Font setup for match labels
    font_path = _resolve_font()
    try:
        font_name = ImageFont.truetype(str(font_path), FONT_SIZE_MATCH_NAME) if font_path else ImageFont.load_default()
        font_price = ImageFont.truetype(str(font_path), FONT_SIZE_MATCH_PRICE) if font_path else ImageFont.load_default()
    except (OSError, IOError):
        font_name = ImageFont.load_default()
        font_price = font_name

    card_imgs: list[Image.Image | None] = []
    for prod in matches[:NUM_MATCHES]:
        img_url = prod.get("image_url")
        if img_url:
            try:
                import httpx
                resp = httpx.get(img_url, timeout=15.0, follow_redirects=True)
                resp.raise_for_status()
                img = Image.open(io_bytes(resp.content)).convert("RGB")
                card_imgs.append(img)
            except Exception as e:
                logger.debug("Failed to download match image %s: %s", img_url, e)
                card_imgs.append(None)
        else:
            card_imgs.append(None)

    for i in range(NUM_MATCHES):
        col = i % NUM_MATCHES
        x = GRID_PAD + col * (CARD_W + GUTTER)
        y = CARD_TOP_OFFSET
        _draw_single_card(grid_canvas, draw, card_imgs[i], matches[i] if i < len(matches) else None,
                         x, y, CARD_W, font_name, font_price)


def _draw_single_card(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    product_img: Image.Image | None,
    product: dict[str, Any] | None,
    x: int, y: int,
    card_w: int,
    font_name,
    font_price,
) -> None:
    """Draw one product match card: thumbnail + name/price below."""
    # Card background
    card_color = (30, 30, 30, 230)
    draw.rounded_rectangle([(x, y), (x + card_w, y + 620)], radius=8, fill=card_color)

    # Thumbnail area — square, fills top of card
    thumb_size = card_w - 8
    thumb_x = x + 4
    thumb_y = y + 4

    if product_img:
        thumb = _fit_to_canvas(product_img, thumb_size, thumb_size)
        canvas.paste(thumb, (thumb_x, thumb_y), thumb)
    else:
        # Placeholder
        draw.rectangle(
            [(thumb_x, thumb_y), (thumb_x + thumb_size, thumb_y + thumb_size)],
            fill=(60, 60, 60),
        )

    # Name + brand
    if product:
        name = (product.get("name", "Fashion Find") or "Fashion Find")[:40]
        brand = (product.get("brand", "") or "").upper()

        # Measure and wrap text
        y_text = thumb_y + thumb_size + 6
        draw.text((x + 6, y_text), name, fill=BRAND_WHITE, font=font_name)

        if brand:
            _, _, bw, bh = draw.textbbox((0, 0), brand, font=font_price)
            draw.text((x + 6, y_text + 32), brand, fill=ACCENT, font=font_price)

        # Price
        price = product.get("price_current", "")
        currency = product.get("currency", "")
        price_str = f"{currency} {price}".strip() if price else ""
        if price_str:
            _, _, pw, _ = draw.textbbox((0, 0), price_str, font=font_price)
            draw.text(
                (x + card_w - 6 - pw, y_text + 32),
                price_str,
                fill=BRAND_WHITE,
                font=font_price,
            )


# ── Overlay (gradient + logo + CTA) ─────────────────────────


def _build_overlay(matches: list[dict[str, Any]]) -> Image.Image:
    """Build the transparent overlay with gradient, logo, and CTA."""
    overlay = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))

    # ── Gradient covering the match strip ──────────────────
    grad = Image.new("RGBA", (CANVAS_W, MATCH_H))
    _draw_vertical_gradient(grad, OVERLAY_GRADIENT_START, OVERLAY_GRADIENT_END)
    overlay.paste(grad, (0, SOURCE_H), grad)

    # ── Also a thin gradient blend line at the seam ────────
    blend = Image.new("RGBA", (CANVAS_W, 40))
    _draw_vertical_gradient(blend, (0, 0, 0, 0), (0, 0, 0, 180))
    overlay.paste(blend, (0, SOURCE_H - 40), blend)

    draw = ImageDraw.Draw(overlay)

    # ── Logo (top-left) ────────────────────────────────────
    logo = _load_logo()
    if logo:
        logo_resized = logo.resize(
            (LOGO_WIDTH, int(logo.height * (LOGO_WIDTH / logo.width))),
            Image.LANCZOS,
        )
        overlay.paste(logo_resized, (LOGO_MARGIN, LOGO_MARGIN), logo_resized)

    # ── CTA button ─────────────────────────────────────────
    font_path = _resolve_font()
    try:
        font_cta = ImageFont.truetype(str(font_path), FONT_SIZE_CTA) if font_path else ImageFont.load_default()
    except (OSError, IOError):
        font_cta = ImageFont.load_default()

    cta = CTA_TEXT
    cta_bbox = draw.textbbox((0, 0), cta, font=font_cta)
    cta_w = cta_bbox[2] - cta_bbox[0]
    cta_h = cta_bbox[3] - cta_bbox[1]

    btn_pad_x, btn_pad_y = CTA_BUTTON_PAD
    btn_x = (CANVAS_W - cta_w - btn_pad_x * 2) // 2  # centred
    btn_y = SOURCE_H + int(MATCH_H * CTA_Y_FRAC)
    btn_w = cta_w + btn_pad_x * 2
    btn_h = cta_h + btn_pad_y

    draw.rounded_rectangle(
        [(btn_x, btn_y), (btn_x + btn_w, btn_y + btn_h)],
        radius=10,
        fill=None,
        outline=BRAND_WHITE,
        width=3,
    )
    draw.text(
        (btn_x + btn_pad_x, btn_y + (btn_h - cta_h) // 2),
        cta,
        fill=BRAND_WHITE,
        font=font_cta,
    )

    return overlay


# ── Helpers ─────────────────────────────────────────────────


def _fit_to_canvas(img: Image.Image, target_w: int, target_h: int) -> Image.Image:
    """Resize and centre-crop *img* to exactly *target_w* × *target_h*."""
    src_w, src_h = img.size
    scale = max(target_w / src_w, target_h / src_h)
    new_w = int(src_w * scale)
    new_h = int(src_h * scale)
    resized = img.resize((new_w, new_h), Image.LANCZOS)
    left = (new_w - target_w) // 2
    top = (new_h - target_h) // 2
    return resized.crop((left, top, left + target_w, top + target_h)).convert("RGBA")


def _draw_vertical_gradient(
    img: Image.Image,
    start: tuple[int, int, int, int],
    end: tuple[int, int, int, int],
) -> None:
    """Draw a vertical linear gradient in-place."""
    w, h = img.size
    for y in range(h):
        t = y / max(h - 1, 1)
        r = int(start[0] + (end[0] - start[0]) * t)
        g = int(start[1] + (end[1] - start[1]) * t)
        b = int(start[2] + (end[2] - start[2]) * t)
        a = int(start[3] + (end[3] - start[3]) * t)
        color = (r, g, b, a)
        for x in range(w):
            img.putpixel((x, y), color)


# Lazy import helper
def io_bytes(data: bytes) -> Any:
    import io
    return io.BytesIO(data)
