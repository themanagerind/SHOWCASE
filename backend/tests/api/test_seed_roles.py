"""The local test accounts for every role (scripts/seed_roles.py) work as their list says."""
from sqlalchemy import func, select

from app.models import User
from scripts import seed_roles
from tests.conftest import auth


def test_seeded_accounts_match_their_roles(client, login, db):
    seed_roles.seed(db)
    users = db.scalar(select(func.count()).select_from(User))
    seed_roles.seed(db)  # safe to run again
    assert db.scalar(select(func.count()).select_from(User)) == users

    admin = login("9000000001")["access_token"]
    assert client.get("/api/v1/admin/me", headers=auth(admin)).json()["role"] == "SUPER_ADMIN"
    support = login("9000000002")["access_token"]
    assert client.get("/api/v1/admin/me", headers=auth(support)).json()["role"] == "SUPPORT"

    neha = login("9000000011")["access_token"]
    assert client.get("/api/v1/customers/me", headers=auth(neha)).json()["profile_complete"] is True
    assert client.get("/api/v1/wallet/me", headers=auth(neha)).json()["balance_paise"] == 50000
    assert [f["slug"] for f in client.get("/api/v1/customers/me/favourites", headers=auth(neha)).json()] == [
        "sharma-electronics"]

    sharma = login("9876543210")  # one login: a retailer lands on the shop account
    assert sharma["user"]["account_type"] == "RETAILER"
    me = client.get("/api/v1/retailers/me", headers=auth(sharma["access_token"])).json()
    assert (me["slug"], me["approval_status"], me["plan_code"]) == ("sharma-electronics", "APPROVED", "BASIC")
    assert client.get("/api/v1/retailers/sharma-electronics").status_code == 200

    new_shop = login("9000000021")
    assert new_shop["user"]["account_type"] == "RETAILER"
    r = client.get("/api/v1/retailers/me", headers=auth(new_shop["access_token"]))
    assert r.json()["error"] == "no_shop"  # first login shows the shop form
    assert login("9000000022")["user"]["account_type"] == "CUSTOMER"

    for phone in seed_roles.NEW_SIGNUP:
        assert db.scalar(select(User).where(User.phone == "+91" + phone)) is None
    assert set(seed_roles.test_phones()) >= {a.phone for a in seed_roles.ACCOUNTS}
