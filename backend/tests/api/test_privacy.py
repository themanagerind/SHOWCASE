"""DPDP Act 2023 (audit P6-01): a customer can download their data and delete their account.

Owner decisions 2026-12-06: deletion hides and freezes for 120 days; logging in again within 120 days brings
everything back (points too); after 120 days name/number/profile/links/marketplace/review texts are removed and
the points set to 0, while bookings and wallet entries stay as "Deleted user"."""
from datetime import timedelta

from sqlalchemy import select

from app.models import Booking, Customer, Product, Retailer, Review, User, WalletLedger
from app.models.enums import BookingStatus, WalletEntryType, WalletOwnerType
from app.services import customer_service, privacy_service
from app.services import wallet_service as ws
from tests.api.test_bookings_api import customer_with_points
from tests.api.test_market_api import A, new_listing, search
from tests.api.test_retailer_api import create_shop
from tests.conftest import auth
from tests.factories import product_data

PHONE = "9123456780"
SHOP = "/api/v1/retailers/sharma-electronics"


def world(client, login, db):
    """A shop with 2 products; a customer with 10000 points, a favourite, one purchase + review, one open
    booking, a waiting discount request and a live marketplace item."""
    shop_t, _ = create_shop(client, login, db=db, plan="PRO")
    for n in (1, 2):
        client.post("/api/v1/retailers/me/products", json=product_data(n), headers=auth(shop_t))
    t = customer_with_points(client, login, db, PHONE, 10000)
    h = auth(t)
    client.patch("/api/v1/customers/me", json={"name": "Asha Rao", "city": "Pune", "pincode": "411001",
                                               "contact_consent": True}, headers=h)
    client.post("/api/v1/customers/me/favourites/sharma-electronics", headers=h)
    p1, p2 = client.get(SHOP).json()["products"][:2]
    done = client.post("/api/v1/bookings", json={"product_id": p1["id"]}, headers=h).json()
    client.post(f"/api/v1/bookings/{done['id']}/purchased", headers=h)
    client.post("/api/v1/reviews", json={"source_type": "BOOKING", "source_id": done["id"], "rating": 4,
                                         "comment": "Good shop"}, headers=h)
    open_b = client.post("/api/v1/bookings", json={"product_id": p2["id"]}, headers=h).json()
    client.post("/api/v1/retailers/me/shop-discounts", json={"phone": PHONE, "amount_paise": 500, "note": "Fan"},
                headers=auth(shop_t))
    listing = new_listing(client, h).json()
    return shop_t, h, done, open_b, p2, listing


def shop_customers(db) -> int:
    shop = db.scalar(select(Retailer).where(Retailer.slug == "sharma-electronics"))
    return customer_service.list_retailer_customers(db, shop, 50, 0)[0]


def balance(db):
    c = db.scalar(select(Customer).join(User).where(User.phone.like("%" + PHONE)))
    w = ws.get_wallet(db, WalletOwnerType.CUSTOMER, c.id)
    db.refresh(w)
    assert ws.ledger_sum(db, w) == w.balance_paise
    return w.balance_paise


def test_export_has_my_data_only(client, login, db, frozen):
    shop_t, h, done, open_b, _, listing = world(client, login, db)
    other = customer_with_points(client, login, db, "9123456781", 777)
    r = client.get("/api/v1/customers/me/export", headers=h)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    d = r.json()
    assert d["account"]["phone"].endswith(PHONE) and d["account"]["name"] == "Asha Rao"
    assert d["consent"]["contact_consent"] is True and d["profile"]["city"] == "pune"
    assert {b["booking_no"] for b in d["bookings"]} == {done["booking_no"], open_b["booking_no"]}
    assert d["shops"][0]["shop"] and d["reviews"][0]["comment"] == "Good shop"
    assert d["marketplace_items"][0]["title"] == listing["title"] and d["logins"]
    assert d["wallet"]["balance_paise"] == balance(db) and d["wallet"]["entries"]
    assert "9123456781" not in r.text and "777" not in str(d["wallet"])  # nobody else's data
    assert client.get("/api/v1/customers/me/export", headers=auth(other)).json()["bookings"] == []
    codes = [client.get("/api/v1/customers/me/export", headers=h).status_code for _ in range(5)]
    assert codes[-1] == 429  # 5 per hour


