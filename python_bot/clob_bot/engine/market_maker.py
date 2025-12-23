from __future__ import annotations

import time
from typing import Dict, List, Optional, Tuple

from ..config import BotConfig
from ..models.core import Order, OrderBook, Quote
from ..utils.logger import get_logger

logger = get_logger(__name__)


def round_to_tick(value: float, tick_size: float) -> float:
    return round(value / tick_size) * tick_size


class MarketMaker:
    def __init__(self, config: BotConfig, last_quote_time: Optional[Dict[str, float]] = None) -> None:
        self.config = config
        self.inventory: Dict[str, float] = {}
        self.last_quote_time = last_quote_time or {"buy": 0.0, "sell": 0.0}
        self.last_quotes: Dict[str, Quote] = {}

    def _pricing(self, book_yes: OrderBook, spread_bump: float = 0.0) -> Tuple[float, float]:
        best_bid = book_yes.best_bid.price if book_yes.best_bid else 0
        best_ask = book_yes.best_ask.price if book_yes.best_ask else 1
        mid_yes = (best_bid + best_ask) / 2
        spread = (best_ask - best_bid)
        half_spread = self.config.spread_wide if spread > 0.01 else self.config.spread_normal
        half_spread += spread_bump

        inv = self.inventory.get("YES", 0.0)
        inv_skew = max(min(inv * 0.0002, 0.004), -0.004)
        bid_yes = round_to_tick(mid_yes - half_spread - inv_skew, self.config.tick_size)
        ask_yes = round_to_tick(mid_yes + half_spread - inv_skew, self.config.tick_size)
        logger.debug(
            "Pricing mid=%s spread=%s inv=%s skew=%s -> bid=%s ask=%s",
            mid_yes,
            spread,
            inv,
            inv_skew,
            bid_yes,
            ask_yes,
        )
        return bid_yes, ask_yes

    def _sane_book(self, book: OrderBook) -> bool:
        if not book.best_bid or not book.best_ask:
            return False
        return (
            book.best_bid.price > 0
            and book.best_ask.price < 1
            and book.best_bid.price < book.best_ask.price
            and (book.best_ask.price - book.best_bid.price) <= 0.03
        )

    def should_quote(self, book_yes: OrderBook, book_no: OrderBook) -> bool:
        return self._sane_book(book_yes) and self._sane_book(book_no)

    def inventory_gate(self, outcome: str, side: str) -> bool:
        inv = self.inventory.get(outcome, 0.0)
        if abs(inv) >= self.config.max_inventory and ((side == "buy" and inv > 0) or (side == "sell" and inv < 0)):
            logger.warning("Inventory gate closed for %s %s (%.2f)", outcome, side, inv)
            return False
        return True

    def build_quotes(self, book_yes: OrderBook, book_no: OrderBook, spread_bump: float = 0.0) -> List[Quote]:
        if not self.should_quote(book_yes, book_no):
            logger.info("Books not sane; skipping quote")
            return []
        bid_yes, ask_yes = self._pricing(book_yes, spread_bump=spread_bump)
        quotes: List[Quote] = [
            Quote(side="buy", outcome="YES", price=bid_yes, size=self.config.quote_size),
            Quote(side="sell", outcome="YES", price=ask_yes, size=self.config.quote_size),
            Quote(side="buy", outcome="NO", price=round_to_tick(1 - ask_yes, self.config.tick_size), size=self.config.quote_size),
            Quote(side="sell", outcome="NO", price=round_to_tick(1 - bid_yes, self.config.tick_size), size=self.config.quote_size),
        ]
        now = time.time()
        filtered: List[Quote] = []
        for q in quotes:
            if not self.inventory_gate(q.outcome, q.side):
                continue
            last = self.last_quotes.get(f"{q.outcome}-{q.side}")
            if last and abs(last.price - q.price) < self.config.tick_size:
                continue
            if now - self.last_quote_time.get(q.side, 0) < 1:
                continue
            filtered.append(q)
            self.last_quote_time[q.side] = now
            self.last_quotes[f"{q.outcome}-{q.side}"] = q
            logger.info("Prepared quote %s", q)
        return filtered

    def apply_fill(self, outcome: str, side: str, size: float) -> None:
        delta = size if side.lower() == "buy" else -size
        self.inventory[outcome] = self.inventory.get(outcome, 0.0) + delta
        logger.info("Updated inventory %s -> %.2f", outcome, self.inventory[outcome])

    def to_orders(self, quotes: List[Quote]) -> List[Order]:
        orders: List[Order] = []
        for q in quotes:
            orders.append(
                Order(
                    client_order_id="",
                    side=q.side,
                    outcome=q.outcome,
                    price=q.price,
                    size=q.size,
                )
            )
        return orders


__all__ = ["MarketMaker", "round_to_tick"]
