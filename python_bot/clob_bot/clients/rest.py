from __future__ import annotations

import asyncio
import uuid
from typing import Any, Dict, List, Optional

import httpx

from ..config import BotConfig
from ..models.core import Fill, Order, Position
from ..utils.logger import get_logger

logger = get_logger(__name__)


class ExecutionError(RuntimeError):
    pass


class BaseExecutionClient:
    async def place_order(self, order: Order) -> Order:
        raise NotImplementedError

    async def cancel_order(self, client_order_id: str) -> None:
        raise NotImplementedError

    async def fetch_open_orders(self) -> List[Order]:
        raise NotImplementedError

    async def fetch_positions(self) -> List[Position]:
        raise NotImplementedError


class RestExecutionClient(BaseExecutionClient):
    def __init__(self, config: BotConfig) -> None:
        self.config = config
        self.client = httpx.AsyncClient(timeout=10)

    async def _request(self, method: str, path: str, json_body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{self.config.endpoints.rest_base_url.rstrip('/')}/{path.lstrip('/')}"
        headers = {
            "X-API-KEY": self.config.api_key or "",
            "X-API-SECRET": self.config.api_secret or "",
            "X-API-PASSPHRASE": self.config.api_passphrase or "",
        }

        backoff = 1
        for attempt in range(5):
            try:
                resp = await self.client.request(method, url, json=json_body, headers=headers)
                resp.raise_for_status()
                return resp.json()
            except Exception as exc:  # noqa: PERF203
                logger.error("REST error %s on %s %s (attempt %s)", exc, method, path, attempt + 1)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 8)
        raise ExecutionError(f"Failed to call {path} after retries")

    async def place_order(self, order: Order) -> Order:
        payload = {
            "clientOrderId": order.client_order_id or uuid.uuid4().hex,
            "side": order.side,
            "size": order.size,
            "price": order.price,
            "outcome": order.outcome,
            "timeInForce": order.time_in_force,
            "ioc": order.ioc,
        }
        logger.info("Submitting order: %s", payload)
        data = await self._request("POST", "orders", payload)
        order.client_order_id = data.get("clientOrderId", payload["clientOrderId"])
        order.status = data.get("status", order.status)
        return order

    async def cancel_order(self, client_order_id: str) -> None:
        logger.info("Cancel order %s", client_order_id)
        await self._request("DELETE", f"orders/{client_order_id}")

    async def fetch_open_orders(self) -> List[Order]:
        data = await self._request("GET", "orders/open")
        results: List[Order] = []
        for raw in data.get("orders", []):
            results.append(
                Order(
                    client_order_id=raw["clientOrderId"],
                    side=raw["side"],
                    outcome=raw["outcome"],
                    price=float(raw["price"]),
                    size=float(raw["size"]),
                    status=raw.get("status", "open"),
                    time_in_force=raw.get("timeInForce", "GTC"),
                    ioc=raw.get("ioc", False),
                )
            )
        return results

    async def fetch_positions(self) -> List[Position]:
        data = await self._request("GET", "positions")
        positions: List[Position] = []
        for raw in data.get("positions", []):
            positions.append(
                Position(
                    outcome=raw["outcome"],
                    net_shares=float(raw.get("netShares", 0)),
                    entry_cost=float(raw.get("entryCost", 0)),
                    realized_pnl=float(raw.get("realizedPnl", 0)),
                )
            )
        return positions


class PaperExecutionClient(BaseExecutionClient):
    def __init__(self) -> None:
        self.orders: Dict[str, Order] = {}
        self.fills: List[Fill] = []
        self.positions: Dict[str, Position] = {}

    async def place_order(self, order: Order) -> Order:
        if not order.client_order_id:
            order.client_order_id = uuid.uuid4().hex
        order.status = "open"
        self.orders[order.client_order_id] = order
        logger.info("[PAPER] Accepted order %s", order)
        return order

    async def cancel_order(self, client_order_id: str) -> None:
        if client_order_id in self.orders:
            self.orders[client_order_id].status = "cancelled"
        logger.info("[PAPER] Cancel order %s", client_order_id)

    async def fetch_open_orders(self) -> List[Order]:
        return [o for o in self.orders.values() if o.status == "open"]

    async def fetch_positions(self) -> List[Position]:
        return list(self.positions.values())

    def simulate_fill(self, client_order_id: str, price: float, size: float) -> Fill:
        order = self.orders[client_order_id]
        order.status = "filled"
        fill = Fill(
            client_order_id=client_order_id,
            outcome=order.outcome,
            side=order.side,
            price=price,
            size=size,
        )
        self.fills.append(fill)
        pos = self.positions.setdefault(order.outcome, Position(outcome=order.outcome))
        if order.side.lower() == "buy":
            pos.entry_cost += price * size
            pos.net_shares += size
        else:
            pos.entry_cost -= price * size
            pos.net_shares -= size
            pos.realized_pnl += price * size
        return fill


__all__ = [
    "BaseExecutionClient",
    "RestExecutionClient",
    "PaperExecutionClient",
    "ExecutionError",
]
