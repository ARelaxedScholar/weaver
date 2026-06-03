"""Pinterest API v5 client.

Handles:
- Fetching trending pins for a topic (discovery source)
- Creating a new pin on a board
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from weaver.config import load as load_config

logger = logging.getLogger(__name__)

PINTEREST_API = "https://api.pinterest.com/v5"


class PinterestClient:
    """Thin client for Pinterest API v5."""

    def __init__(self, access_token: str) -> None:
        self._headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        self._client = httpx.AsyncClient(
            base_url=PINTEREST_API,
            headers=self._headers,
            timeout=30.0,
        )

    # ── Trending pins (source material) ──────────────────────

    async def fetch_trending_pins(
        self,
        topic: str = "fashion",
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Fetch trending pins for a topic.

        Returns a list of pin dicts, each containing at minimum
        ``id``, ``title``, ``description``, ``media`` (with ``images``).
        """
        params: dict[str, Any] = {
            "topic": topic,
            "limit": min(limit, 50),
        }
        resp = await self._client.get("/pins/trending", params=params)
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        return data.get("items", [])

    # ── Create a pin ────────────────────────────────────────

    async def create_pin(
        self,
        board_id: str,
        image_url: str,
        title: str,
        description: str,
        link: str | None = None,
        alt_text: str | None = None,
    ) -> dict[str, Any] | None:
        """Create a new pin on the given board.

        Parameters
        ----------
        board_id:
            Pinterest board ID to pin to.
        image_url:
            Publicly accessible URL of the image to pin.
        title:
            Pin title (500 char max).
        description:
            Pin description (500 char max).
        link:
            Optional destination URL when the pin is clicked.
        alt_text:
            Optional accessibility alt text.

        Returns the created pin dict, or ``None`` on failure.
        """
        payload: dict[str, Any] = {
            "board_id": board_id,
            "media_source": {
                "source_type": "image_url",
                "url": image_url,
            },
            "title": title[:500],
            "description": description[:500],
        }
        if link:
            payload["link"] = link
        if alt_text:
            payload["alt_text"] = alt_text[:500]

        resp = await self._client.post("/pins", json=payload)
        resp.raise_for_status()
        result: dict[str, Any] = resp.json()
        logger.info("Created pin %s on board %s", result.get("id"), board_id)
        return result

    # ── Lifecycle ────────────────────────────────────────────

    async def close(self) -> None:
        await self._client.aclose()
