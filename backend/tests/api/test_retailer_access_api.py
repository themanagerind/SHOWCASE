"""One login for everyone; only the SUPER_ADMIN makes a user a retailer and switches a shop's Go live on or off
(owner decisions 2026-12-06)."""
import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core import clock
from app.models import Booking, Customer, Product, Retailer, User
from app.models.enums import AccountType, BookingStatus
from app.models.subscription import SubscriptionAuditLog
from tests.api.test_retailer_api import SHOP
from tests.api.test_subscription_api import make_admin_token
from tests.conftest import auth, set_setting
from tests.factories import make_retailer


def _customer_id(db, phone="+919000000555") -> str:
    return str(db.scalar(select(Customer.id).join(User, User.id == Customer.user_id).where(
        User.phone == phone, User.account_type == AccountType.CUSTOMER)))


def test_everyone_signs_up_as_a_user_and_cannot_open_a_shop(client, sms, db):
    client.post("/api/v1/auth/otp/request", json={"phone": "9000000555"})
    r = client.post("/api/v1/auth/otp/verify",  # an older app asking for the shop-owner account
                    json={"phone": "9000000555", "code": sms.last_code("+919000000555"), "account_type": "RETAILER"})
    me = r.json()
    assert me["user"]["account_type"] == "CUSTOMER" and me["user"]["roles"] == ["customer"]
    assert db.scalar(select(User).where(User.phone == "+919000000555", User.account_type == AccountType.RETAILER)) is None
    r = client.post("/api/v1/retailers", json=SHOP, headers=auth(me["access_token"]))
    assert r.status_code == 403 and r.json()["error"] == "retailer_account_only"


def test_super_admin_makes_a_user_a_retailer_who_then_lands_on_the_shop(client, login, db):
    set_setting(db, "trial", {"enabled": True, "duration_value": 30, "duration_unit": "days", "plan_code": "PRO"})
    user = login("9000000555")
    cid = _customer_id(db)
    support = make_admin_token(db, login, "9000000002", "SUPPORT")
    sa = make_admin_token(db, login, "9000000001", "SUPER_ADMIN")

    assert client.post(f"/api/v1/admin/customers/{cid}/make-retailer", headers=auth(support)).status_code == 403
    detail = client.get(f"/api/v1/admin/customers/{cid}", headers=auth(sa)).json()
    assert detail["retailer"] == {"is_retailer": False, "shop": None, "blockers": []}

    r = client.post(f"/api/v1/admin/customers/{cid}/make-retailer", headers=auth(sa))
    assert r.status_code == 200 and r.json() == {"is_retailer": True}
    assert client.post(f"/api/v1/admin/customers/{cid}/make-retailer", headers=auth(sa)).json()["error"] == "already_retailer"
    # The old sessions end, so the next login opens the retailer account.
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": user["refresh_token"]})
    assert r.status_code == 401

    shop = login("9000000555")
    assert shop["user"]["account_type"] == "RETAILER"
    token = shop["access_token"]
    assert client.get("/api/v1/retailers/me", headers=auth(token)).json()["error"] == "no_shop"
    r = client.post("/api/v1/retailers", json=SHOP, headers=auth(token))
    assert r.status_code == 201 and r.json()["approval_status"] == "PENDING"  # ready, waiting for Go live
    assert client.get("/api/v1/subscriptions/me", headers=auth(token)).json()["status"] is None  # no trial yet
    assert client.get("/api/v1/retailers/sharma-electronics").status_code == 404

    shop_id = r.json()["id"]
    assert client.post(f"/api/v1/admin/retailers/{shop_id}/go-live", json={"live": True},
                       headers=auth(support)).status_code == 403
    r = client.post(f"/api/v1/admin/retailers/{shop_id}/go-live", json={"live": True}, headers=auth(sa))
    assert r.status_code == 200 and r.json()["approval_status"] == "APPROVED"
    sub = client.get("/api/v1/subscriptions/me", headers=auth(token)).json()
    assert (sub["status"], sub["plan_code"]) == ("TRIAL", "PRO")  # the trial starts on Go live
    assert client.get("/api/v1/retailers/sharma-electronics").status_code == 200

    # Go live OFF any time: hidden again, nothing deleted; ON again needs no new trial.
    r = client.post(f"/api/v1/admin/retailers/{shop_id}/go-live", json={"live": False}, headers=auth(sa))
    assert r.json()["approval_status"] == "PENDING"
    assert client.get("/api/v1/retailers/sharma-electronics").status_code == 404
    r = client.post(f"/api/v1/admin/retailers/{shop_id}/go-live", json={"live": False}, headers=auth(sa))
    assert r.json()["error"] == "not_live"
    client.post(f"/api/v1/admin/retailers/{shop_id}/go-live", json={"live": True}, headers=auth(sa))
    assert client.get("/api/v1/retailers/sharma-electronics").status_code == 200
    actions = db.scalars(select(SubscriptionAuditLog.action)).all()
    assert actions.count("shop_live_on") == 2 and "shop_live_off" in actions
    assert client.get("/api/v1/customers/me", headers=auth(token)).json()["error"] == "customer_account_only"

    detail = client.get(f"/api/v1/admin/customers/{cid}", headers=auth(sa)).json()
    assert detail["retailer"]["is_retailer"] and detail["retailer"]["shop"]["slug"] == "sharma-electronics"
    assert detail["customer"]["has_shop_account"] is True
    actions = db.scalars(select(SubscriptionAuditLog.action)).all()
    assert "retailer_granted" in actions


