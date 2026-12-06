"""Retailer photo upload and the plan's photo limit (SPEC 4.2a, owner decision 2026-12-06)."""
import io
import uuid

from PIL import Image
from sqlalchemy import select

from app.models import Plan, Retailer, ShopPhoto, Subscription
from tests.api.test_market_api import gps_exif, jpeg
from tests.api.test_retailer_api import SHOP, create_shop
from tests.api.test_subscription_api import make_admin_token
from tests.conftest import auth
from tests.factories import product_data

ME = "/api/v1/retailers/me"


def upload(client, token, body=None):
    return client.post(f"{ME}/photos", content=body if body is not None else jpeg(),
                       headers={**auth(token), "Content-Type": "image/jpeg"})


def urls(client, token, n):
    return [upload(client, token).json()["url"] for _ in range(n)]


def test_upload_is_reencoded_without_exif_and_served(client, login, db):
    token, _ = create_shop(client, login, db=db)
    r = upload(client, token, jpeg(size=(3000, 1000), exif=gps_exif()))
    assert r.status_code == 201 and r.json()["url"] == f"/api/v1/retailers/media/{r.json()['id']}.jpg"
    img = client.get(r.json()["url"])
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    pic = Image.open(io.BytesIO(img.content))
    assert max(pic.size) == 1600 and not pic.getexif()  # shrunk, GPS / phone model gone
    assert upload(client, token, b"%PDF-1.4 not a photo").json()["error"] == "photo_invalid"
    assert client.get(f"/api/v1/retailers/media/{uuid.uuid4()}.jpg").status_code == 404


def test_upload_needs_a_retailer(client, login):
    customer = login("9123456789")["access_token"]
    assert upload(client, customer).status_code in (403, 404)
    assert client.post(f"{ME}/photos", content=jpeg()).status_code == 401


def test_photo_limit_follows_the_plan(client, login, db):
    token, _ = create_shop(client, login, db=db, plan="BASIC")
    assert client.get(ME, headers=auth(token)).json()["max_photos"] == 2
    two, three = urls(client, token, 2), urls(client, token, 3)
    ok = client.post(f"{ME}/products", json=product_data(photos=two), headers=auth(token))
    assert ok.status_code == 201, ok.text
    r = client.post(f"{ME}/products", json=product_data(photos=three), headers=auth(token))
    assert r.json()["error"] == "photo_limit"
    r = client.patch(f"{ME}/products/{ok.json()['id']}", json={"photos": three}, headers=auth(token))
    assert r.json()["error"] == "photo_limit"
    assert client.patch(ME, json={"photos": three}, headers=auth(token)).json()["error"] == "photo_limit"
    assert client.patch(ME, json={"photos": two}, headers=auth(token)).status_code == 200
    assert client.patch(ME, json={"photos": [two[0], two[0]]}, headers=auth(token)).json()["error"] == "photo_duplicate"


def test_premium_gets_more_and_admin_can_change_the_limit(client, login, db):
    token, _ = create_shop(client, login, db=db, plan="PREMIUM")
    eight = urls(client, token, 8)
    assert client.patch(ME, json={"photos": eight}, headers=auth(token)).status_code == 200
    sa = make_admin_token(db, login, "9000000001", "SUPER_ADMIN")
    for bad in (0, 11, "5", True):
        r = client.patch("/api/v1/admin/plans/PREMIUM/features", json={"max_photos": bad}, headers=auth(sa))
        assert r.json()["error"] == "invalid_features", bad
    r = client.patch("/api/v1/admin/plans/PREMIUM/features", json={"max_photos": 3}, headers=auth(sa))
    assert r.status_code == 200 and r.json()["max_photos"] == 3
    assert client.get(ME, headers=auth(token)).json()["max_photos"] == 3
    # Nothing is deleted, but customers now see only the first 3 (same rule as products after a downgrade).
    assert client.get(f"/api/v1/retailers/{SHOP['slug']}").json()["shop"]["photos"] == eight[:3]
    assert len(client.get(ME, headers=auth(token)).json()["photos"]) == 8


def test_downgrade_shows_fewer_product_photos(client, login, db):
    token, _ = create_shop(client, login, db=db, plan="PRO")
    four = urls(client, token, 4)
    assert client.post(f"{ME}/products", json=product_data(photos=four), headers=auth(token)).status_code == 201
    shop = db.scalar(select(Retailer).where(Retailer.slug == SHOP["slug"]))
    sub = db.scalar(select(Subscription).where(Subscription.retailer_id == shop.id))
    sub.plan_id = db.scalar(select(Plan.id).where(Plan.code == "BASIC"))
    db.flush()
    page = client.get(f"/api/v1/retailers/{SHOP['slug']}").json()
    assert page["products"][0]["photos"] == four[:2]


def test_cannot_use_another_shops_photo(client, login, db):
    mine, _ = create_shop(client, login, db=db)
    other, _ = create_shop(client, login, "9123400000", db=db, slug="other-shop")
    theirs = upload(client, other).json()["url"]
    assert client.patch(ME, json={"photos": [theirs]}, headers=auth(mine)).json()["error"] == "photo_not_yours"
    r = client.post(f"{ME}/products", json=product_data(photos=[theirs]), headers=auth(mine))
    assert r.json()["error"] == "photo_not_yours"
    assert db.scalar(select(ShopPhoto.retailer_id).where(ShopPhoto.id == uuid.UUID(theirs[-40:-4]))) is not None
    # Links that only look like ours are refused by the schema.
    bad = "/api/v1/retailers/media/../../x.jpg"
    assert client.patch(ME, json={"photos": [bad]}, headers=auth(mine)).status_code == 422


def test_unused_uploads_are_deleted_after_a_day(client, login, db, frozen):
    """Audit P7-01: uploads never used by the shop or a product do not pile up; used ones and fresh ones stay."""
    from datetime import timedelta

    from sqlalchemy import update

    from app.core import clock
    from app.services import shop_photo_service

    token, _ = create_shop(client, login, db=db, plan="PRO")
    shop_pic, product_pic, hidden_pic, unused, fresh = urls(client, token, 5)
    assert client.patch(ME, json={"photos": [shop_pic]}, headers=auth(token)).status_code == 200
    client.post(f"{ME}/products", json=product_data(1, photos=[product_pic]), headers=auth(token))
    hidden = client.post(f"{ME}/products", json=product_data(2, photos=[hidden_pic]), headers=auth(token)).json()
    client.patch(f"{ME}/products/{hidden['id']}", json={"is_active": False}, headers=auth(token))
    pid = lambda u: uuid.UUID(u.rsplit("/", 1)[1][:-4])  # noqa: E731
    old = [pid(u) for u in (shop_pic, product_pic, hidden_pic, unused)]
    db.execute(update(ShopPhoto).where(ShopPhoto.id.in_(old)).values(created_at=clock.now() - timedelta(days=2)))
    db.execute(update(ShopPhoto).where(ShopPhoto.id == pid(fresh)).values(created_at=clock.now()))
    db.commit()
    assert shop_photo_service.delete_orphans(db) == 1
    left = set(db.scalars(select(ShopPhoto.id)))
    assert pid(unused) not in left and {*old[:3], pid(fresh)} <= left
    assert client.get(unused).status_code == 404 and client.get(shop_pic).status_code == 200
