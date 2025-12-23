from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncIterator, Callable, Dict, Optional

import websockets
from websockets import WebSocketClientProtocol

from ..config import BotConfig
from ..models.core import BookLevel, OrderBook
from ..utils.logger import get_logger

logger = get_logger(__name__)


class WebsocketManager:
    def __init__(self, url: str, name: str) -> None:
        self.url = url
        self.name = name
        self.ws: Optional[WebSocketClientProtocol] = None
        self.connected = asyncio.Event()

    async def __aenter__(self) -> "WebsocketManager":
        asyncio.create_task(self._run())
        await self.connected.wait()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:  # type: ignore[override]
        if self.ws:
            await self.ws.close()

    async def _run(self) -> None:
        backoff = 1
        while True:
            try:
                async with websockets.connect(self.url) as ws:
                    logger.info("Connected websocket %s", self.name)
                    self.ws = ws
                    self.connected.set()
                    async for msg in ws:
                        await self.on_message(msg)
            except Exception as exc:  # noqa: PERF203
                logger.error("%s websocket error: %s", self.name, exc)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)

    async def on_message(self, message: str) -> None:
        logger.debug("%s message: %s", self.name, message)

    async def send(self, payload: Dict[str, Any]) -> None:
        if not self.ws:
            raise RuntimeError("Websocket not connected")
        await self.ws.send(json.dumps(payload))


class MarketDataListener(WebsocketManager):
    def __init__(self, config: BotConfig, on_book: Callable[[str, OrderBook], None]):
        super().__init__(config.endpoints.ws_market_url, "market")
        self.on_book = on_book

    async def on_message(self, message: str) -> None:  # noqa: D401 - see base class
        data = json.loads(message)
        slug = data.get("market") or data.get("slug")
        book_data = data.get("book") or data
        bids = [BookLevel(price=float(b[0]), size=float(b[1])) for b in book_data.get("bids", [])]
        asks = [BookLevel(price=float(a[0]), size=float(a[1])) for a in book_data.get("asks", [])]
        book = OrderBook(bids=bids, asks=asks, sequence=int(book_data.get("sequence", 0)))
        logger.debug("Book update %s: %s", slug, book)
        if slug:
            self.on_book(slug, book)


class UserChannelListener(WebsocketManager):
    def __init__(self, config: BotConfig, on_event: Callable[[Dict[str, Any]], None]):
        super().__init__(config.endpoints.ws_user_url, "user")
        self.on_event = on_event

    async def on_message(self, message: str) -> None:  # noqa: D401 - see base class
        data = json.loads(message)
        logger.info("User channel event: %s", data)
        self.on_event(data)


async def iterate_messages(ws: WebSocketClientProtocol) -> AsyncIterator[str]:
    async for msg in ws:
        yield msg


__all__ = ["MarketDataListener", "UserChannelListener", "WebsocketManager"]
