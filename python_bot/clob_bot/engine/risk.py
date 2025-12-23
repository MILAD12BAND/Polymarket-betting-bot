from __future__ import annotations

import asyncio
from typing import Dict, List

from ..config import BotConfig
from ..models.core import ExposureBlock, Order, Position
from ..utils.logger import get_logger

logger = get_logger(__name__)


class RiskEngine:
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self.exposures: Dict[str, List[ExposureBlock]] = {}
        self.realized_pnl: float = 0.0

    def register_fill(self, order: Order, price: float, size: float) -> None:
        if order.side.lower() == "buy":
            block = ExposureBlock(outcome=order.outcome, net_shares=size, entry_cost=price * size)
            self.exposures.setdefault(order.outcome, []).append(block)
            logger.info("Recorded exposure block %s", block)
        else:
            self.realized_pnl += price * size
            logger.info("Recorded realized PnL %.2f", self.realized_pnl)

    def evaluate(self, positions: Dict[str, Position], best_bids: Dict[str, float]) -> List[str]:
        actions: List[str] = []
        for outcome, blocks in self.exposures.items():
            bid = best_bids.get(outcome)
            for block in list(blocks):
                if bid is None:
                    continue
                pnl = block.pnl(bid)
                if pnl <= -self.config.max_order_loss:
                    actions.append(f"Flatten {outcome} block {block} due to pnl {pnl:.2f}")
        if self.realized_pnl <= self.config.kill_switch_limit:
            actions.append("Kill switch triggered: realized pnl limit breached")
        return actions

    def flatten_block(self, outcome: str, blocks: List[ExposureBlock]) -> None:
        self.exposures[outcome] = [b for b in blocks if b.net_shares != 0]

    async def enforce(self, actions: List[str], cancel_all: callable, flatten: callable) -> None:  # type: ignore[override]
        for action in actions:
            logger.warning(action)
            await cancel_all()
            await flatten()
            await asyncio.sleep(0.1)


__all__ = ["RiskEngine"]
