# BidVelocity — Real-Time Auction Platform

Real-time auction engine with pessimistic write locking, optimistic version guards, idempotency keys, HMAC auth tokens, and WebSocket broadcasts.

## Core Features
1. Auction creation & live catalog API
2. Pessimistic (`BEGIN IMMEDIATE`) + optimistic (`version`) atomic bidding
3. Idempotent retry cache (`idempotency_key`)
4. Signed HMAC session token authentication
5. WebSocket `/ws/live` broadcast + dark-mode UI

## Standout Features (Interviewer Differentiators)
1. **Dual Concurrency Guard**: Prevents double-awards under concurrent bids using both pessimistic write locks and optimistic version checks.
2. **Idempotent Retry Replay**: Safely replays identical `idempotency_key` requests without duplicate charges.
3. **Anti-Sniping Auto-Extend**: Automatically extends auction deadlines by 10s when bids arrive in the final 10 seconds.

## Quickstart
```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
pytest -q
```
