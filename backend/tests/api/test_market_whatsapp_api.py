"""Community Marketplace step 9b (SPEC 4.13): "Chat on WhatsApp" instead of an in-app chat.
The seller's number is given only on a tap, only for live listings whose seller left the button on."""
from datetime import timedelta

import pytest

from app.services import market_service as ms
from tests.api.test_market_api import new_listing, seller  # noqa: F401  (fixture)

S_PHONE, B_PHONE = "9876500001", "9876500002"


@pytest.fixture
def two(client, seller, frozen):  # noqa: F811
    s = seller(S_PHONE, name="Ravi Verma")
    b = seller(B_PHONE, name="Amit Shah")
    return s, b


def wa(client, h, listing_id):
    return client.post(f"/api/v1/market/listings/{listing_id}/whatsapp", headers=h)


def test_buyer_gets_seller_number_on_tap_only(client, two):
    s, b = two
    listing = new_listing(client, s).json()
    assert listing["show_whatsapp"] is True  # default on
    r = wa(client, b, listing["id"])
    assert r.status_code == 200 and r.json() == {"number": "91" + S_PHONE}
    # never in listing data, search results or the public profile
    detail = client.get(f"/api/v1/market/listings/{listing['id']}", headers=b).json()
    seen = (str(detail)
            + str(client.get("/api/v1/market/listings", params={"lat": 18.52, "lng": 73.85}, headers=b).json())
            + str(client.get(f"/api/v1/market/users/{detail['seller']['id']}", headers=b).json()))
    assert S_PHONE not in seen


def test_signed_in_only_and_not_for_own_listing(client, two):
    s, b = two
    listing = new_listing(client, s).json()
    assert client.post(f"/api/v1/market/listings/{listing['id']}/whatsapp").status_code == 401
    r = wa(client, s, listing["id"])
    assert r.status_code == 400 and r.json()["error"] == "own_listing"


def test_seller_can_turn_the_button_off_and_on(client, two):
    s, b = two
    listing = new_listing(client, s, show_whatsapp=False).json()
    assert listing["show_whatsapp"] is False
    assert wa(client, b, listing["id"]).status_code == 404
    r = client.patch(f"/api/v1/market/listings/{listing['id']}", json={"show_whatsapp": True}, headers=s)
    assert r.status_code == 200 and r.json()["show_whatsapp"] is True
    assert wa(client, b, listing["id"]).status_code == 200
    # editing something else leaves the choice as it is
    client.patch(f"/api/v1/market/listings/{listing['id']}", json={"show_whatsapp": False}, headers=s)
    r = client.patch(f"/api/v1/market/listings/{listing['id']}", json={"price_paise": 40_000}, headers=s)
    assert r.json()["show_whatsapp"] is False


def test_no_number_for_sold_expired_or_removed(client, two, frozen, login):
    from tests.conftest import auth
    s, b = two
    sold = new_listing(client, s, title="Old fan").json()
    client.post(f"/api/v1/market/listings/{sold['id']}/sold", headers=s)
    assert wa(client, b, sold["id"]).status_code == 404
    removed = new_listing(client, s, title="Old lamp").json()
    client.post(f"/api/v1/market/listings/{removed['id']}/remove", headers=s)
    assert wa(client, b, removed["id"]).status_code == 404
    expiring = new_listing(client, s, title="Old chair").json()
    frozen.tick(timedelta(days=30) - timedelta(seconds=1))
    b = auth(login(B_PHONE)["access_token"])  # tokens last 30 minutes
    assert wa(client, b, expiring["id"]).status_code == 200  # still live 1 s before expiry
    frozen.tick(timedelta(seconds=1))
    assert wa(client, b, expiring["id"]).status_code == 404


def test_thirty_numbers_a_day_per_person(client, two, seller):  # noqa: F811
    s, b = two
    listing = new_listing(client, s).json()
    for _ in range(ms.WHATSAPP_PER_DAY):
        assert wa(client, b, listing["id"]).status_code == 200
    assert wa(client, b, listing["id"]).status_code == 429
    # someone else is not affected
    other = seller("9876500003", name="Outsider Singh")
    assert wa(client, other, listing["id"]).status_code == 200
