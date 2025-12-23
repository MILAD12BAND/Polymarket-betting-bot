from __future__ import annotations

import asyncio
from typing import Callable

from ..utils.logger import get_logger

logger = get_logger(__name__)


class Reconciler:
    def __init__(self, interval: int, sync_fn: Callable[[], asyncio.Future]):
        self.interval = interval
        self.sync_fn = sync_fn

    async def run(self) -> None:
        while True:
            try:
                await self.sync_fn()
            except Exception as exc:  # noqa: PERF203
                logger.error("Reconciliation error: %s", exc)
            await asyncio.sleep(self.interval)


__all__ = ["Reconciler"]
