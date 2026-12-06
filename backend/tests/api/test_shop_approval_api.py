"""Approval of shops from the old flow (before retailers were made by the SUPER_ADMIN, 2026-12-06)."""
import uuid

from sqlalchemy import select

from app.models import Customer, Retailer, Subscription, User
from app.models.enums import AccountType
from app.models.subscription import SubscriptionAuditLog
from tests.api.test_retailer_api import create_shop
from tests.api.test_subscription_api import make_admin_token
from tests.conftest import auth
from tests.factories import product_data


def pending_shop(client, login, db, phone="9876543210", **overrides):
    return create_shop(client, login, phone, plan=None, db=db, approve=False, **overrides)


def test_pending_shop_is_hidden_and_prepares_with_the_smallest_plan(client, login, db):
    token, shop = pending_shop(client, login, db)
    me = client.get("/api/v1/retailers/me", headers=auth(token)).json()
    assert me["approval_status"] == "PENDING" and me["subscription_status"] is None
    assert me["max_products"] == 5
    assert db.scalar(select(Subscription).where(Subscription.retailer_id == uuid.UUID(shop["id"]))) is None  # no trial yet
    for i in range(1, 6):
        r = client.post("/api/v1/retailers/me/products", json=product_data(i), headers=auth(token))
        assert r.status_code == 201, r.text
    r = client.post("/api/v1/retailers/me/products", json=product_data(6), headers=auth(token))
    assert r.status_code == 403 and r.json()["error"] == "product_limit"
    assert client.get("/api/v1/retailers/me/products", headers=auth(token)).status_code == 200
    assert client.get("/api/v1/retailers/sharma-electronics").status_code == 404
    r = client.post("/api/v1/subscriptions/me/checkout", json={"plan_code": "BASIC", "billing_cycle": "MONTHLY"},
                    headers=auth(token))
    assert r.status_code == 403 and r.json()["error"] == "shop_not_approved"


def test_approval_starts_the_trial_and_is_audited(client, login, db):
    token, shop = pending_shop(client, login, db)
    support = make_admin_token(db, login, "9000000002", "SUPPORT")
    admin = make_admin_token(db, login, "9000000001", "SUPER_ADMIN")

    rows = client.get("/api/v1/admin/shop-approvals", headers=auth(support)).json()
    assert [r["slug"] for r in rows] == ["sharma-electronics"] and rows[0]["phone"] == "+919876543210"
    assert client.post(f"/api/v1/admin/retailers/{shop['id']}/approve", headers=auth(support)).status_code == 403

    r = client.post(f"/api/v1/admin/retailers/{shop['id']}/approve", headers=auth(admin))
    assert r.status_code == 200 and r.json()["approval_status"] == "APPROVED"
    r = client.post(f"/api/v1/admin/retailers/{shop['id']}/approve", headers=auth(admin))
    assert r.status_code == 409 and r.json()["error"] == "already_approved"
    assert client.get("/api/v1/admin/shop-approvals", headers=auth(admin)).json() == []

    me = client.get("/api/v1/retailers/me", headers=auth(token)).json()
    assert me["approval_status"] == "APPROVED"  # trial (when switched on) is covered in test_subscription_api
    actions = db.scalars(select(SubscriptionAuditLog.action).where(SubscriptionAuditLog.retailer_id == uuid.UUID(shop["id"]))).all()
    assert "shop_approved" in actions


def test_reject_with_reason_then_resubmit(client, login, db):
    token, shop = pending_shop(client, login, db)
    admin = make_admin_token(db, login, "9000000001", "SUPER_ADMIN")
    r = client.post(f"/api/v1/admin/retailers/{shop['id']}/reject", json={"reason": "x"}, headers=auth(admin))
    assert r.status_code == 422
    assert client.post("/api/v1/retailers/me/resubmit", headers=auth(token)).json()["error"] == "not_rejected"

    r = client.post(f"/api/v1/admin/retailers/{shop['id']}/reject", json={"reason": "Address is incomplete"},
                    headers=auth(admin))
    assert r.status_code == 200 and r.json()["approval_status"] == "REJECTED"
    me = client.get("/api/v1/retailers/me", headers=auth(token)).json()
    assert (me["approval_status"], me["rejection_reason"]) == ("REJECTED", "Address is incomplete")
    assert client.get("/api/v1/retailers/sharma-electronics").status_code == 404

    r = client.post(f"/api/v1/admin/retailers/{shop['id']}/reject", json={"reason": "again"}, headers=auth(admin))
    assert r.json()["error"] == "not_pending"

    assert client.patch("/api/v1/retailers/me", json={"address_line": "12 MG Road, Near Clock Tower"},
                        headers=auth(token)).status_code == 200
    r = client.post("/api/v1/retailers/me/resubmit", headers=auth(token))
    assert r.status_code == 200 and r.json()["approval_status"] == "PENDING"
    assert [x["slug"] for x in client.get("/api/v1/admin/shop-approvals", headers=auth(admin)).json()] == [
        "sharma-electronics"]
    actions = db.scalars(select(SubscriptionAuditLog.action).where(SubscriptionAuditLog.retailer_id == uuid.UUID(shop["id"]))).all()
    assert "shop_rejected" in actions
