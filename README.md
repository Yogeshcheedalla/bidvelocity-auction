# BidVelocity — Real-Time Auction Platform

> **Concurrency-safe real-time bidding engine combining pessimistic write locks, optimistic version guards, idempotency replay caching, HMAC auth tokens, and anti-sniping auto-extension.**

---

## Problem Statement
Under concurrent load, naive read-then-write bidding APIs suffer from **double-awards** (two bidders winning at the same price) and **duplicate charges** when mobile/flaky networks retry a `POST /bid` request.

---

## System Architecture
- **Atomic Bidding Engine (`app/engine.py`)**: SQLite `BEGIN IMMEDIATE` pessimistic locking + `WHERE version = ?` optimistic concurrency guard + `idempotency_cache` + HMAC-SHA256 bearer tokens.
- **Real-Time API (`app/main.py`)**: FastAPI REST + `/ws/live` WebSocket broadcaster.
- **Database (SQLite `bidvelocity.db`)**: `auctions`, `bids` (with `UNIQUE idempotency_key`), and `idempotency_cache`.
- **Tests (`tests/test_app.py`)**: Multi-threaded `ThreadPoolExecutor` concurrency test proving only 1 of 2 equal simultaneous bids succeeds, plus idempotency replay and anti-sniping verification.

---

## Core Engineering Features
1. **Auction Catalog & Creation API**: Create timed auctions with starting prices and live status.
2. **Signed Bearer Token Auth**: Stateless HMAC-SHA256 tokens (`/api/auth/token`).
3. **Atomic Bid Placement**: Strict `amount > current_price` and active-window validation.
4. **Live WebSocket Broadcasts (`/ws/live`)**: Pushes accepted bids to connected clients in real time.
5. **Interactive Bidding UI**: Create auctions and place live bids from the browser.

---

## Standout Features (Why This Outperforms Standard CRUD Auction Apps)
1. **Dual Pessimistic + Optimistic Concurrency Control (`place_bid_atomic`)**
   - Acquires an immediate write lock (`BEGIN IMMEDIATE`) and updates `WHERE id = ? AND version = ?`, guaranteeing zero double-awards under simultaneous concurrent bids (verified via `ThreadPoolExecutor` in `pytest`).
2. **Idempotent Retry Replay Cache**
   - Persists `(idem_key, response_json)` inside the same atomic transaction; retried requests with the same `idempotency_key` return the original response (`idempotent_replay: true`) without creating duplicate bids.
3. **Anti-Sniping Auto-Extend Window**
   - Bids arriving within the final `10` seconds automatically extend `ends_at` by `10` seconds (`extended: true`) to prevent last-millisecond sniping.

---

## API Endpoints
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/auth/token` | Issue signed HMAC-SHA256 session token |
| `POST` | `/api/auctions` | Create a new timed auction |
| `GET` | `/api/auctions` | List auctions with current price and `version` |
| `POST` | `/api/auctions/{id}/bid` | Atomically place a bid (`Bearer` token + `idempotency_key`) |
| `WS` | `/ws/live` | Real-time bid broadcast stream |

---

## Quickstart & Testing
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
# Open http://127.0.0.1:8000

pytest -q
```

---

## Interview Talking Points
- *"I combined a pessimistic write lock (`BEGIN IMMEDIATE`) with an optimistic `version` check inside the same transaction, plus an idempotency replay table so network retries are 100% safe."*
- *"Our `pytest` suite fires concurrent bids via `ThreadPoolExecutor` to prove only one request wins (`[200, 400]`)."*
