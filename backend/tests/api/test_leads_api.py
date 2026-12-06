"""Step 11 stage 1, lead scoring (SPEC 4.10; owner decisions 2026-12-05):
score = product views x1 + favourite x3 + WhatsApp/call clicks x5 + repeat visit days x2 over the last 30 days;
a lead at score >= 10; consenting signed-in customers only; PRO and PREMIUM; retailer sees name, phone, reason."""
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from app.models import Lead, Plan, Subscription
from app.services import lead_service
from tests.api.test_analytics import ev, setup
from tests.api.test_retailer_api import create_shop
from tests.conftest import auth

SHOP_PHONE, CUST_PHONE = "9876543210", "9123456780"
URL = "/api/v1/retailers/me/leads"


@pytest.fixture
def login(login, redis):  # noqa: F811
    """These tests move the clock past the 30-minute token life many times: sign in again freely
    (only the OTP rate-limit counters are cleared; sessions live in the database)."""
    def _again(phone: str = SHOP_PHONE, account: str | None = None) -> dict:
        redis.flushall()
        return login(phone, account)
    _again.retailer_phones = login.retailer_phones
    return _again


def customer(client, login, phone=CUST_PHONE, consent=True, name="Rahul Jain"):
    tok = login(phone)["access_token"]
    r = client.patch("/api/v1/customers/me", json={"name": name, "city": "Indore", "pincode": "452001",
                                                    "contact_consent": consent}, headers=auth(tok))
    assert r.status_code == 200, r.text
    return tok


def leads(client, login, **params):
    shop = login(SHOP_PHONE)["access_token"]  # fresh token: the clock moves in these tests
    return client.get(URL, params=params, headers=auth(shop))


def join(client, tok):
    assert client.post("/api/v1/retailers/sharma-electronics/join", json={"source": "QR"},
                       headers=auth(tok)).status_code in (200, 201)


def score_points(client, login, frozen, pid, views=0, clicks=0):
    for _ in range(views):
        tok = login(CUST_PHONE)["access_token"]
        assert ev(client, "product_view", token=tok, product_id=pid).json()["counted"] is True
        frozen.tick(timedelta(minutes=31))  # the same product counts once per 30 minutes
    for _ in range(clicks):
        tok = login(CUST_PHONE)["access_token"]
        assert ev(client, "whatsapp_click", token=tok).json()["counted"] is True
        frozen.tick(timedelta(minutes=31))


def test_lead_at_exactly_10_not_at_9(client, login, db, frozen):
    shop, s, pid = setup(client, login, db, plan="PRO")
    tok = customer(client, login)
    join(client, tok)                                          # favourite: 3
    score_points(client, login, frozen, pid, views=1, clicks=1)  # 1 + 5  -> 9
    assert leads(client, login).json()["items"] == []
    score_points(client, login, frozen, pid, views=1)            # -> 10
    body = leads(client, login).json()
    assert (body["hot_score"], body["window_days"]) == (10, 30)
    [l] = body["items"]
    assert (l["score"], l["status"], l["name"], l["phone"]) == (10, "NEW", "Rahul Jain", "+91" + CUST_PHONE)
    assert l["whatsapp_url"] == "https://wa.me/91" + CUST_PHONE
    assert l["details"] == {"product_views": 2, "favourite": True, "whatsapp_clicks": 1, "call_clicks": 0,
                            "visit_days": 1, "top_product": {"name": "Product 1", "views": 2}}


def test_repeat_days_count_from_the_second_ist_day(client, login, db, frozen):
    shop, s, pid = setup(client, login, db, plan="PREMIUM")
    tok = customer(client, login)
    ev(client, "call_click", token=tok)                        # 5, day 1 (15:30 IST)
    frozen.tick(timedelta(hours=7, minutes=59))                # 23:29 IST, still day 1
    tok = customer(client, login)
    assert ev(client, "shop_view", token=tok).json()["counted"] is True
    assert leads(client, login).json()["items"] == []          # 5, one day
    frozen.tick(timedelta(minutes=32))                         # 00:01 IST: the next day
    tok = customer(client, login)
    assert ev(client, "shop_view", token=tok).json()["counted"] is True
    frozen.tick(timedelta(days=1))
    tok = customer(client, login)
    ev(client, "shop_view", token=tok)                         # 3 days -> 2 repeat days -> +4 = 9
    assert leads(client, login).json()["items"] == []
    frozen.tick(timedelta(days=1))
    tok = customer(client, login)
    ev(client, "shop_view", token=tok)                         # 4 days -> +6 = 11
    [l] = leads(client, login).json()["items"]
    assert l["score"] == 11 and l["details"]["visit_days"] == 4


