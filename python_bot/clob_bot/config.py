"""Configuration for the Polymarket CLOB trading bot.

The module centralizes environment-derived settings and prevents hardcoding
API endpoints. Users must provide REST and WebSocket URLs through
environment variables; the bot fails fast when they are absent to avoid
accidental requests to incorrect services.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional


@dataclass
class EndpointConfig:
    rest_base_url: str
    ws_market_url: str
    ws_user_url: str


@dataclass
class BotConfig:
    api_key: Optional[str]
    api_secret: Optional[str]
    api_passphrase: Optional[str]
    endpoints: EndpointConfig
    market_slug: str = "bitcoin-price-up-in-next-15-minutes"
    tick_size: float = 0.001
    min_order_size: float = 5.0
    max_order_loss: float = 1.0
    bankroll: float = 100.0
    max_inventory: float = 20.0
    quote_size: float = 5.0
    spread_normal: float = 0.004
    spread_wide: float = 0.006
    arb_threshold: float = 0.994
    arb_leg_retry_slip: float = 0.002
    reduce_activity_seconds: int = 90
    cancel_all_seconds: int = 45
    force_flat_seconds: int = 30
    reconcile_seconds: int = 5
    paper_trading: bool = True
    end_time: Optional[datetime] = None

    @property
    def kill_switch_limit(self) -> float:
        return -5.0

    @classmethod
    def from_env(cls) -> "BotConfig":
        rest_base_url = os.environ.get("POLY_REST_BASE_URL")
        ws_market_url = os.environ.get("POLY_WS_MARKET_URL")
        ws_user_url = os.environ.get("POLY_WS_USER_URL")

        if not rest_base_url or not ws_market_url or not ws_user_url:
            missing = [
                name
                for name, value in {
                    "POLY_REST_BASE_URL": rest_base_url,
                    "POLY_WS_MARKET_URL": ws_market_url,
                    "POLY_WS_USER_URL": ws_user_url,
                }.items()
                if not value
            ]
            raise RuntimeError(
                "Missing required endpoint configuration: " + ", ".join(missing)
            )

        endpoints = EndpointConfig(
            rest_base_url=rest_base_url,
            ws_market_url=ws_market_url,
            ws_user_url=ws_user_url,
        )

        end_time_env = os.environ.get("POLY_MARKET_END_TIME")
        end_time = None
        if end_time_env:
            end_time = datetime.fromisoformat(end_time_env).replace(tzinfo=timezone.utc)

        return cls(
            api_key=os.environ.get("POLY_API_KEY"),
            api_secret=os.environ.get("POLY_API_SECRET"),
            api_passphrase=os.environ.get("POLY_API_PASSPHRASE"),
            endpoints=endpoints,
            market_slug=os.environ.get(
                "POLY_MARKET_SLUG", "bitcoin-price-up-in-next-15-minutes"
            ),
            paper_trading=os.environ.get("POLY_PAPER", "true").lower() == "true",
            end_time=end_time,
        )


__all__ = ["BotConfig", "EndpointConfig"]
