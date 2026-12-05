import base64
import hashlib
import hmac
import json
import sqlite3
import time
from typing import Any, Dict, List

SECRET_KEY = b"bidvelocity-dev-secret"


def init_db(db_path: str) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS auctions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                current_price REAL NOT NULL,
                highest_bidder TEXT,
                version INTEGER NOT NULL DEFAULT 1,
                ends_at REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'ACTIVE'
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS bids (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                auction_id TEXT NOT NULL,
                bidder TEXT NOT NULL,
                amount REAL NOT NULL,
                idempotency_key TEXT UNIQUE,
                created_at REAL NOT NULL
            )"""
        )
        conn.execute(
            """CREATE TABLE IF NOT EXISTS idempotency_cache (
                idem_key TEXT PRIMARY KEY,
                response_json TEXT NOT NULL
            )"""
        )


def create_token(username: str) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"sub": username, "iat": int(time.time())}).encode()).decode()
    sig = hmac.new(SECRET_KEY, payload.encode(), hashlib.sha256).hexdigest()[:24]
    return f"{payload}.{sig}"


def verify_token(token: str) -> str:
    try:
        payload, sig = token.split(".", 1)
        expected = hmac.new(SECRET_KEY, payload.encode(), hashlib.sha256).hexdigest()[:24]
        if not hmac.compare_digest(sig, expected):
            raise ValueError("Invalid signature")
        return json.loads(base64.urlsafe_b64decode(payload.encode()).decode())["sub"]
    except Exception as e:
        raise ValueError(f"Unauthorized: {e}")


def place_bid_atomic(db_path: str, auction_id: str, bidder: str, amount: float, idempotency_key: str) -> Dict[str, Any]:
    conn = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")  # Pessimistic write lock
        cached = conn.execute("SELECT response_json FROM idempotency_cache WHERE idem_key = ?", (idempotency_key,)).fetchone()
        if cached:
            conn.execute("COMMIT")
            res = json.loads(cached[0])
            res["idempotent_replay"] = True
            return res

        row = conn.execute(
            "SELECT current_price, highest_bidder, version, ends_at, status FROM auctions WHERE id = ?",
            (auction_id,),
        ).fetchone()
        if not row:
            conn.execute("ROLLBACK")
            raise KeyError("Auction not found")
        cur_price, _, ver, ends_at, status = row
        now = time.time()
        if status != "ACTIVE" or now > ends_at:
            conn.execute("ROLLBACK")
            raise ValueError("Auction is closed")
        if amount <= cur_price:
            conn.execute("ROLLBACK")
            raise ValueError(f"Bid must exceed current price ({cur_price})")

        # Anti-sniping: extend auction by 10s if bid arrives in final 10s
        new_ends_at = ends_at + 10.0 if (ends_at - now) <= 10.0 else ends_at

        # Optimistic version guard
        cur = conn.execute(
            "UPDATE auctions SET current_price = ?, highest_bidder = ?, version = version + 1, ends_at = ? WHERE id = ? AND version = ?",
            (amount, bidder, new_ends_at, auction_id, ver),
        )
        if cur.rowcount != 1:
            conn.execute("ROLLBACK")
            raise RuntimeError("Optimistic concurrency conflict")

        conn.execute(
            "INSERT INTO bids (auction_id, bidder, amount, idempotency_key, created_at) VALUES (?,?,?,?,?)",
            (auction_id, bidder, amount, idempotency_key, now),
        )
        resp = {
            "auction_id": auction_id,
            "bidder": bidder,
            "amount": amount,
            "version": ver + 1,
            "ends_at": new_ends_at,
            "extended": new_ends_at > ends_at,
            "idempotent_replay": False,
        }
        conn.execute(
            "INSERT INTO idempotency_cache (idem_key, response_json) VALUES (?,?)",
            (idempotency_key, json.dumps(resp)),
        )
        conn.execute("COMMIT")
        return resp
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()
