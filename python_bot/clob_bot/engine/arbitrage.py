from __future__ import annotations

import asyncio
import time
from typing import List, Optional

from ..config import BotConfig
from ..models.core import Order, OrderBook
from ..utils.logger import get_logger

logger = get_logger(__name__)


class SumToOneArb:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self.inflight = False
        self.last_attempt_ts: float = 0.0

    def should_trigger(self, book_yes: OrderBook, book_no: OrderBook, now: float, seconds_to_end: Optional[float]) -> bool:
        if seconds_to_end is not None and seconds_to_end <= 90:
            return False
        if not book_yes.best_ask or not book_no.best_ask:
            return False
        total = book_yes.best_ask.price + book_no.best_ask.price
        logger.debug("ARB check total=%s", total)
        return total <= self.config.arb_threshold and not self.inflight

    async def execute(self, book_yes: OrderBook, book_no: OrderBook, place_order: callable, cancel: callable, flatten: callable) -> None:  # type: ignore[override]
        self.inflight = True
        self.last_attempt_ts = time.time()
        yes_order = Order(client_order_id="", side="buy", outcome="YES", price=book_yes.best_ask.price, size=self.config.quote_size, time_in_force="IOC", ioc=True)
        no_order = Order(client_order_id="", side="buy", outcome="NO", price=book_no.best_ask.price, size=self.config.quote_size, time_in_force="IOC", ioc=True)
        logger.info("ARB placing legs %s / %s", yes_order.price, no_order.price)
        yes_resp, no_resp = await asyncio.gather(place_order(yes_order), place_order(no_order))
        await self._settle_pair(yes_resp, no_resp, book_yes, book_no, place_order, cancel, flatten)
        self.inflight = False

    async def _settle_pair(self, yes_order: Order, no_order: Order, book_yes: OrderBook, book_no: OrderBook, place_order: callable, cancel: callable, flatten: callable) -> None:  # type: ignore[override]
        await asyncio.sleep(1)
        if yes_order.status == "filled" and no_order.status == "filled":
            logger.info("ARB both legs filled")
            return
        slippage = self.config.arb_leg_retry_slip
        if yes_order.status != "filled" and book_yes.best_ask:
            yes_order.price = min(yes_order.price + slippage, 1.0)
            logger.info("Retry YES leg at %s", yes_order.price)
            await place_order(yes_order)
        if no_order.status != "filled" and book_no.best_ask:
            no_order.price = min(no_order.price + slippage, 1.0)
            logger.info("Retry NO leg at %s", no_order.price)
            await place_order(no_order)
        await asyncio.sleep(1)
        if yes_order.status != "filled" and no_order.status == "filled":
            logger.warning("Flatten NO leg; YES missed")
            await flatten("NO")
        if no_order.status != "filled" and yes_order.status == "filled":
            logger.warning("Flatten YES leg; NO missed")
            await flatten("YES")


__all__ = ["SumToOneArb"]
