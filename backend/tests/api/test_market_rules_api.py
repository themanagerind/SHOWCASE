"""Community Marketplace rules, owner decisions 2026-12-06 (SPEC 4.13): only customer accounts use it (a shop
owner's RETAILER account is separate), one photo per item, an item that goes leaves with its photo, and items are
deleted after 30 days (no renewal)."""
import uuid
from datetime import timedelta

from app.models import MarketListing, MarketPhoto
from app.services import market_service as ms
from tests.api.test_market_api import new_listing, search, seller, upload  # noqa: F401  (seller is a fixture)
from tests.api.test_retailer_api import SHOP
from tests.conftest import auth


def test_shop_account_cannot_use_the_marketplace(client, login):
    shop = auth(login("9876500101", account="RETAILER")["access_token"])
    client.post("/api/v1/retailers", json={**SHOP, "slug": "ravi-electronics"}, headers=shop)
    for r in (client.get("/api/v1/market/me", headers=shop), client.get("/api/v1/market/listings", headers=shop),
              client.post("/api/v1/market/listings", headers=shop, json={
                  "title": "Old fan", "price_paise": 100, "condition": "GOOD", "lat": 18.52, "lng": 73.85,
                  "photo_ids": [str(uuid.uuid4())]})):
        assert r.status_code == 403 and r.json()["error"] == "customer_account_only"


def test_shop_owner_sells_from_their_customer_account(client, seller, login):
    """Same phone, separate accounts: opening a shop does not touch the person's own marketplace items."""
    h = seller("9876500102")
    lid = new_listing(client, h).json()["id"]
    shop = auth(login("9876500102", account="RETAILER")["access_token"])
    assert client.post("/api/v1/retailers", json={**SHOP, "slug": "ravi-fans"}, headers=shop).status_code == 201
    buyer = seller("9876500103")
    assert [i["id"] for i in search(client, buyer)["items"]] == [lid]
    assert new_listing(client, h, title="Old chair").status_code == 201


def test_nightly_purge_only_touches_expired_items(client, seller, db, frozen):
    h = seller("9876500107")
    old_pic = upload(client, h)
    old = new_listing(client, h, title="Old desk", photos=[old_pic]).json()["id"]
    frozen.tick(timedelta(days=10))
    h = seller("9876500107")
    new_pic = upload(client, h)
    new = new_listing(client, h, title="New lamp", photos=[new_pic]).json()["id"]
    frozen.tick(timedelta(days=20))  # old: exactly 30 days, new: 20 days
    assert ms.purge_closed(db) == {"expired_deleted": 1}
    db.expire_all()
    assert db.get(MarketListing, uuid.UUID(old)) is None and db.get(MarketPhoto, uuid.UUID(old_pic)) is None
    assert db.get(MarketListing, uuid.UUID(new)) is not None and db.get(MarketPhoto, uuid.UUID(new_pic)) is not None
    h = seller("9876500107")
    assert [m["id"] for m in client.get("/api/v1/market/me/listings", headers=h).json()] == [new]
    assert ms.purge_closed(db) == {"expired_deleted": 0}  # safe to run again


def test_renew_endpoint_is_gone(client, seller):
    h = seller("9876500108")
    lid = new_listing(client, h).json()["id"]
    assert client.post(f"/api/v1/market/listings/{lid}/renew", headers=h).status_code in (404, 405)
