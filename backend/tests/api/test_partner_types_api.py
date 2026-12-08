"""Partner types (owner decisions 2026-12-08, SPEC 3): Product / Services / Manufacturer built in; only a
SUPER_ADMIN adds, renames or hides types (never deletes); a Partner picks exactly one; old shops start unchosen;
customers never see it; the admin Partners list filters by it."""
from sqlalchemy import select

from app.models import PartnerType
from app.models.subscription import SubscriptionAuditLog
from tests.api.test_retailer_api import create_shop
from tests.api.test_subscription_api import make_admin_token
from tests.conftest import auth


def _types(client):
    return {t["code"] or t["name"]: t for t in client.get("/api/v1/retailers/partner-types").json()}


def test_three_built_in_types_in_order(client):
    r = client.get("/api/v1/retailers/partner-types")
    assert r.status_code == 200
    assert [(t["code"], t["name"]) for t in r.json()] == [
        ("PRODUCT", "Product"), ("SERVICES", "Services"), ("MANUFACTURER", "Manufacturer")]


def test_partner_chooses_one_type_and_customers_never_see_it(client, login, db):
    services = _types(client)["SERVICES"]["id"]
    token, shop = create_shop(client, login, db=db, partner_type_id=services)
    assert shop["partner_type_id"] == services
    product = _types(client)["PRODUCT"]["id"]
    r = client.patch("/api/v1/retailers/me", json={"partner_type_id": product}, headers=auth(token))
    assert r.status_code == 200 and r.json()["partner_type_id"] == product
    # One type only, and it cannot be cleared once chosen.
    assert client.patch("/api/v1/retailers/me", json={"partner_type_id": None}, headers=auth(token)).status_code == 422
    assert client.patch("/api/v1/retailers/me", json={"partner_type_id": [product, services]},
                        headers=auth(token)).status_code == 422
    public = client.get(f"/api/v1/retailers/{shop['slug']}")
    assert public.status_code == 200 and "partner_type" not in public.text


def test_shop_without_a_type_stays_unchosen(client, login, db):
    token, shop = create_shop(client, login, db=db)  # like the shops from before 2026-12-08
    assert shop["partner_type_id"] is None
    assert client.patch("/api/v1/retailers/me", json={"shop_name": "Sharma New"}, headers=auth(token)).status_code == 200


def test_unknown_or_hidden_type_is_refused_but_kept_by_who_has_it(client, login, db):
    import uuid

    sa = make_admin_token(db, login, "9000000001", "SUPER_ADMIN")
    token, shop = create_shop(client, login, db=db)
    r = client.patch("/api/v1/retailers/me", json={"partner_type_id": str(uuid.uuid4())}, headers=auth(token))
    assert r.json()["error"] == "invalid_partner_type"

    mfg = _types(client)["MANUFACTURER"]["id"]
    assert client.patch("/api/v1/retailers/me", json={"partner_type_id": mfg}, headers=auth(token)).status_code == 200
    r = client.patch(f"/api/v1/admin/partner-types/{mfg}", json={"is_active": False}, headers=auth(sa))
    assert r.status_code == 200 and r.json()["is_active"] is False and r.json()["partners"] == 1
    assert "MANUFACTURER" not in _types(client)  # not offered any more
    # The shop that has it keeps it and can still save its form with it.
    r = client.patch("/api/v1/retailers/me", json={"partner_type_id": mfg, "shop_name": "Sharma 2"}, headers=auth(token))
    assert r.status_code == 200 and r.json()["partner_type_id"] == mfg
    assert (r.json()["partner_type_code"], r.json()["partner_type_name"]) == ("MANUFACTURER", "Manufacturer")
    # A new shop cannot pick it.
    _, other = create_shop(client, login, phone="9876500001", db=db, slug="other-shop")
    t2 = login("9876500001", account="RETAILER")["access_token"]
    assert client.patch("/api/v1/retailers/me", json={"partner_type_id": mfg}, headers=auth(t2)).json()["error"] \
        == "invalid_partner_type"
    # Shown again -> can be picked again.
    client.patch(f"/api/v1/admin/partner-types/{mfg}", json={"is_active": True}, headers=auth(sa))
    assert client.patch("/api/v1/retailers/me", json={"partner_type_id": mfg}, headers=auth(t2)).status_code == 200


