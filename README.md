# Polymarket CLOB Trading Bot (Python)

A Python 3.11 reference implementation for a Polymarket CLOB market-making and
sum-to-1 arbitrage bot targeting the market **"Bitcoin price up in next 15
minutes?"** with YES/NO outcomes.

## Features
- WebSocket listeners for market order books (L2) and user channels.
- REST client for order placement/cancel and position fetch with retry/backoff
  and idempotent `client_order_id` handling.
- SQLite persistence for orders, fills, positions, realized PnL, and last
  market slug.
- 5-second reconciliation loop to sync open orders and positions.
- Strategy A: inventory-aware market maker with tick rounding, spread control,
  and throttle rules.
- Strategy B: sum-to-1 arbitrage with leg risk handling and late-market cutoff.
- Deterministic risk engine with max-loss-per-trade and daily kill switch.
- Expiry handling windows (reduce activity, cancel, force flat).
- Paper-trading mode that simulates execution without sending live orders.

## Project layout
```
python_bot/
  clob_bot/
    app.py                # Entry point
    config.py             # Environment-driven configuration (no hardcoded endpoints)
    clients/              # REST + WebSocket clients and paper executor
    engine/               # Strategies, risk checks, reconciliation loop
    models/               # Core dataclasses for books, orders, fills, quotes
    utils/                # Logging + SQLite helpers
```

## Setup
1. Ensure Python 3.11 is available.
2. Install dependencies:
   ```bash
   cd python_bot
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Create a `.env` file (or export environment variables) with **all** required
   URLs and credentials:
   ```bash
   POLY_REST_BASE_URL=<rest_api_base_url>
   POLY_WS_MARKET_URL=<websocket_market_url>
   POLY_WS_USER_URL=<websocket_user_url>
   POLY_API_KEY=<api_key>
   POLY_API_SECRET=<api_secret>
   POLY_API_PASSPHRASE=<api_passphrase>
   POLY_MARKET_SLUG=bitcoin-price-up-in-next-15-minutes
   POLY_MARKET_END_TIME=<ISO8601 end time, e.g. 2024-12-31T23:59:00>
   POLY_DB=bot.db
   POLY_PAPER=true   # set to false to use live REST calls
   ```
   > API paths are **not** hardcoded; supply the correct endpoints above.

4. Activate paper trading (default) to dry-run the strategy without sending
   orders. Set `POLY_PAPER=false` to use the REST client once endpoints are
   provided.

## Running
```bash
source .venv/bin/activate
python -m clob_bot.app
```

The bot will:
- Connect to the market and user WebSocket channels.
- Continuously quote YES/NO bids/asks (5-share size) when both books are sane
  (bestBid > 0, bestAsk < 1, bestBid < bestAsk, spread ≤ 0.03), pricing with the
  specified spread/latency/inventory skew rules.
- Attempt sum-to-1 arbitrage when `ask_yes + ask_no ≤ 0.994`, with leg retries
  (+0.002 slippage) and flattening safeguards.
- Enforce hard risk rules (max $1 loss per exposure block, daily -$5 kill
  switch), and follow expiry windows (reduce activity at T-90s, cancel at T-45s,
  force flat at T-30s).
- Persist every order/fill/position and reconcile with the venue every 5 seconds.

## Paper trading notes
The `PaperExecutionClient` mirrors the REST interface but only updates in-memory
orders and fills. It is activated when `POLY_PAPER=true`; no network calls are
made.

## Getting credentials
1. Generate API keys in your Polymarket account dashboard.
2. Create passphrase/secret as required by the CLOB API.
3. Populate the `.env` values; keep them out of version control.

## Logging & observability
Logs are printed to stdout with timestamps and include book snapshots, quotes,
orders, fills, and risk actions. Adjust log level via the `setup_logging` call
in `clob_bot/app.py` if needed.

## Caveats
- Network message schemas can change; verify subscription payloads for your
  environment before running live.
- Always start in paper mode with a test database to validate behavior.