def test_delete_hides_and_freezes_then_login_within_120_days_restores(client, login, db, frozen):
    shop_t, h, done, open_b, p2, listing = world(client, login, db)
    before = balance(db)
    stock = db.get(Product, p2["id"]).stock_qty
    preview = client.get("/api/v1/customers/me/deletion", headers=h).json()
    assert preview["points_paise"] == before and preview["open_bookings"] == 1
    assert client.post("/api/v1/customers/me/delete", json={"confirm": "yes"}, headers=h).status_code == 422
    assert client.post("/api/v1/customers/me/delete", json={"confirm": "DELETE"}, headers=h).status_code == 204

    assert client.get("/api/v1/customers/me", headers=h).status_code == 401  # logged out everywhere
    b = db.get(Booking, open_b["id"])
    db.refresh(b)
    assert b.status == BookingStatus.CANCELLED_BY_CUSTOMER
    assert balance(db) == before + open_b["discount_paise"]  # its points came back (frozen in the wallet)
    assert db.get(Product, p2["id"]).stock_qty == stock + 1
    st = auth(shop_t)
    assert shop_customers(db) == 0
    rows = client.get("/api/v1/retailers/me/bookings", headers=st).json()
    assert {r["customer_name"] for r in rows} == {"Deleted user"} and all(r["customer_phone"] is None for r in rows)
    assert all(d["status"] == "DECLINED" for d in client.get("/api/v1/retailers/me/shop-discounts", headers=st).json())
    assert "Asha" not in client.get(f"{SHOP}/reviews").text
    viewer = auth(login("9123456782")["access_token"])
    client.patch("/api/v1/customers/me", json={"name": "Viewer", "city": "Pune"}, headers=viewer)
    assert client.get(f"/api/v1/market/listings/{listing['id']}", headers=viewer).status_code == 404
    assert search(client, viewer, at=A)["items"] == []

    frozen.tick(timedelta(days=119))
    h2 = auth(login(PHONE)["access_token"])  # same number: everything comes back
    me = client.get("/api/v1/customers/me", headers=h2).json()
    assert me["name"] == "Asha Rao" and balance(db) == before + open_b["discount_paise"]
    assert shop_customers(db) == 1  # (the shop's own login and plan have expired by now)
    assert "Asha" in client.get(f"{SHOP}/reviews").text
    assert db.get(Booking, open_b["id"]).status == BookingStatus.CANCELLED_BY_CUSTOMER  # stays cancelled


def test_after_120_days_person_is_removed_but_records_add_up(client, login, db, frozen):
    shop_t, h, done, open_b, _, listing = world(client, login, db)
    points = balance(db) + open_b["discount_paise"]
    client.post("/api/v1/customers/me/delete", json={"confirm": "DELETE"}, headers=h)
    frozen.tick(timedelta(days=120))
    assert privacy_service.purge_expired(db) == 0  # exactly 120 days: still restorable
    frozen.tick(timedelta(seconds=1))
    assert privacy_service.purge_expired(db) == 1
    assert privacy_service.purge_expired(db) == 0  # idempotent

    c = db.scalar(select(Customer).where(Customer.id == db.get(Booking, done["id"]).customer_id))
    u = db.get(User, c.user_id)
    db.refresh(c), db.refresh(u)
    assert u.name is None and PHONE not in u.phone and not u.is_active and c.city is None and not c.contact_consent
    w = ws.get_wallet(db, WalletOwnerType.CUSTOMER, c.id)
    db.refresh(w)
    assert w.balance_paise == 0 and ws.ledger_sum(db, w) == 0
    last = db.scalars(select(WalletLedger).where(WalletLedger.wallet_id == w.id)
                      .order_by(WalletLedger.created_at.desc())).first()
    assert last.entry_type == WalletEntryType.ACCOUNT_DELETED and last.amount_paise == -points
    review = db.scalar(select(Review).where(Review.customer_id == c.id))
    assert review.comment is None and review.rating == 4  # stars stay in the shop's average
    shop = db.scalar(select(Retailer).where(Retailer.slug == "sharma-electronics"))
    assert len(db.scalars(select(Booking).where(Booking.retailer_id == shop.id)).all()) == 2  # shop's records stay
    assert shop_customers(db) == 0

    fresh = auth(login(PHONE)["access_token"])  # same number = brand-new account
    me = client.get("/api/v1/customers/me", headers=fresh).json()
    assert me["name"] is None and client.get("/api/v1/bookings/me", headers=fresh).json() == []
    assert client.get("/api/v1/wallet/me", headers=fresh).json()["balance_paise"] == 0


def test_login_after_120_days_before_the_job_also_starts_fresh(client, login, db, frozen):
    _, h, *_ = world(client, login, db)
    client.post("/api/v1/customers/me/delete", json={"confirm": "DELETE"}, headers=h)
    frozen.tick(timedelta(days=121))
    fresh = auth(login(PHONE)["access_token"])
    assert client.get("/api/v1/customers/me", headers=fresh).json()["name"] is None
    assert client.get("/api/v1/wallet/me", headers=fresh).json()["balance_paise"] == 0


# ---- part 2: shops ask, a SUPER_ADMIN acts; grievance contact for the privacy page ---------------------------

