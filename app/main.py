import os
import sqlite3
import time
import uuid
from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List

from .engine import create_token, init_db, place_bid_atomic, verify_token

DB_PATH = os.environ.get("BIDVELOCITY_DB", os.path.join(os.path.dirname(os.path.dirname(__file__)), "bidvelocity.db"))
FRONTEND_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "index.html")

app = FastAPI(title="BidVelocity — Real-Time Auction Platform", version="1.0.0")
init_db(DB_PATH)
ws_clients: List[WebSocket] = []


class AuthIn(BaseModel):
    username: str


class AuctionIn(BaseModel):
    title: str
    starting_price: float
    duration_s: int = 300


class BidIn(BaseModel):
    amount: float
    idempotency_key: str


@app.get("/")
def home():
    return FileResponse(FRONTEND_PATH)


@app.post("/api/auth/token")
def issue_token(req: AuthIn):
    return {"token": create_token(req.username), "username": req.username}


@app.post("/api/auctions")
def create_auction(req: AuctionIn):
    aid = "auc_" + uuid.uuid4().hex[:8]
    ends_at = time.time() + req.duration_s
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO auctions (id, title, current_price, highest_bidder, version, ends_at, status) VALUES (?,?,?,?,1,?, 'ACTIVE')",
            (aid, req.title, req.starting_price, None, ends_at),
        )
    return {"id": aid, "title": req.title, "current_price": req.starting_price, "ends_at": ends_at}


@app.get("/api/auctions")
def list_auctions():
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("SELECT id, title, current_price, highest_bidder, version, ends_at, status FROM auctions").fetchall()
    return {
        "auctions": [
            {"id": r[0], "title": r[1], "current_price": r[2], "highest_bidder": r[3], "version": r[4], "ends_at": r[5], "status": r[6]}
            for r in rows
        ]
    }


@app.post("/api/auctions/{auction_id}/bid")
async def bid(auction_id: str, req: BidIn, authorization: str = Header(default="")):
    token = authorization.replace("Bearer ", "").strip()
    try:
        bidder = verify_token(token)
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    try:
        res = place_bid_atomic(DB_PATH, auction_id, bidder, req.amount, req.idempotency_key)
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=409, detail=str(e))

    for ws in list(ws_clients):
        try:
            await ws.send_json(res)
        except Exception:
            ws_clients.remove(ws)
    return res


@app.websocket("/ws/live")
async def ws_live(ws: WebSocket):
    await ws.accept()
    ws_clients.append(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        if ws in ws_clients:
            ws_clients.remove(ws)