def test_only_super_admin_adds_renames_and_hides_types(client, login, db):
    support = make_admin_token(db, login, "9000000002", "SUPPORT")
    sa = make_admin_token(db, login, "9000000001", "SUPER_ADMIN")
    assert client.post("/api/v1/admin/partner-types", json={"name": "Wholesaler"}, headers=auth(support)).status_code == 403
    assert client.get("/api/v1/admin/partner-types", headers=auth(support)).status_code == 200  # can view

    r = client.post("/api/v1/admin/partner-types", json={"name": "  Wholesaler  "}, headers=auth(sa))
    assert r.status_code == 201 and r.json()["name"] == "Wholesaler" and r.json()["code"] is None
    new_id = r.json()["id"]
    assert "Wholesaler" in _types(client)
    # Same name in any case is refused; too short refused.
    assert client.post("/api/v1/admin/partner-types", json={"name": "wholesaler"}, headers=auth(sa)).json()["error"] \
        == "partner_type_exists"
    assert client.post("/api/v1/admin/partner-types", json={"name": "Product"}, headers=auth(sa)).json()["error"] \
        == "partner_type_exists"
    assert client.post("/api/v1/admin/partner-types", json={"name": " a "}, headers=auth(sa)).status_code in (400, 422)
    assert client.patch(f"/api/v1/admin/partner-types/{new_id}", json={"is_active": False},
                        headers=auth(support)).status_code == 403

    # Renaming a built-in type drops its code, so the new name shows in every language.
    svc = _types(client)["SERVICES"]["id"]
    r = client.patch(f"/api/v1/admin/partner-types/{svc}", json={"name": "Service Provider"}, headers=auth(sa))
    assert r.json()["name"] == "Service Provider" and r.json()["code"] is None
    # There is no delete.
    assert client.delete(f"/api/v1/admin/partner-types/{new_id}", headers=auth(sa)).status_code == 405
    actions = [a.action for a in db.scalars(select(SubscriptionAuditLog).order_by(SubscriptionAuditLog.created_at))]
    assert actions.count("partner_type_added") == 1 and actions.count("partner_type_changed") == 1
    assert db.scalar(select(PartnerType).where(PartnerType.name == "Wholesaler")).is_active


def test_admin_sets_a_shop_type_and_filters_the_list(client, login, db):
    support = make_admin_token(db, login, "9000000002", "SUPPORT")
    sa = make_admin_token(db, login, "9000000001", "SUPER_ADMIN")
    types = _types(client)
    _, a = create_shop(client, login, db=db, partner_type_id=types["PRODUCT"]["id"])
    _, b = create_shop(client, login, phone="9876500001", db=db, slug="b-shop", partner_type_id=types["SERVICES"]["id"])
    _, c = create_shop(client, login, phone="9876500002", db=db, slug="c-shop")

    def ids(qs):
        return {row["id"] for row in client.get(f"/api/v1/admin/retailers?{qs}", headers=auth(support)).json()["items"]}

    assert ids(f"partner_type={types['PRODUCT']['id']}") == {a["id"]}
    assert ids(f"partner_type={types['SERVICES']['id']}") == {b["id"]}
    assert ids("partner_type=none") == {c["id"]}
    assert client.get("/api/v1/admin/retailers?partner_type=xyz", headers=auth(support)).json()["error"] \
        == "invalid_partner_type"
    row = client.get(f"/api/v1/admin/retailers/{a['id']}", headers=auth(support)).json()["retailer"]
    assert (row["partner_type_code"], row["partner_type_name"]) == ("PRODUCT", "Product")

    url = f"/api/v1/admin/retailers/{c['id']}/partner-type"
    body = {"partner_type_id": types["MANUFACTURER"]["id"]}
    assert client.put(url, json=body, headers=auth(support)).status_code == 403
    r = client.put(url, json=body, headers=auth(sa))
    assert r.status_code == 200 and r.json()["partner_type_code"] == "MANUFACTURER"
    assert ids("partner_type=none") == set()
    log = db.scalar(select(SubscriptionAuditLog).where(SubscriptionAuditLog.action == "partner_type_set"))
    assert log.old_value == {"partner_type_id": None} and log.new_value == {"partner_type_id": types["MANUFACTURER"]["id"]}
