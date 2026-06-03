from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    """All Weaver configuration, loaded from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Engine ────────────────────────────────────────────
    engine_url: str = Field(default="http://localhost:3001")
    engine_api_key: str = Field(default="")

    # ── Pinterest ─────────────────────────────────────────
    pinterest_access_token: str = Field(default="")
    pinterest_boards: str = Field(
        default="",
        description="Comma-separated REGION=BOARD_ID pairs, e.g. US=123,CA=456,GB=789",
    )

    # ── Scheduling ────────────────────────────────────────
    run_interval_hours: int = Field(default=2, ge=1, le=168)

    # ── Pinterest source ──────────────────────────────────
    pinterest_trending_topic: str = Field(default="fashion")

    # ── Logging ───────────────────────────────────────────
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(default="INFO")

    # ── Derived ───────────────────────────────────────────
    @property
    def board_map(self) -> dict[str, str]:
        """Parse REGION=BOARD_ID pairs from `pinterest_boards`.

        Returns a dict like ``{"US": "123", "CA": "456"}``.
        """
        result: dict[str, str] = {}
        for pair in self.pinterest_boards.split(","):
            pair = pair.strip()
            if not pair:
                continue
            if "=" not in pair:
                continue
            region, board_id = pair.split("=", 1)
            region = region.strip().upper()
            board_id = board_id.strip()
            if region and board_id:
                result[region] = board_id
        return result

    @property
    def enabled_regions(self) -> list[str]:
        """Return the list of configured region codes."""
        return list(self.board_map.keys())


# ── Global singleton ───────────────────────────────────
_config: Config | None = None


def load() -> Config:
    global _config
    if _config is None:
        _config = Config()  # type: ignore[call-arg]
    return _config


ASSETS_DIR = Path(os.path.dirname(os.path.abspath(__file__))) / ".." / "assets"
STATE_FILE = Path(os.path.dirname(os.path.abspath(__file__))) / ".." / "state.json"
