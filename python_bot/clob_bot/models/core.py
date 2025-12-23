from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class BookLevel:
    price: float
    size: float


@dataclass
class OrderBook:
    bids: List[BookLevel] = field(default_factory=list)
    asks: List[BookLevel] = field(default_factory=list)
    sequence: int = 0

    @property
    def best_bid(self) -> Optional[BookLevel]:
        return self.bids[0] if self.bids else None

    @property
    def best_ask(self) -> Optional[BookLevel]:
        return self.asks[0] if self.asks else None


@dataclass
class MarketState:
    slug: str
    order_books: Dict[str, OrderBook] = field(default_factory=dict)
    outcomes: Dict[str, str] = field(default_factory=dict)
    clob_token_ids: Dict[str, str] = field(default_factory=dict)

    def update_tokens(self, outcomes_json: str, clob_token_ids_json: str) -> None:
        self.outcomes = json.loads(outcomes_json)
        self.clob_token_ids = json.loads(clob_token_ids_json)


@dataclass
class Position:
    outcome: str
    net_shares: float = 0.0
    entry_cost: float = 0.0
    realized_pnl: float = 0.0

    def mark_to_market(self, best_bid: Optional[float]) -> float:
        if best_bid is None:
            return self.realized_pnl
        return self.realized_pnl + (best_bid * self.net_shares - self.entry_cost)


@dataclass
class ExposureBlock:
    outcome: str
    net_shares: float
    entry_cost: float

    def pnl(self, mark_price: float) -> float:
        return mark_price * self.net_shares - self.entry_cost


@dataclass
class Quote:
    side: str
    outcome: str
    price: float
    size: float


@dataclass
class Order:
    client_order_id: str
    side: str
    outcome: str
    price: float
    size: float
    time_in_force: str = "GTC"
    ioc: bool = False
    status: str = "open"


@dataclass
class Fill:
    client_order_id: str
    outcome: str
    side: str
    price: float
    size: float
    fee: float = 0.0


__all__ = [
    "BookLevel",
    "OrderBook",
    "MarketState",
    "Position",
    "ExposureBlock",
    "Quote",
    "Order",
    "Fill",
]
