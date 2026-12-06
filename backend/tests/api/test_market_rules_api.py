"""Community Marketplace rules, owner decisions 2026-12-06 (SPEC 4.13): only users without a Showcase shop sell,
one photo per item, an item that goes leaves with its photo, and items are deleted after 30 days (no renewal)."""
import uuid
from datetime import timedelta

from app.models import MarketListing, MarketPhoto
from app.services import market_service as ms
from tests.api.test_market_api import new_listing, search, seller, upload  # noqa: F401  (seller is a fixture)
from tests.api.test_retailer_api import SHOP


def open_shop(client, h, slug="ravi-electronics"):
    r = client.post("/api/v1/retailers", json={**SHOP, "slug": slug}, headers=h)
    assert r.status_code == 201, r.text


def test_shop_owner_cannot_sell(client, seller):
    h = seller("9876500101")
    open_shop(client, h)
    assert client.get("/api/v1/market/me", headers=h).json()["is_shop_owner"] is True
    r = new_listing(client, h)
    assert r.status_code == 400 and r.json()["error"] == "shop_owner_cannot_sell"


def test_shop_owner_can_still_browse_and_open_whatsapp(client, seller):
    sell, owner = seller("9876500102"), seller("9876500103")
    lid = new_listing(client, sell).json()["id"]
    open_shop(client, owner)
    assert [i["id"] for i in search(client, owner)["items"]] == [lid]
    r = client.post(f"/api/v1/market/listings/{lid}/whatsapp", headers=owner)
    assert r.status_code == 200 and r.json()["number"] == "919876500102"


def test_user_without_shop_is_not_a_shop_owner(client, seller):
    h = seller("9876500104")
    assert client.get("/api/v1/market/me", headers=h).json()["is_shop_owner"] is False
    assert new_listing(client, h).status_code == 201


def test_opening_a_shop_removes_items_with_photos_and_keeps_sold_count(client, seller, db):
    h, buyer = seller("9876500105"), seller("9876500106")
    live_pic, sold_pic = upload(client, h), upload(client, h)
    live = new_listing(client, h, title="Old chair", photos=[live_pic]).json()["id"]
    sold = new_listing(client, h, title="Old fan", photos=[sold_pic]).json()["id"]
    client.post(f"/api/v1/market/listings/{sold}/sold", headers=h)
    me = client.get("/api/v1/market/me", headers=h).json()
    open_shop(client, h)
    assert search(client, buyer)["items"] == []
    assert client.get(f"/api/v1/market/listings/{live}", headers=buyer).status_code == 404
    db.expire_all()
    assert db.get(MarketListing, uuid.UUID(live)) is None
    assert db.get(MarketPhoto, uuid.UUID(live_pic)) is None and db.get(MarketPhoto, uuid.UUID(sold_pic)) is None
    prof = client.get(f"/api/v1/market/users/{me['customer_id']}", headers=buyer).json()
    assert prof["sold_count"] == 1 and prof["listings"] == []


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