def test_only_last_30_days_count(client, login, db, frozen):
    shop, s, pid = setup(client, login, db, plan="PRO")
    tok = customer(client, login)
    ev(client, "whatsapp_click", token=tok)                    # 5 (oldest)
    frozen.tick(timedelta(hours=1))
    tok = customer(client, login)
    ev(client, "call_click", token=tok)                        # 5
    frozen.tick(timedelta(days=30) - timedelta(hours=1, seconds=1))  # oldest click: 30 d minus 1 s ago
    assert leads(client, login).json()["items"][0]["score"] == 10
    frozen.tick(timedelta(seconds=1))                          # oldest click: exactly 30 days ago -> out
    assert leads(client, login).json()["items"] == []          # a NEW lead that fades is removed
    assert db.scalar(select(func.count()).select_from(Lead)) == 0


def test_no_consent_no_lead_and_withdrawal_removes_it_at_once(client, login, db, frozen):
    shop, s, pid = setup(client, login, db, plan="PRO")
    quiet = customer(client, login, phone="9123456781", consent=False, name="No Consent")
    tok = customer(client, login)
    for t in (quiet, tok):
        ev(client, "whatsapp_click", token=t)
        ev(client, "call_click", token=t)
    ev(client, "whatsapp_click", anon="browser-anon-0001")      # browser-only visitors never become leads
    ev(client, "call_click", anon="browser-anon-0001")
    [l] = leads(client, login).json()["items"]
    assert l["name"] == "Rahul Jain"
    client.patch("/api/v1/customers/me", json={"contact_consent": False}, headers=auth(tok))
    assert db.scalar(select(func.count()).select_from(Lead)) == 0
    assert leads(client, login).json()["items"] == []
    shop_t = login(SHOP_PHONE)["access_token"]
    assert client.patch(f"{URL}/{l['id']}", json={"status": "CONTACTED"}, headers=auth(shop_t)).status_code == 404


def test_plans_basic_locked_pro_premium_open_expired_closed(client, login, db, frozen):
    shop, s, pid = setup(client, login, db, plan="BASIC")
    r = leads(client, login)
    assert r.status_code == 403 and r.json()["error"] == "plan_feature_missing"
    db.execute(update(Subscription).where(Subscription.retailer_id == uuid.UUID(s["id"])).values(status="EXPIRED"))
    db.flush()
    assert leads(client, login).json()["error"] == "subscription_required"


def test_status_kept_dismissed_hidden_and_other_shop_cannot_touch(client, login, db, frozen):
    shop, s, pid = setup(client, login, db, plan="PRO")
    tok = customer(client, login)
    ev(client, "whatsapp_click", token=tok)
    ev(client, "call_click", token=tok)
    [l] = leads(client, login).json()["items"]
    shop_t = login(SHOP_PHONE)["access_token"]
    r = client.patch(f"{URL}/{l['id']}", json={"status": "CONTACTED"}, headers=auth(shop_t))
    assert r.status_code == 200 and r.json()["status"] == "CONTACTED"
    # interest fades: a handled lead stays (the retailer's record), only a NEW one would go
    frozen.tick(timedelta(days=31))
    [kept] = leads(client, login).json()["items"]
    assert kept["status"] == "CONTACTED" and kept["score"] == 10  # last known score
    shop_t = login(SHOP_PHONE)["access_token"]
    client.patch(f"{URL}/{l['id']}", json={"status": "DISMISSED"}, headers=auth(shop_t))
    assert leads(client, login).json()["items"] == []
    assert [x["id"] for x in leads(client, login, dismissed=True).json()["items"]] == [l["id"]]
    assert client.patch(f"{URL}/{l['id']}", json={"status": "WON"}, headers=auth(shop_t)).status_code == 422
    # another shop: same "not found" as a missing lead
    other_t, other = create_shop(client, login, phone="9876543211", plan="PREMIUM", db=db, slug="other-shop")
    assert client.patch(f"{URL}/{l['id']}", json={"status": "NEW"}, headers=auth(other_t)).status_code == 404
    assert client.get(URL, headers=auth(other_t)).json()["items"] == []


def test_nightly_job_scores_shops_and_drops_leads_of_shops_without_the_feature(client, login, db, frozen):
    shop, s, pid = setup(client, login, db, plan="PRO")
    tok = customer(client, login)
    ev(client, "whatsapp_click", token=tok)
    ev(client, "call_click", token=tok)
    assert lead_service.refresh_all(db)["shops_scored"] == 1
    assert db.scalar(select(func.count()).select_from(Lead)) == 1
    basic = db.scalar(select(Plan.id).where(Plan.code == "BASIC"))
    db.execute(update(Subscription).where(Subscription.retailer_id == uuid.UUID(s["id"])).values(plan_id=basic))
    db.flush()
    assert lead_service.refresh_all(db) == {"shops_scored": 0, "leads_dropped": 1}
    assert lead_service.refresh_all(db) == {"shops_scored": 0, "leads_dropped": 0}
