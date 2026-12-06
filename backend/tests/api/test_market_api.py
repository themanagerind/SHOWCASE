"""Community Marketplace step 9a (SPEC 4.13): listing limits, expiry, radius, privacy, photos."""
import io
import json
import threading
import uuid
from datetime import timedelta

import pytest
from PIL import Image
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core import clock
from app.models import MarketListing, MarketPhoto
from app.services import market_service as ms
from tests.conftest import auth

# Pune area: B is ~3 km from A, C is ~25 km, FAR is ~40 km.
A = (18.5204, 73.8567)
B = (18.5474, 73.8567)
C = (18.7454, 73.8567)
FAR = (18.8800, 73.8567)


def jpeg(color=(200, 30, 30), size=(64, 48), exif: bytes | None = None, fmt="JPEG") -> bytes:
    img = Image.new("RGB", size, color)
    out = io.BytesIO()
    kw = {"exif": exif} if exif else {}
    img.save(out, format=fmt, **kw)
    return out.getvalue()


def gps_exif() -> bytes:
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # Make
    exif[0x8825] = {1: "N", 2: (18.0, 31.0, 13.0)}  # GPSInfo
    return exif.tobytes()


@pytest.fixture
def seller(client, login):
    def _make(phone: str, name: str | None = "Ravi Verma", city: str = "Pune", society: str | None = None) -> dict:
        tok = login(phone)["access_token"]
        body = {"city": city, "pincode": "411001"}
        if name:
            body["name"] = name
        if society:
            body["society_name"] = society
        r = client.patch("/api/v1/customers/me", json=body, headers=auth(tok))
        assert r.status_code == 200, r.text
        return auth(tok)
    return _make


