"""Community Marketplace listing details (SPEC 4.13, owner decision 2026-12-05).
Required: title, price, photos, condition. Everything else is optional; category extras are checked."""
import pytest

from tests.api.test_market_api import A, new_listing, search, seller, upload  # noqa: F401  (fixture)

S_PHONE = "9876500001"


@pytest.fixture
def s(client, seller, frozen):  # noqa: F811  (frozen: 2026-10-17)
    return seller(S_PHONE, name="Ravi Verma")


def post(client, h, **body):
    base = {"title": "Phone for sale", "price_paise": 500_000, "condition": "GOOD", "lat": A[0], "lng": A[1],
            "photo_ids": [upload(client, h)]}
    base.update(body)
    return client.post("/api/v1/market/listings", json={k: v for k, v in base.items() if v is not ...}, headers=h)


def test_only_title_price_photos_condition_are_required(client, s):
    r = post(client, s)
    assert r.status_code == 201, r.text
    l = r.json()
    assert l["category"] == "other" and l["details"] == {}
    assert [l[k] for k in ("brand", "model", "purchase_year", "has_bill", "has_warranty", "price_negotiable")] == [None] * 6
    for missing in ("title", "price_paise", "condition", "photo_ids"):
        assert post(client, s, **{missing: ...}).status_code == 422, missing
    assert post(client, s, photo_ids=[]).status_code == 422


def test_full_mobile_listing(client, s):
    r = post(client, s, category="mobiles", brand="  Samsung ", model="Galaxy   M31", purchase_year=2022,
             has_bill=False, has_warranty=False, price_negotiable=True,
             details={"storage_gb": 128, "ram_gb": 6})
    assert r.status_code == 201, r.text
    l = r.json()
    assert (l["brand"], l["model"], l["purchase_year"]) == ("Samsung", "Galaxy M31", 2022)
    assert (l["has_bill"], l["has_warranty"], l["price_negotiable"]) == (False, False, True)
    assert l["details"] == {"storage_gb": 128, "ram_gb": 6}


def test_vehicle_furniture_fashion_extras(client, s):
    v = post(client, s, category="vehicles", details={"km_driven": 0, "fuel": "CNG", "owner": 3}).json()
    assert v["details"] == {"km_driven": 0, "fuel": "CNG", "owner": 3}
    f = post(client, s, category="furniture", details={"material": "WOOD"}).json()
    assert f["details"] == {"material": "WOOD"}
    c = post(client, s, category="fashion", details={"size": "  XL ", "": None}).json()
    assert c["details"] == {"size": "XL"}
    # empty values are simply left out
    assert post(client, s, category="mobiles", details={"storage_gb": None, "ram_gb": 4}).json()["details"] == {"ram_gb": 4}


@pytest.mark.parametrize("category,details", [
    ("mobiles", {"km_driven": 100}),            # belongs to another category
    ("books", {"storage_gb": 64}),              # category without extras
    ("mobiles", {"storage_gb": 100}),           # not a real size
    ("mobiles", {"ram_gb": 32}),
    ("vehicles", {"km_driven": -5}),
    ("vehicles", {"km_driven": 1_000_001}),
    ("vehicles", {"fuel": "LPG"}),
    ("vehicles", {"owner": 4}),
    ("vehicles", {"owner": "1"}),               # text where a number is expected
    ("furniture", {"material": "wood"}),
    ("fashion", {"size": "x" * 21}),
    (None, {"size": "M"}),                      # no category = Other: no extras
])
def test_bad_extras_refused(client, s, category, details):
    r = post(client, s, category=category, details=details)
    assert r.status_code == 400 and r.json()["error"] == "validation_error", r.text


def test_true_false_is_not_a_number(client, s):
    assert post(client, s, category="vehicles", details={"owner": True}).status_code == 422


def test_purchase_year_this_year_back_to_30_years(client, s):
    assert post(client, s, purchase_year=2026).status_code == 201
    assert post(client, s, purchase_year=1996).status_code == 201
    assert post(client, s, purchase_year=1995).json()["error"] == "validation_error"
    assert post(client, s, purchase_year=2027).json()["error"] == "validation_error"


def test_text_limits(client, s):
    assert post(client, s, brand="b" * 41).status_code == 422
    assert post(client, s, model="m" * 61).status_code == 422
    assert post(client, s, brand="   ").json()["brand"] is None


def test_edit_clear_and_category_change(client, s):
    l = post(client, s, category="mobiles", brand="Samsung", price_negotiable=True,
             details={"storage_gb": 64}).json()
    url = f"/api/v1/market/listings/{l['id']}"
    r = client.patch(url, json={"price_paise": 450_000}, headers=s).json()
    assert r["brand"] == "Samsung" and r["details"] == {"storage_gb": 64} and r["price_negotiable"] is True
    r = client.patch(url, json={"brand": None, "price_negotiable": False}, headers=s).json()
    assert r["brand"] is None and r["price_negotiable"] is False
    # new category: old extras no longer apply
    r = client.patch(url, json={"category": "electronics"}, headers=s).json()
    assert r["category"] == "electronics" and r["details"] == {}
    r = client.patch(url, json={"category": "vehicles", "details": {"fuel": "PETROL"}}, headers=s).json()
    assert r["details"] == {"fuel": "PETROL"}
    assert client.patch(url, json={"details": {"storage_gb": 64}}, headers=s).json()["error"] == "validation_error"
    assert client.patch(url, json={"details": None}, headers=s).json()["details"] == {}


def test_search_finds_brand_and_model(client, s, seller):  # noqa: F811
    post(client, s, title="Old phone", category="mobiles", brand="Samsung", model="Galaxy M31")
    post(client, s, title="Study table", category="furniture")
    buyer = seller("9876500002", name="Amit Shah")  # search never shows your own listings
    titles = lambda q: [i["title"] for i in search(client, buyer, q=q)["items"]]  # noqa: E731
    assert titles("samsung") == ["Old phone"]
    assert titles("galaxy m31") == ["Old phone"]
    assert titles("table") == ["Study table"]
