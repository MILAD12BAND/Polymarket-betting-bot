from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from ..models.core import Fill, Order, Position


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        cursor = self.conn.cursor()
        cursor.executescript(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_order_id TEXT UNIQUE,
                side TEXT,
                outcome TEXT,
                price REAL,
                size REAL,
                status TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS fills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_order_id TEXT,
                outcome TEXT,
                side TEXT,
                price REAL,
                size REAL,
                fee REAL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS positions (
                outcome TEXT PRIMARY KEY,
                net_shares REAL,
                entry_cost REAL,
                realized_pnl REAL
            );

            CREATE TABLE IF NOT EXISTS metadata (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            """
        )
        self.conn.commit()

    def record_order(self, order: Order) -> None:
        self.conn.execute(
            """
            INSERT INTO orders (client_order_id, side, outcome, price, size, status)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(client_order_id) DO UPDATE SET
                price=excluded.price,
                size=excluded.size,
                status=excluded.status,
                updated_at=CURRENT_TIMESTAMP
            """,
            (order.client_order_id, order.side, order.outcome, order.price, order.size, order.status),
        )
        self.conn.commit()

    def record_fill(self, fill: Fill) -> None:
        self.conn.execute(
            """
            INSERT INTO fills (client_order_id, outcome, side, price, size, fee)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (fill.client_order_id, fill.outcome, fill.side, fill.price, fill.size, fill.fee),
        )
        self.conn.commit()

    def update_position(self, position: Position) -> None:
        self.conn.execute(
            """
            INSERT INTO positions (outcome, net_shares, entry_cost, realized_pnl)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(outcome) DO UPDATE SET
                net_shares=excluded.net_shares,
                entry_cost=excluded.entry_cost,
                realized_pnl=excluded.realized_pnl
            """,
            (position.outcome, position.net_shares, position.entry_cost, position.realized_pnl),
        )
        self.conn.commit()

    def load_positions(self) -> List[Position]:
        rows = self.conn.execute("SELECT outcome, net_shares, entry_cost, realized_pnl FROM positions").fetchall()
        return [Position(**dict(row)) for row in rows]

    def set_last_market_slug(self, slug: str) -> None:
        self.conn.execute(
            """
            INSERT INTO metadata (key, value) VALUES ('last_market_slug', ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value
            """,
            (slug,),
        )
        self.conn.commit()

    def get_last_market_slug(self) -> Optional[str]:
        row = self.conn.execute("SELECT value FROM metadata WHERE key='last_market_slug'").fetchone()
        return row[0] if row else None

    def update_orders(self, orders: Iterable[Order]) -> None:
        for order in orders:
            self.record_order(order)

    def close(self) -> None:
        self.conn.close()


__all__ = ["Database"]