def upload(client, h, data: bytes | None = None, purpose="LISTING") -> str:
    r = client.post(f"/api/v1/market/photos?purpose={purpose}", content=data or jpeg(),
                    headers={**h, "Content-Type": "image/jpeg"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def new_listing(client, h, at=A, price=50_000, title="Study table", category="furniture", photos=None, **kw):
    body = {"title": title, "category": category, "price_paise": price, "condition": "GOOD",
            "lat": at[0], "lng": at[1], "locality": "Shivajinagar",
            "photo_ids": photos or [upload(client, h)], **kw}
    return client.post("/api/v1/market/listings", json=body, headers=h)


def search(client, h, at=A, **params):
    q = {"lat": at[0], "lng": at[1], **params} if at else params
    r = client.get("/api/v1/market/listings", params=q, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


# ---------- listing rules ----------

def test_create_and_view_listing_hides_exact_location_and_contact(client, seller):
    h = seller("9876500001")
    r = new_listing(client, h, description="Solid wood")
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["status"] == "ACTIVE" and data["is_mine"] and data["price_paise"] == 50_000
    assert data["seller"]["name"] == "Ravi Verma"
    buyer = seller("9876500002", name="Asha")
    seen = client.get(f"/api/v1/market/listings/{data['id']}", params={"lat": B[0], "lng": B[1]}, headers=buyer).json()
    assert seen["distance_km"] == 3 and not seen["is_mine"]
    blob = json.dumps(seen)
    for secret in ("9876500001", "411001", "lat", "lng", "location", "phone", "flat", "floor"):
        assert secret not in blob, secret


def test_location_stored_rounded(client, seller, db):
    h = seller("9876500003")
    lid = new_listing(client, h, at=(18.520449, 73.856744)).json()["id"]
    wkt = db.scalar(text("SELECT ST_AsText(location::geometry) FROM market_listings WHERE id = :i"), {"i": lid})
    assert wkt == "POINT(73.857 18.52)"


def test_name_required_before_listing(client, seller):
    h = seller("9876500004", name=None)
    r = new_listing(client, h)
    assert r.status_code == 400 and r.json()["error"] == "name_required"


def test_free_item_and_price_bounds(client, seller):
    h = seller("9876500005")
    assert new_listing(client, h, price=0).status_code == 201
    assert new_listing(client, h, price=-1).status_code == 422
    assert new_listing(client, h, price=10**10 + 1).status_code == 422
    assert new_listing(client, h, category="weapons").status_code == 422
    assert new_listing(client, h, category="vehicles").status_code == 201


def test_five_active_listing_limit_no_renewal(client, seller, frozen):
    """Owner decision 2026-12-06: 5 live items at a time; after 30 days items go and must be listed again."""
    h = seller("9876500006")
    ids = [new_listing(client, h, title=f"Item {i}").json()["id"] for i in range(5)]
    r = new_listing(client, h, title="Sixth")
    assert r.status_code == 409 and r.json()["error"] == "listing_limit"
    # selling one frees a slot
    assert client.post(f"/api/v1/market/listings/{ids[0]}/sold", headers=h).status_code == 204
    assert new_listing(client, h, title="Sixth").status_code == 201
    # after 30 days all expire: gone from "My listings" too, no renew, the seller lists again
    frozen.tick(timedelta(days=30, seconds=1))
    h = seller("9876500006")  # fresh login: the old tokens expired meanwhile
    assert client.get("/api/v1/market/me/listings", headers=h).json() == []
    assert client.post(f"/api/v1/market/listings/{ids[1]}/renew", headers=h).status_code == 404
    for i in range(5):
        assert new_listing(client, h, title=f"Fresh {i}").status_code == 201
    assert client.get("/api/v1/market/me", headers=h).json()["active_count"] == 5

def test_expiry_boundary_is_exactly_30_days(client, seller, frozen, db):
    h, buyer = seller("9876500007"), seller("9876500008")
    pid = upload(client, h)
    lid = new_listing(client, h, photos=[pid]).json()["id"]
    frozen.tick(timedelta(days=30) - timedelta(seconds=1))
    h, buyer = seller("9876500007"), seller("9876500008")  # fresh logins
    assert [i["id"] for i in search(client, buyer)["items"]] == [lid]
    assert ms.purge_closed(db) == {"expired_deleted": 0}
    frozen.tick(timedelta(seconds=1))
    assert search(client, buyer)["items"] == []
    for who in (buyer, h):  # nobody, the seller included, can open an expired item
        assert client.get(f"/api/v1/market/listings/{lid}", headers=who).status_code == 404
    assert client.get(f"/api/v1/market/media/{pid}.jpg").status_code == 404
    assert client.patch(f"/api/v1/market/listings/{lid}", json={"price_paise": 1}, headers=h).status_code == 400
    # the nightly job deletes the item and its photo
    assert ms.purge_closed(db) == {"expired_deleted": 1}
    db.expire_all()
    assert db.get(MarketListing, uuid.UUID(lid)) is None and db.get(MarketPhoto, uuid.UUID(pid)) is None

def test_limit_holds_under_concurrent_creates(engine, client, seller, db):
    """The customer row lock serialises the count; real separate connections, committed data."""
    from app.models import Customer, User
    with Session(engine) as s:
        user = User(phone=f"+9198{uuid.uuid4().int % 10**8:08d}", name="Race")
        s.add(user)
        s.flush()
        s.add(Customer(user_id=user.id, city="pune"))
        photos = []
        for _ in range(8):
            p = MarketPhoto(owner_user_id=user.id, purpose="LISTING", data=b"x", width=1, height=1, size_bytes=1)
            s.add(p)
            photos.append(p)
        s.commit()
        uid, pids = user.id, [p.id for p in photos]
    results = []

    def make(pid):
        with Session(engine) as s:
            u = s.get(User, uid)
            try:
                ms.create_listing(s, u, {"title": "Race item", "category": "other", "price_paise": 1,
                                         "condition": "GOOD", "lat": A[0], "lng": A[1], "photo_ids": [pid]})
                results.append("ok")
            except Exception as e:  # noqa: BLE001
                results.append(getattr(e, "code", repr(e)))

    threads = [threading.Thread(target=make, args=(p,)) for p in pids]
    try:
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert results.count("ok") == 5 and results.count("listing_limit") == 3, results
    finally:
        with Session(engine) as s:
            s.execute(text("DELETE FROM market_photos WHERE owner_user_id = :u"), {"u": uid})
            s.execute(text("DELETE FROM market_listings WHERE seller_customer_id IN "
                           "(SELECT id FROM customers WHERE user_id = :u)"), {"u": uid})
            s.execute(text("DELETE FROM customers WHERE user_id = :u"), {"u": uid})
            s.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})
            s.commit()


def test_only_owner_can_change_listing(client, seller):
    h, other = seller("9876500009"), seller("9876500010")
    lid = new_listing(client, h).json()["id"]
    for path in ("sold", "remove"):
        assert client.post(f"/api/v1/market/listings/{lid}/{path}", headers=other).status_code == 404
    assert client.patch(f"/api/v1/market/listings/{lid}", json={"price_paise": 1}, headers=other).status_code == 404
    r = client.patch(f"/api/v1/market/listings/{lid}", json={"price_paise": 40_000, "title": "Table"}, headers=h)
    assert r.status_code == 200 and r.json()["price_paise"] == 40_000


def test_sold_and_removed_leave_with_their_photo(client, seller, db):
    """Owner decision 2026-12-06: an item that goes, goes with its photo; a sold item keeps only a bare record
    for the profile's "items sold" count."""
    h, buyer = seller("9876500011"), seller("9876500012")
    sold_pic, gone_pic = upload(client, h), upload(client, h)
    sold = new_listing(client, h, title="Sold one", photos=[sold_pic]).json()["id"]
    gone = new_listing(client, h, title="Gone one", photos=[gone_pic]).json()["id"]
    assert client.post(f"/api/v1/market/listings/{sold}/sold", headers=h).status_code == 204
    assert client.post(f"/api/v1/market/listings/{gone}/remove", headers=h).status_code == 204
    assert client.post(f"/api/v1/market/listings/{sold}/sold", headers=h).status_code == 400  # already closed
    assert search(client, buyer)["items"] == []
    for lid in (sold, gone):
        for who in (buyer, h):
            assert client.get(f"/api/v1/market/listings/{lid}", headers=who).status_code == 404
    assert client.get("/api/v1/market/me/listings", headers=h).json() == []
    db.expire_all()
    assert db.get(MarketPhoto, uuid.UUID(sold_pic)) is None and db.get(MarketPhoto, uuid.UUID(gone_pic)) is None
    assert db.get(MarketListing, uuid.UUID(gone)) is None
    assert db.get(MarketListing, uuid.UUID(sold)).status.value == "SOLD"
    prof = client.get(f"/api/v1/market/users/{client.get('/api/v1/market/me', headers=h).json()['customer_id']}",
                      headers=buyer).json()
    assert prof["sold_count"] == 1 and prof["listings"] == []


# ---------- search ----------

def test_radius_choice_and_30km_maximum(client, seller):
    h, buyer = seller("9876500013"), seller("9876500014")
    near = new_listing(client, h, at=B, title="Near").json()["id"]
    mid = new_listing(client, h, at=C, title="Mid").json()["id"]
    new_listing(client, h, at=FAR, title="Far")
    assert [i["id"] for i in search(client, buyer, radius_km=2)["items"]] == []
    assert [i["id"] for i in search(client, buyer, radius_km=5)["items"]] == [near]
    assert {i["id"] for i in search(client, buyer, radius_km=30)["items"]} == {near, mid}
    for bad in (31, 50, 100, 0, 3):
        r = client.get("/api/v1/market/listings", params={"lat": A[0], "lng": A[1], "radius_km": bad}, headers=buyer)
        assert r.status_code == 400 and r.json()["error"] == "validation_error"
    assert search(client, buyer)["mode"] == "radius"  # default 10 km
    assert [i["id"] for i in search(client, buyer)["items"]] == [near]


def test_without_location_falls_back_to_profile_city(client, seller):
    h, buyer, other_city = seller("9876500015"), seller("9876500016"), seller("9876500017", city="Mumbai")
    lid = new_listing(client, h).json()["id"]
    res = search(client, buyer, at=None)
    assert res["mode"] == "city" and [i["id"] for i in res["items"]] == [lid]
    assert res["items"][0]["distance_km"] is None
    assert search(client, other_city, at=None)["items"] == []


def test_own_listings_excluded_and_filters(client, seller):
    h, buyer = seller("9876500018", society="Green Park"), seller("9876500019", society="green park")
    other = seller("9876500020")
    free = new_listing(client, h, price=0, title="Free books", category="books").json()["id"]
    cycle = new_listing(client, h, price=300_000, title="Kids cycle 100% ok", category="bicycles").json()["id"]
    sofa = new_listing(client, other, price=900_000, title="Sofa").json()["id"]
    assert search(client, h)["items"] and all(i["id"] == sofa for i in search(client, h)["items"])
    assert [i["id"] for i in search(client, buyer, category="books")["items"]] == [free]
    assert [i["id"] for i in search(client, buyer, q="CYCLE")["items"]] == [cycle]
    assert [i["id"] for i in search(client, buyer, q="100%")["items"]] == [cycle]
    assert search(client, buyer, q="_")["items"] == []
    assert [i["id"] for i in search(client, buyer, sort="price_low")["items"]] == [free, cycle, sofa]
    assert [i["id"] for i in search(client, buyer, sort="price_high")["items"]] == [sofa, cycle, free]
    assert {i["id"] for i in search(client, buyer, society_only=True)["items"]} == {free, cycle}
    assert [i["id"] for i in search(client, buyer, max_price_paise=0)["items"]] == [free]


def test_marketplace_needs_login(client):
    assert client.get("/api/v1/market/listings").status_code == 401
    assert client.post("/api/v1/market/photos", content=jpeg()).status_code == 401


# ---------- photos ----------

def test_photo_reencoded_without_exif(db, client, seller):
    h = seller("9876500021")
    raw = jpeg(exif=gps_exif(), size=(3000, 2000))
    assert b"PhoneMaker" in raw
    pid = upload(client, h, raw)
    stored = db.scalar(select(MarketPhoto).where(MarketPhoto.id == uuid.UUID(pid)))
    assert b"PhoneMaker" not in stored.data
    with Image.open(io.BytesIO(stored.data)) as img:
        assert img.format == "JPEG" and max(img.size) == 1600 and not img.getexif()


def test_png_and_webp_accepted_other_files_refused(client, seller):
    h = seller("9876500022")
    upload(client, h, jpeg(fmt="PNG"))
    upload(client, h, jpeg(fmt="WEBP"))
    for bad in (b"not an image", jpeg(fmt="GIF"), b"", b"<svg xmlns='http://www.w3.org/2000/svg'/>"):
        r = client.post("/api/v1/market/photos", content=bad, headers=h)
        assert r.status_code == 400 and r.json()["error"] == "photo_invalid"


def test_photo_over_1mb_refused(client, seller):
    h = seller("9876500023")
    r = client.post("/api/v1/market/photos", content=b"\xff" * 1_000_001, headers=h)
    assert r.status_code == 413


def test_photo_ownership_and_media_visibility(client, seller, db):
    h, other = seller("9876500024"), seller("9876500025")
    theirs = upload(client, other)
    r = new_listing(client, h, photos=[theirs])
    assert r.status_code == 400 and r.json()["error"] == "photo_invalid"
    mine = upload(client, h)
    assert client.get(f"/api/v1/market/media/{mine}.jpg").status_code == 404  # not attached yet
    lid = new_listing(client, h, photos=[mine]).json()["id"]
    r = client.get(f"/api/v1/market/media/{mine}.jpg")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    # a photo already on one listing cannot be reused on another
    assert new_listing(client, h, photos=[mine]).status_code == 400
    # replacing photos deletes the dropped one
    second = upload(client, h)
    client.patch(f"/api/v1/market/listings/{lid}", json={"photo_ids": [second]}, headers=h)
    assert db.get(MarketPhoto, uuid.UUID(mine)) is None
    client.post(f"/api/v1/market/listings/{lid}/remove", headers=h)
    assert client.get(f"/api/v1/market/media/{second}.jpg").status_code == 404


def test_exactly_one_photo_per_item(client, seller):
    """Owner decision 2026-12-06: one photo per item, required."""
    h = seller("9876500026")
    two = [upload(client, h) for _ in range(2)]
    assert new_listing(client, h, photos=two).status_code == 422
    r = client.post("/api/v1/market/listings", headers=h, json={
        "title": "No photo", "price_paise": 100, "condition": "GOOD", "lat": A[0], "lng": A[1], "photo_ids": []})
    assert r.status_code == 422
    lid = new_listing(client, h, photos=[two[0]]).json()["id"]
    assert client.patch(f"/api/v1/market/listings/{lid}", json={"photo_ids": two}, headers=h).status_code == 422
    r = client.get(f"/api/v1/market/listings/{lid}", headers=h).json()
    assert len(r["photo_urls"]) == 1

def test_avatar_and_public_profile(client, seller):
    h, viewer = seller("9876500027", name="Meena Shah"), seller("9876500028")
    listing_photo = upload(client, h)
    r = client.put("/api/v1/market/me/avatar", json={"photo_id": listing_photo}, headers=h)
    assert r.status_code == 400  # a listing upload cannot become the avatar
    avatar = upload(client, h, purpose="AVATAR")
    me = client.put("/api/v1/market/me/avatar", json={"photo_id": avatar}, headers=h).json()
    assert me["photo_url"].endswith(f"{avatar}.jpg")
    assert client.get(f"/api/v1/market/media/{avatar}.jpg").status_code == 200
    lid = new_listing(client, h).json()["id"]
    prof = client.get(f"/api/v1/market/users/{me['customer_id']}", headers=viewer)
    assert prof.status_code == 200
    data = prof.json()
    assert data["name"] == "Meena Shah" and data["city"] == "pune" and [l["id"] for l in data["listings"]] == [lid]
    assert "9876500027" not in prof.text and "411001" not in prof.text
    client.put("/api/v1/market/me/avatar", json={"photo_id": None}, headers=h)
    assert client.get(f"/api/v1/market/media/{avatar}.jpg").status_code == 404


def test_orphan_photos_deleted_after_a_day(client, seller, db, frozen):
    h = seller("9876500029")
    orphan = upload(client, h)
    used = upload(client, h)
    new_listing(client, h, photos=[used])
    frozen.tick(timedelta(hours=23))
    assert ms.delete_orphan_photos(db) == 0
    frozen.tick(timedelta(hours=2))
    assert ms.delete_orphan_photos(db) == 1
    assert db.get(MarketPhoto, uuid.UUID(orphan)) is None and db.get(MarketPhoto, uuid.UUID(used)) is not None


def test_rounded_km():
    assert ms.rounded_km(None) is None
    assert ms.rounded_km(999) == 0
    assert ms.rounded_km(1499) == 1
    assert ms.rounded_km(2600) == 3


def test_listing_expiry_uses_app_clock(db, client, seller, frozen):
    h = seller("9876500030")
    lid = new_listing(client, h).json()["id"]
    listing = db.get(MarketListing, uuid.UUID(lid))
    assert listing.expires_at == clock.now() + timedelta(days=30)