def test_removing_the_role_hides_the_shop_and_the_person_is_a_user_again(client, login, db):
    login("9000000555")
    cid = _customer_id(db)
    sa = make_admin_token(db, login, "9000000001", "SUPER_ADMIN")
    client.post(f"/api/v1/admin/customers/{cid}/make-retailer", headers=auth(sa))
    shop = login("9000000555")
    client.post("/api/v1/retailers", json=SHOP, headers=auth(shop["access_token"]))
    shop_id = db.scalar(select(Retailer.id).where(Retailer.slug == "sharma-electronics"))
    set_setting(db, "trial", {"enabled": True, "duration_value": 30, "duration_unit": "days", "plan_code": "PRO"})
    client.post(f"/api/v1/admin/retailers/{shop_id}/go-live", json={"live": True}, headers=auth(sa))
    assert client.get("/api/v1/retailers/sharma-electronics").status_code == 200

    r = client.post(f"/api/v1/admin/customers/{cid}/remove-retailer", headers=auth(sa))
    assert r.status_code == 200 and r.json() == {"is_retailer": False}
    assert client.get("/api/v1/retailers/sharma-electronics").status_code == 404
    assert db.get(Retailer, shop_id).approval_status.value == "SUSPENDED"  # nothing deleted
    assert client.get("/api/v1/retailers/me", headers=auth(shop["access_token"])).status_code in (401, 403)
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": shop["refresh_token"]}).status_code == 401
    assert login("9000000555")["user"]["account_type"] == "CUSTOMER"
    assert client.post(f"/api/v1/admin/retailers/{shop_id}/approve", headers=auth(sa)).json()["error"] == "shop_suspended"
    assert client.post(f"/api/v1/admin/customers/{cid}/remove-retailer", headers=auth(sa)).json()["error"] == "not_retailer"

    # Made a retailer again: the same shop comes back, online after Go live again.
    client.post(f"/api/v1/admin/customers/{cid}/make-retailer", headers=auth(sa))
    db.expire_all()
    assert db.get(Retailer, shop_id).approval_status.value == "PENDING"
    assert "retailer_revoked" in db.scalars(select(SubscriptionAuditLog.action)).all()


def test_upgrade_waits_for_open_bookings_and_is_refused_for_admins(client, login, db):
    login("9000000555")
    cid = _customer_id(db)
    sa = make_admin_token(db, login, "9000000001", "SUPER_ADMIN")
    shop = make_retailer(db)
    product = Product(retailer_id=shop.id, name="Fan", price_paise=100000, wallet_discount_paise=1000, stock_qty=1,
                      activated_at=clock.now())
    db.add(product)
    db.flush()
    db.add(Booking(booking_no="BK-TEST-1", customer_id=uuid.UUID(cid), retailer_id=shop.id, product_id=product.id,
                   product_name="Fan", price_paise=100000, discount_paise=1000, status=BookingStatus.RESERVED,
                   expires_at=clock.now() + timedelta(days=1)))
    db.flush()
    assert client.get(f"/api/v1/admin/customers/{cid}", headers=auth(sa)).json()["retailer"]["blockers"] == [
        "open_bookings"]
    r = client.post(f"/api/v1/admin/customers/{cid}/make-retailer", headers=auth(sa))
    assert r.status_code == 409 and r.json()["error"] == "upgrade_open_bookings"
    assert login("9000000555")["user"]["account_type"] == "CUSTOMER"

    admin_cid = _customer_id(db, "+919000000001")
    r = client.post(f"/api/v1/admin/customers/{admin_cid}/make-retailer", headers=auth(sa))
    assert r.status_code == 409 and r.json()["error"] == "upgrade_is_admin"
