"""Admin overview reports and the customer list (owner request 2026-12-06): view only, phone privacy, audit."""
import uuid

from sqlalchemy import select

from app.models import Customer, User
from app.models.enums import AccountType
from app.models.subscription import SubscriptionAuditLog
from tests.api.test_retailer_api import create_shop
from tests.api.test_subscription_api import make_admin_token
from tests.conftest import auth


def test_overview_counts_approvals_users_shops_and_revenue(client, login, db):
    create_shop(client, login, "9876543210", db=db)  # approved, BASIC
    create_shop(client, login, "9123456789", plan=None, db=db, approve=False, slug="waiting-shop")
    login("9000000555")  # a customer
    support = make_admin_token(db, login, "9000000002", "SUPPORT")
    r = client.get("/api/v1/admin/overview", headers=auth(support))
    assert r.status_code == 200
    o = r.json()
    assert o["approvals"]["pending"] == 1 and o["approvals"]["oldest_waiting_since"]
    assert (o["shops"]["approved"], o["shops"]["pending"], o["shops"]["rejected"]) == (1, 1, 0)
    assert o["shops"]["live_by_plan"]["BASIC"] == 1
    assert o["users"]["total"] >= 2 and o["users"]["today"] >= 2  # the customer and the support admin
    assert set(o["revenue"]) >= {"this_month_paise", "last_month_paise", "total_paise"}
    assert o["marketplace"]["active_items"] == 0
    shop_token = login("9876543210", account="RETAILER")["access_token"]
    assert client.get("/api/v1/admin/overview", headers=auth(shop_token)).status_code == 403


def test_customer_list_masks_phone_for_support_and_audits_super_admin(client, login, db):
    login("9000000555")
    db.get(User, db.scalar(select(Customer.user_id).join(User).where(User.phone == "+919000000555"))).name = "Neha"
    db.flush()
    create_shop(client, login, "9000000555", db=db)  # the same person also has a shop account
    support = make_admin_token(db, login, "9000000002", "SUPPORT")
    sa = make_admin_token(db, login, "9000000001", "SUPER_ADMIN")

    rows = client.get("/api/v1/admin/customers?q=neha", headers=auth(support)).json()
    assert rows["total"] == 1 and rows["items"][0]["phone"] == "90XXXXXX55"
    assert rows["items"][0]["has_shop_account"] is True
    assert client.get("/api/v1/admin/customers?q=0000555", headers=auth(support)).json()["total"] == 0  # no number search

    rows = client.get("/api/v1/admin/customers?q=0000555", headers=auth(sa)).json()
    assert rows["total"] == 1 and rows["items"][0]["phone"] == "+919000000555"
    cid = rows["items"][0]["id"]
    d = client.get(f"/api/v1/admin/customers/{cid}", headers=auth(sa)).json()
    assert d["customer"]["name"] == "Neha" and d["market"] == {"active": 0, "sold": 0}
    assert client.get(f"/api/v1/admin/customers/{cid}", headers=auth(support)).json()["customer"]["phone"] == "90XXXXXX55"
    actions = db.scalars(select(SubscriptionAuditLog.action)).all()
    assert actions.count("customer_viewed") == 1 and actions.count("customers_viewed") == 1  # SUPER_ADMIN views only
    assert client.get(f"/api/v1/admin/customers/{uuid.uuid4()}", headers=auth(sa)).status_code == 404
    # shop (retailer) accounts are not customers
    assert db.scalar(select(User).where(User.phone == "+919000000555", User.account_type == AccountType.RETAILER))


def test_admin_shop_page_has_activity_stats(client, login, db):
    _, shop = create_shop(client, login, db=db)
    sa = make_admin_token(db, login, "9000000001", "SUPER_ADMIN")
    stats = client.get(f"/api/v1/admin/retailers/{shop['id']}", headers=auth(sa)).json()["stats"]
    assert stats["approval_status"] == "APPROVED" and stats["active_products"] == 0 and stats["customers"] == 0
    assert stats["bookings"]["RESERVED"] == 0
