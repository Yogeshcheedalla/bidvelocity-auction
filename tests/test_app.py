import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient

_db = os.path.join(tempfile.gettempdir(), "test_bidvelocity.db")
if os.path.exists(_db):
    os.remove(_db)
os.environ["BIDVELOCITY_DB"] = _db
from app.main import app  # noqa: E402

client = TestClient(app)


def test_idempotency_and_concurrent_bids():
    tk1 = client.post("/api/auth/token", json={"username": "alice"}).json()["token"]
    tk2 = client.post("/api/auth/token", json={"username": "bob"}).json()["token"]
    auc = client.post("/api/auctions", json={"title": "GPU Rig", "starting_price": 500, "duration_s": 8}).json()

    # Idempotent retry test
    b1 = client.post(f"/api/auctions/{auc['id']}/bid", headers={"Authorization": f"Bearer {tk1}"}, json={"amount": 550, "idempotency_key": "k1"})
    b2 = client.post(f"/api/auctions/{auc['id']}/bid", headers={"Authorization": f"Bearer {tk1}"}, json={"amount": 550, "idempotency_key": "k1"})
    assert b1.status_code == 200
    assert b2.status_code == 200
    assert b2.json()["idempotent_replay"] is True
    assert b1.json()["extended"] is True  # Anti-sniping window triggered

    # Concurrent equal-amount bids: only ONE can succeed
    def try_bid(tok, key):
        return client.post(f"/api/auctions/{auc['id']}/bid", headers={"Authorization": f"Bearer {tok}"}, json={"amount": 600, "idempotency_key": key}).status_code

    with ThreadPoolExecutor(max_workers=2) as ex:
        codes = list(ex.map(lambda p: try_bid(*p), [(tk1, "c1"), (tk2, "c2")]))
    assert sorted(codes) == [400, 200]