def test_shop_asks_for_deletion_and_admin_sees_it(client, login, db):
    from tests.api.test_subscription_api import make_admin_token

    shop_t, shop = create_shop(client, login, db=db, plan="PRO")
    st = auth(shop_t)
    assert client.get("/api/v1/retailers/me", headers=st).json()["deletion_requested_at"] is None
    first = client.post("/api/v1/retailers/me/deletion-request", headers=st).json()["deletion_requested_at"]
    assert first is not None
    assert client.post("/api/v1/retailers/me/deletion-request", headers=st).json()["deletion_requested_at"] == first
    assert client.get(SHOP).status_code == 200  # only a request: the shop stays online until an admin acts

    sa = auth(make_admin_token(db, login, "9000000002", "SUPER_ADMIN"))
    assert client.get("/api/v1/admin/overview", headers=sa).json()["approvals"]["deletion_requests"] == 1
    rows = client.get("/api/v1/admin/retailers?deletion_requested=true", headers=sa).json()
    assert rows["total"] == 1 and rows["items"][0]["deletion_requested_at"] == first
    assert client.get(f"/api/v1/admin/retailers/{shop['id']}", headers=sa).json()["retailer"]["deletion_requested_at"]

    assert client.delete("/api/v1/retailers/me/deletion-request", headers=st).json()["deletion_requested_at"] is None
    assert client.get("/api/v1/admin/retailers?deletion_requested=true", headers=sa).json()["total"] == 0
    assert client.get("/api/v1/admin/overview", headers=sa).json()["approvals"]["deletion_requests"] == 0
    customer = auth(login("9123456783")["access_token"])
    assert client.post("/api/v1/retailers/me/deletion-request", headers=customer).status_code in (403, 404)


def test_grievance_contact_is_a_placeholder_until_the_owner_fills_it(client, login, db):
    from tests.api.test_subscription_api import make_admin_token

    assert client.get("/api/v1/legal").json() == {"grievance_name": "", "grievance_email": "", "grievance_phone": "",
                                                  "grievance_set": False, "support_whatsapp_url": None,
                                                  "support_phone": None, "company_name": "", "company_address": "",
                                                  "company_email": "", "company_city": "", "company_set": False}
    sa = auth(make_admin_token(db, login, "9000000002", "SUPER_ADMIN"))
    support = auth(make_admin_token(db, login, "9000000003", "SUPPORT"))
    good = {"name": " Grievance Officer ", "email": "privacy@example.com", "phone": "+91 98765 43210"}
    assert client.put("/api/v1/admin/settings/grievance", json=good, headers=support).status_code == 403
    for bad in ({**good, "email": "not-an-email"}, {**good, "phone": "call me"}, {**good, "name": "x" * 81},
                {"name": "A"}):
        assert client.put("/api/v1/admin/settings/grievance", json=bad, headers=sa).status_code in (400, 422), bad
    assert client.put("/api/v1/admin/settings/grievance", json=good, headers=sa).status_code == 200
    legal = client.get("/api/v1/legal").json()
    assert legal["grievance_set"] and legal["grievance_name"] == "Grievance Officer"
    assert legal["grievance_email"] == "privacy@example.com"


def test_support_contact_for_talk_to_us_first(client, login, db):
    """Owner request 2026-12-07: before deleting, the customer is offered a chat/call with SHOWCASE."""
    from tests.api.test_subscription_api import make_admin_token

    sa = auth(make_admin_token(db, login, "9000000002", "SUPER_ADMIN"))
    support = auth(make_admin_token(db, login, "9000000003", "SUPPORT"))
    good = {"whatsapp": "98765 43210", "phone": "+91 98765 43211"}
    assert client.put("/api/v1/admin/settings/support", json=good, headers=support).status_code == 403
    for bad in ({**good, "whatsapp": "chat with us"}, {"phone": "9876543210"}, {**good, "phone": 9876543210}):
        assert client.put("/api/v1/admin/settings/support", json=bad, headers=sa).status_code in (400, 422), bad
    assert client.put("/api/v1/admin/settings/support", json=good, headers=sa).status_code == 200
    legal = client.get("/api/v1/legal").json()
    assert legal["support_whatsapp_url"] == "https://wa.me/919876543210" and legal["support_phone"] == "+91 98765 43211"
    client.put("/api/v1/admin/settings/support", json={"whatsapp": "", "phone": ""}, headers=sa)
    assert client.get("/api/v1/legal").json()["support_whatsapp_url"] is None  # empty -> no "talk to us" button


def test_company_details_for_about_and_terms(client, login, db):
    """Owner decision 2026-12-07: About/Terms show the company details filled in admin Settings."""
    from tests.api.test_subscription_api import make_admin_token

    assert client.get("/api/v1/legal").json()["company_set"] is False
    sa = auth(make_admin_token(db, login, "9000000002", "SUPER_ADMIN"))
    support = auth(make_admin_token(db, login, "9000000003", "SUPPORT"))
    good = {"name": " Showcase Retail Pvt Ltd ", "address": "12 MG Road, Indore 452001", "email": "hello@example.com",
            "city": "Indore"}
    assert client.put("/api/v1/admin/settings/company", json=good, headers=support).status_code == 403
    for bad in ({**good, "email": "nope"}, {**good, "address": "x" * 301}, {"name": "A"}):
        assert client.put("/api/v1/admin/settings/company", json=bad, headers=sa).status_code in (400, 422), bad
    assert client.put("/api/v1/admin/settings/company", json=good, headers=sa).status_code == 200
    legal = client.get("/api/v1/legal").json()
    assert legal["company_set"] and legal["company_name"] == "Showcase Retail Pvt Ltd" and legal["company_city"] == "Indore"
