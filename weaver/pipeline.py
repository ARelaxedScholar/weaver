"""Orchestration pipeline: Pinterest image → engine discovery → visual search → compose → pin.

Each pipeline run:
1. Fetches trending pins from Pinterest (skipping already-seen pin IDs).
2. For each new pin, downloads the image, runs engine discovery.
3. For each detected garment segment, runs visual search per region.
4. Picks the best-matching product per region.
5. Composites a branded image.
6. Uploads the composite to an image host and pins it to the region's board.

The bot posts *one* image per cycle — the best trending pin with the
strongest product match — and pins it to each configured region board.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
import io
from typing import Any

import httpx
from PIL import Image

from weaver.composer import compose_pin_image
from weaver.config import STATE_FILE, load as load_config
from weaver.engine_client import EngineClient
from weaver.pinterest_client import PinterestClient

logger = logging.getLogger(__name__)

# ── State persistence ───────────────────────────────────────

State = dict[str, Any]  # {"processed_pins": [...], "last_run": "..."}


def _load_state() -> State:
    if STATE_FILE.exists():
        try:
            with open(STATE_FILE) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            logger.warning("Corrupt state file; starting fresh")
    return {"processed_pins": [], "last_run": None}


def _save_state(state: State) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


# ── Image upload (placeholder) ─────────────────────────────

# For MVP we need a publicly accessible image URL for the pin.
# Options: (a) self-host, (b) free image host API, (c) Pinterest
# native upload via multi-part form.
#
# Pinterest API v5 supports creating pins with a direct image_url
# or by uploading bytes directly via a media upload endpoint.
# We use the media upload path so we don't need an external image host.

_PIN_MEDIA_UPLOAD = "https://api.pinterest.com/v5/media"


async def _upload_image(
    pinterest: PinterestClient,
    image_bytes: bytes,
) -> str | None:
    """Upload image bytes to Pinterest and return the media URL.

    Uses the Pinterest v5 media upload flow:
    1. POST /media → get upload_url + media_id
    2. PUT upload_url with image bytes
    3. GET /media/{media_id} → poll until ready, get image_url
    """
    headers = {
        "Authorization": f"Bearer {pinterest._headers['Authorization'].split()[-1]}",
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        # Register upload
        resp = await client.post(
            _PIN_MEDIA_UPLOAD,
            headers=headers,
            json={"media_type": "image"},
        )
        resp.raise_for_status()
        reg = resp.json()
        upload_url = reg.get("upload_url")
        media_id = reg.get("media_id")
        if not upload_url or not media_id:
            logger.error("Media registration failed: %s", reg)
            return None

        # Upload bytes
        upload_resp = await client.put(upload_url, content=image_bytes)
        upload_resp.raise_for_status()

        # Poll for completion (up to 30 seconds)
        import asyncio
        for _ in range(15):
            await asyncio.sleep(2)
            status_resp = await client.get(
                f"{_PIN_MEDIA_UPLOAD}/{media_id}",
                headers=headers,
            )
            status_resp.raise_for_status()
            status_data = status_resp.json()
            if status_data.get("status") == "succeeded":
                return status_data.get("media_url")
            logger.debug("Media upload status: %s", status_data.get("status"))

        logger.error("Media upload timed out for media_id=%s", media_id)
        return None


# ── Main pipeline ──────────────────────────────────────────


async def run_once(dry_run: bool = False) -> None:
    """Execute one pipeline cycle.

    Parameters
    ----------
    dry_run:
        If True, log what would happen but don't actually create pins.
    """
    cfg = load_config()
    state = _load_state()
    processed = set(state.get("processed_pins", []))

    # ── 1. Init clients ────────────────────────────────────
    engine = EngineClient(
        base_url=cfg.engine_url,
        api_key=cfg.engine_api_key,
    )

    if cfg.pinterest_access_token:
        pinterest = PinterestClient(access_token=cfg.pinterest_access_token)
    else:
        logger.warning("No Pinterest access token configured; operating in analysis-only mode")
        pinterest = None

    # ── 2. Fetch trending pins ─────────────────────────────
    try:
        trending = await pinterest.fetch_trending_pins(
            topic=cfg.pinterest_trending_topic,
            limit=15,
        ) if pinterest else []
    except Exception:
        logger.exception("Failed to fetch trending pins")
        trending = []

    logger.info("Fetched %d trending pins", len(trending))
    trending = [p for p in trending if p.get("id") not in processed]
    logger.info("%d new pins to process", len(trending))

    if not trending:
        logger.info("No new trending pins to process")
        state["last_run"] = datetime.now(timezone.utc).isoformat()
        _save_state(state)
        await engine.close()
        if pinterest:
            await pinterest.close()
        return

    # ── 3. Process each new pin ────────────────────────────
    for pin in trending:
        pin_id = pin["id"]
        logger.info("Processing pin %s: %s", pin_id, pin.get("title", "(no title)"))

        try:
            await _process_single_pin(
                engine=engine,
                pinterest=pinterest,
                pin=pin,
                cfg=cfg,
                dry_run=dry_run,
            )
            processed.add(pin_id)
        except Exception:
            logger.exception("Failed to process pin %s; skipping", pin_id)

    # ── 4. Save state ──────────────────────────────────────
    state["processed_pins"] = list(processed)
    state["last_run"] = datetime.now(timezone.utc).isoformat()
    _save_state(state)
    logger.info("Pipeline cycle complete (%d new pins processed)", len(processed))

    await engine.close()
    if pinterest:
        await pinterest.close()


# ── Single-pin processing ──────────────────────────────────


async def _process_single_pin(
    engine: EngineClient,
    pinterest: PinterestClient | None,
    pin: dict[str, Any],
    cfg,
    dry_run: bool,
) -> None:
    """Run the full pipeline for one trending pin."""
    # ── 3a. Download image ────────────────────────────────
    image_url = _pin_image_url(pin)
    if not image_url:
        logger.warning("Pin %s has no downloadable image; skipping", pin["id"])
        return

    async with httpx.AsyncClient(timeout=30.0) as client:
        img_resp = await client.get(image_url)
        img_resp.raise_for_status()
        image_bytes = img_resp.content

    # ── 3b. Engine discovery ──────────────────────────────
    discovery = await engine.discover(image_bytes)
    if not discovery:
        logger.info("Pin %s: no garment segments found", pin["id"])
        return

    segments = discovery.get("segments", [])
    if not segments:
        logger.info("Pin %s: no garment segments in discovery result", pin["id"])
        return

    logger.info("Pin %s: found %d garment segment(s)", pin["id"], len(segments))

    # ── 3c. Visual search per segment, per region ─────────
    regions = cfg.enabled_regions
    if not regions:
        logger.warning("No regions configured (PINTEREST_BOARDS); skipping pin")
        return

    # Collect up to 3 best matches per region (across all segments)
    matches_per_region: dict[str, list[dict[str, Any]]] = {}

    for segment in segments:
        embedding = segment.get("embedding", [])
        label = segment.get("label", "clothing")
        if not embedding:
            continue

        for region in regions:
            try:
                results = await engine.visual_search(embedding, region, limit=5)
            except Exception:
                logger.exception("Visual search failed for region %s (segment %s)", region, label)
                continue

            if not results:
                continue

            existing = matches_per_region.setdefault(region, [])
            existing.extend(results)

    # Deduplicate by product ID and keep top 3 by score
    for region in list(matches_per_region.keys()):
        seen: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for hit in sorted(matches_per_region[region], key=lambda p: p.get("score", 0), reverse=True):
            pid = hit.get("id", "")
            if pid and pid not in seen:
                seen.add(pid)
                deduped.append(hit)
                if len(deduped) >= 3:
                    break
        matches_per_region[region] = deduped

    if not matches_per_region:
        logger.info("Pin %s: no product matches for any region", pin["id"])
        return

    logger.info(
        "Pin %s: top matches per region — %s",
        pin["id"],
        {r: [p.get("name", "?") for p in ms] for r, ms in matches_per_region.items()},
    )

    # ── 3d. Compose + pin, one per region ─────────────────
    source_img = Image.open(io.BytesIO(image_bytes))

    for region, match_list in matches_per_region.items():
        board_id = cfg.board_map.get(region)
        if not board_id:
            logger.warning("No board configured for region %s; skipping", region)
            continue

        # Ensure we have at least 1, pad with None slots if fewer than 3
        padded = match_list[:3]

        # Composite with up to 3 matches in the grid
        composite = compose_pin_image(source_img, padded)

        # Save to bytes
        buf = io.BytesIO()
        composite.save(buf, format="JPEG", quality=92, optimize=True)
        composite_bytes = buf.getvalue()

        # Upload to Pinterest media endpoint
        if pinterest and not dry_run:
            media_url = await _upload_image(pinterest, composite_bytes)
            if not media_url:
                logger.error("Failed to upload composite for %s / %s", region, match_list[0].get("name"))
                continue

            # Build pin metadata from best match
            best = match_list[0]
            title = _pin_title(best)
            description = _pin_description(best, pin)
            link = best.get("product_url") or None

            await pinterest.create_pin(
                board_id=board_id,
                image_url=media_url,
                title=title,
                description=description,
                link=link,
            )
            logger.info("Pinned to %s board (region=%s): %s", board_id, region, title)
        elif dry_run:
            logger.info(
                "[DRY RUN] Would pin to board %s (region=%s): %d match(es), best: %s — %s, %s %s, %s bytes",
                board_id,
                region,
                len(match_list),
                match_list[0].get("name"),
                match_list[0].get("brand"),
                match_list[0].get("currency", ""),
                match_list[0].get("price_current", ""),
                len(composite_bytes),
            )
        else:
            logger.warning("Pinterest not configured; skipping pin creation")


# ── Helpers ─────────────────────────────────────────────────


def _pin_image_url(pin: dict[str, Any]) -> str | None:
    """Extract the best available image URL from a pin dict."""
    # Pinterest API returns media.images with various sizes
    media = pin.get("media") or {}
    images = media.get("images") or {}
    # Prefer largest (1200x) then fall back
    for size in ("1200x", "600x", "400x", "original"):
        url = images.get(size, {}).get("url")
        if url:
            return url
    # Fallback: direct image field
    return media.get("url") or pin.get("image_url")


def _pin_title(product: dict[str, Any]) -> str:
    """Generate a pSEO-optimised pin title from a product."""
    name = product.get("name", "Fashion Find")
    brand = product.get("brand", "")
    price = product.get("price_current", "")
    currency = product.get("currency", "")
    parts = [name]
    if brand:
        parts.append(f"by {brand}")
    if price:
        parts.append(f"{currency} {price}".strip())
    parts.append("| SwagWatch")
    return " — ".join(parts)[:500]


def _pin_description(product: dict[str, Any], source_pin: dict[str, Any]) -> str:
    """Generate a pSEO-optimised description."""
    name = product.get("name", "this look")
    brand = product.get("brand", "")
    price = product.get("price_current", "")
    currency = product.get("currency", "")
    price_str = f"{currency} {price}".strip() if price else ""

    desc = f"Shop the {name}"
    if brand:
        desc += f" from {brand}"
    if price_str:
        desc += f" at {price_str}"
    desc += (
        ". Discover similar styles and build your perfect wardrobe "
        "with SwagWatch — the smart outfit search engine."
    )

    # Add source attribution
    source_title = source_pin.get("title") or ""
    if source_title:
        desc += f" Inspired by: {source_title}"

    return desc[:500]
