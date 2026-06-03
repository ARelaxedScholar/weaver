"""SwagWatch Engine REST API client.

Provides methods to:
- Send an image for discovery (garment detection + embedding)
- Search for similar products via visual search embedding
- Fetch garment details by ID
"""

from __future__ import annotations

import base64
import logging
from typing import Any

import httpx

from weaver.config import load as load_config

logger = logging.getLogger(__name__)

BASE_TIMEOUT = 60.0  # discovery can be slow


class EngineClient:
    """Thin client for the SwagWatch engine API."""

    def __init__(self, base_url: str, api_key: str) -> None:
        self._base = base_url.rstrip("/")
        self._headers = {
            "X-Api-Key": api_key,
            "Content-Type": "application/json",
        }
        self._client = httpx.AsyncClient(
            base_url=self._base,
            headers=self._headers,
            timeout=BASE_TIMEOUT,
        )

    # ── Discovery ────────────────────────────────────────────

    async def discover(self, image_bytes: bytes) -> dict[str, Any] | None:
        """Run discovery on raw image bytes.

        Returns the ``DiscoveryResponse`` dict with masks and segments,
        or ``None`` if no garment segments were found.
        """
        image_b64 = base64.b64encode(image_bytes).decode("ascii")
        payload = {"image_b64": image_b64}

        resp = await self._client.post("/engine/v1/discovery", json=payload)
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        return data

    # ── Visual Search ────────────────────────────────────────

    async def visual_search(
        self,
        embedding: list[float],
        region_code: str,
        *,
        limit: int = 5,
        score_threshold: float | None = None,
    ) -> list[dict[str, Any]]:
        """Search products by embedding vector, scoped to a region.

        Returns a list of result dicts sorted by relevance (highest score first).
        """
        payload: dict[str, Any] = {
            "embedding": embedding,
            "region_code": region_code,
            "limit": limit,
        }
        if score_threshold is not None:
            payload["score_threshold"] = score_threshold

        resp = await self._client.post("/engine/v1/search/visual", json=payload)
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        return data.get("results", [])

    # ── Lifecycle ────────────────────────────────────────────

    async def close(self) -> None:
        await self._client.aclose()


def from_config() -> EngineClient:
    cfg = load_config()
    return EngineClient(
        base_url=cfg.engine_url,
        api_key=cfg.engine_api_key,
    )
