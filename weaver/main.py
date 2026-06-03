"""Weaver — Marketing Bot entry point.

Runs on a scheduled loop, fetching trending Pinterest images,
matching them against the SwagWatch catalog, compositing branded
images, and pinning them to Pinterest boards.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys

import structlog

from weaver.config import load as load_config
from weaver.pipeline import run_once

logger = logging.getLogger(__name__)


def _setup_logging() -> None:
    cfg = load_config()
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    logging.basicConfig(format="%(message)s", level=cfg.log_level, stream=sys.stdout)
    logging.getLogger("httpx").setLevel(logging.WARNING)


async def _run_loop() -> None:
    """Run the pipeline every N hours until cancelled."""
    cfg = load_config()
    logger.info(
        "Weaver started — running every %d hour(s), %d region(s): %s",
        cfg.run_interval_hours,
        len(cfg.enabled_regions),
        ", ".join(cfg.enabled_regions),
    )

    # First run immediately
    await run_once()

    while True:
        await asyncio.sleep(cfg.run_interval_hours * 3600)
        logger.info("=== Pipeline cycle ===")
        try:
            await run_once()
        except Exception:
            logger.exception("Unhandled error in pipeline cycle; continuing")
            await asyncio.sleep(30)


def main() -> None:
    parser = argparse.ArgumentParser(prog="weaver", description="SwagWatch pSEO marketing bot")
    parser.add_argument(
        "--run-once", "-1",
        action="store_true",
        help="Run one pipeline cycle then exit (used with systemd timer)",
    )
    parser.add_argument(
        "--dry-run", "-n",
        action="store_true",
        help="Log what would happen but do not create pins",
    )
    args = parser.parse_args()

    _setup_logging()
    cfg = load_config()

    if not cfg.engine_api_key:
        logger.error("ENGINE_API_KEY is required")
        sys.exit(1)

    if not cfg.board_map:
        logger.warning("No PINTEREST_BOARDS configured — pipeline will run in analysis-only mode")

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    # Handle graceful shutdown
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, lambda: loop.stop())

    try:
        if args.run_once:
            loop.run_until_complete(run_once(dry_run=args.dry_run))
        else:
            loop.run_until_complete(_run_loop())
    except KeyboardInterrupt:
        pass
    finally:
        loop.close()
        logger.info("Weaver stopped")


if __name__ == "__main__":
    main()

