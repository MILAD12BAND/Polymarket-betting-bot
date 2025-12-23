from __future__ import annotations

import asyncio
import os
import signal
import time
from pathlib import Path
from typing import Dict, Optional

from .clients.rest import BaseExecutionClient, PaperExecutionClient, RestExecutionClient
from .clients.ws import MarketDataListener, UserChannelListener
from .config import BotConfig
from .engine.arbitrage import SumToOneArb
from .engine.market_maker import MarketMaker
from .engine.reconciler import Reconciler
from .engine.risk import RiskEngine
from .models.core import MarketState, Order, OrderBook, Position
from .utils.database import Database
from .utils.logger import get_logger, setup_logging

logger = get_logger(__name__)


class BotApp:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self.db = Database(Path(os.environ.get("POLY_DB", "bot.db")))
        self.market_state = MarketState(slug=config.market_slug)
        self.market_maker = MarketMaker(config)
        self.arb = SumToOneArb(config)
        self.risk = RiskEngine(config)
        self.execution: BaseExecutionClient = (
            PaperExecutionClient() if config.paper_trading else RestExecutionClient(config)
        )
        self.positions: Dict[str, Position] = {p.outcome: p for p in self.db.load_positions()}
        self.end_time = config.end_time

    async def start(self) -> None:
        self._attach_signals()
        self.db.set_last_market_slug(self.config.market_slug)
        reconciler = Reconciler(self.config.reconcile_seconds, self.sync_state)

        async with MarketDataListener(self.config, self.on_book) as _md, UserChannelListener(
            self.config, self.on_user_event
        ) as _usr:
            await asyncio.gather(self.run_strategy(), reconciler.run())

    def on_book(self, slug: str, book: OrderBook) -> None:
        self.market_state.order_books[slug] = book
        logger.debug("Book stored for %s", slug)

    def on_user_event(self, event: Dict) -> None:
        logger.info("User event: %s", event)
        if event.get("type") == "fill":
            fill = event["fill"]
            self.market_maker.apply_fill(fill.get("outcome", ""), fill.get("side", ""), float(fill.get("size", 0)))
            self.risk.register_fill(
                order=event.get("order"), price=float(fill.get("price", 0)), size=float(fill.get("size", 0))
            )

    async def run_strategy(self) -> None:
        while True:
            yes_book = self.market_state.order_books.get(self.config.market_slug)
            no_book = self.market_state.order_books.get(self.config.market_slug + "-no")
            if yes_book and no_book:
                await self._maybe_trade(yes_book, no_book)
            await asyncio.sleep(0.5)

    async def _maybe_trade(self, yes_book: OrderBook, no_book: OrderBook) -> None:
        now = time.time()
        seconds_to_end = self._seconds_to_end(now)
        if seconds_to_end is not None and seconds_to_end <= self.config.force_flat_seconds:
            logger.warning("Force flat window reached")
            await self._flatten_all()
            return
        if seconds_to_end is not None and seconds_to_end <= self.config.cancel_all_seconds:
            logger.info("Cancel-all window reached")
            await self._cancel_all()
            return

        spread_bump = 0.0
        if seconds_to_end is not None and seconds_to_end <= self.config.reduce_activity_seconds:
            spread_bump = 2 * self.config.tick_size
        quotes = self.market_maker.build_quotes(yes_book, no_book, spread_bump=spread_bump)
        if quotes:
            orders = self.market_maker.to_orders(quotes)
            await asyncio.gather(*(self.execution.place_order(o) for o in orders))
            for o in orders:
                self.db.record_order(o)

        if self.arb.should_trigger(yes_book, no_book, now, seconds_to_end):
            await self.arb.execute(
                yes_book,
                no_book,
                place_order=self.execution.place_order,
                cancel=lambda: self.execution.cancel_order(""),
                flatten=lambda outcome=None: self._flatten_outcome(outcome),
            )

        best_bids = {
            "YES": yes_book.best_bid.price if yes_book.best_bid else None,
            "NO": no_book.best_bid.price if no_book.best_bid else None,
        }
        actions = self.risk.evaluate(self.positions, {k: v for k, v in best_bids.items() if v is not None})
        if actions:
            await self.risk.enforce(actions, cancel_all=self._cancel_all, flatten=lambda: self._flatten_all())

    async def _cancel_all(self) -> None:
        open_orders = await self.execution.fetch_open_orders()
        for order in open_orders:
            await self.execution.cancel_order(order.client_order_id)
            order.status = "cancelled"
            self.db.record_order(order)

    async def _flatten_outcome(self, outcome: Optional[str] = None) -> None:
        open_orders = await self.execution.fetch_open_orders()
        for order in open_orders:
            if outcome and order.outcome != outcome:
                continue
            await self.execution.cancel_order(order.client_order_id)
        pos = self.positions.get(outcome) if outcome else None
        if pos and abs(pos.net_shares) > 0:
            side = "sell" if pos.net_shares > 0 else "buy"
            order = Order(
                client_order_id="",
                side=side,
                outcome=outcome or pos.outcome,
                price=1.0,
                size=abs(pos.net_shares),
                time_in_force="IOC",
                ioc=True,
            )
            await self.execution.place_order(order)

    async def _flatten_all(self) -> None:
        for outcome in list(self.positions.keys()):
            await self._flatten_outcome(outcome)

    async def sync_state(self) -> None:
        logger.info("Reconciling state")
        open_orders = await self.execution.fetch_open_orders()
        positions = await self.execution.fetch_positions()
        self.db.update_orders(open_orders)
        for pos in positions:
            self.positions[pos.outcome] = pos
            self.db.update_position(pos)

    def _seconds_to_end(self, now: float) -> Optional[float]:
        if not self.end_time:
            return None
        return (self.end_time.timestamp() - now)

    def _attach_signals(self) -> None:
        loop = asyncio.get_event_loop()
        loop.add_signal_handler(signal.SIGINT, lambda: asyncio.create_task(self._shutdown()))
        loop.add_signal_handler(signal.SIGTERM, lambda: asyncio.create_task(self._shutdown()))

    async def _shutdown(self) -> None:
        logger.warning("Shutting down bot")
        await self._cancel_all()
        self.db.close()
        asyncio.get_event_loop().stop()


def main() -> None:
    setup_logging()
    config = BotConfig.from_env()
    app = BotApp(config)
    asyncio.run(app.start())


if __name__ == "__main__":
    main()
