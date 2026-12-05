"""Community Marketplace step 9b (SPEC 4.13): chat privacy, number sharing, block, link filter, limits, cleanup."""
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.models import MarketChat, MarketMessage, MarketNumberRequest, MarketNumberShare
from app.services import market_chat_service as cs
from tests.api.test_market_api import new_listing, seller  # noqa: F401  (fixture)

S_PHONE, B_PHONE, X_PHONE = "9876500001", "9876500002", "9876500003"


@pytest.fixture
def people(client, seller, frozen):  # noqa: F811
    s = seller(S_PHONE, name="Ravi Verma")
    b = seller(B_PHONE, name="Amit Shah")
    x = seller(X_PHONE, name="Outsider Singh")
    listing = new_listing(client, s).json()
    return s, b, x, listing


@pytest.fixture
def relogin(login):
    """Access tokens last 30 minutes: sign in again after moving the clock forward."""
    from tests.conftest import auth
    return lambda *phones: [auth(login(p)["access_token"]) for p in phones]


def start(client, h, listing_id, text="Is it still available?"):
    return client.post(f"/api/v1/market/listings/{listing_id}/chats", json={"text": text}, headers=h)


def chat(client, h, chat_id, **params):
    return client.get(f"/api/v1/market/chats/{chat_id}", params=params, headers=h)


def post(client, h, chat_id, path, **kw):
    return client.post(f"/api/v1/market/chats/{chat_id}/{path}", headers=h, **kw)


def phones_in(obj) -> str:
    return str(obj)


# ---------- starting and privacy ----------

def test_buyer_starts_chat_seller_replies_and_outsider_sees_nothing(client, people, frozen):
    s, b, x, listing = people
    r = start(client, b, listing["id"])
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["i_am_seller"] is False and c["other"]["name"] == "Ravi Verma"
    assert [m["body"] for m in c["messages"]] == ["Is it still available?"] and c["messages"][0]["mine"] is True
    frozen.tick(timedelta(minutes=1))
    assert post(client, s, c["id"], "messages", json={"text": "Yes, come today"}).status_code == 201
    seen = chat(client, s, c["id"]).json()
    assert seen["i_am_seller"] is True and seen["other"]["name"] == "Amit Shah"
    assert [(m["body"], m["mine"]) for m in seen["messages"]] == [("Is it still available?", False),
                                                                    ("Yes, come today", True)]
    # anyone else: "not found" for reading, sending, numbers and requests
    assert chat(client, x, c["id"]).status_code == 404
    assert post(client, x, c["id"], "messages", json={"text": "hi"}).status_code == 404
    assert post(client, x, c["id"], "share-number").status_code == 404
    assert post(client, x, c["id"], "request-number").status_code == 404
    assert post(client, x, c["id"], "read").status_code == 404
    assert client.get("/api/v1/market/chats", headers=x).json() == []
    # no phone number anywhere before sharing
    for h in (s, b):
        body = phones_in(chat(client, h, c["id"]).json()) + phones_in(client.get("/api/v1/market/chats", headers=h).json())
        assert S_PHONE not in body and B_PHONE not in body


def test_asking_again_opens_the_same_chat_and_own_or_closed_listing_refused(client, people, frozen):
    s, b, x, listing = people
    first = start(client, b, listing["id"]).json()["id"]
    frozen.tick(timedelta(minutes=1))
    again = start(client, b, listing["id"], "Hello again")
    assert again.json()["id"] == first and len(again.json()["messages"]) == 2
    assert start(client, s, listing["id"]).json()["error"] == "own_listing"
    # listing detail tells the buyer their chat and the seller how many people chat
    d = client.get(f"/api/v1/market/listings/{listing['id']}", headers=b).json()
    assert d["my_chat_id"] == first and d["chat_count"] is None
    d = client.get(f"/api/v1/market/listings/{listing['id']}", headers=s).json()
    assert d["chat_count"] == 1 and d["my_chat_id"] is None
    # after Sold: no new chat, but the existing chat continues
    client.post(f"/api/v1/market/listings/{listing['id']}/sold", headers=s)
    assert start(client, x, listing["id"]).status_code == 404
    assert post(client, b, first, "messages", json={"text": "When can I pick it up?"}).status_code == 201
    assert post(client, s, first, "messages", json={"text": "Tomorrow"}).status_code == 201


def test_expired_listing_takes_no_new_chats(client, people, frozen, relogin):
    s, b, x, listing = people
    frozen.tick(timedelta(days=30))
    (b,) = relogin(B_PHONE)
    assert start(client, b, listing["id"]).status_code == 404


def test_name_required_and_message_length(client, seller, people):  # noqa: F811
    s, b, x, listing = people
    noname = seller("9876500009", name=None)
    assert start(client, noname, listing["id"]).json()["error"] == "name_required"
    assert start(client, b, listing["id"], "   ").status_code in (400, 422)
    assert start(client, b, listing["id"], "x" * 1001).status_code == 422
    assert start(client, b, listing["id"], "x" * 1000).status_code == 201


# ---------- link filter (owner decision: links refused, phone numbers allowed) ----------

@pytest.mark.parametrize("text", [
    "see https://x.in/a", "http://1.2.3.4/pay", "www.olx.in", "visit olx.in", "bit.ly/abc", "wa.me/919876543210",
    "t.me/joinchat", "pay at paytm . com now", "example.com/item", "Example.COM", "go to shop.example.co.in today",
])
def test_links_are_refused(client, people, text):
    s, b, x, listing = people
    r = start(client, b, listing["id"], text)
    assert r.status_code == 400 and r.json()["error"] == "link_not_allowed"


@pytest.mark.parametrize("text", [
    "Price ₹2.5k final?", "5.5 inch screen", "call me 98765 43210", "+91-98765-43210", "Mr.Sharma here",
    "meet at 10.30 am", "rate 3.5/kg", "e.g. tomorrow 5 pm",
])
def test_normal_text_and_phone_numbers_are_allowed(client, people, text):
    s, b, x, listing = people
    assert start(client, b, listing["id"], text).status_code == 201


# ---------- numbers ----------

def test_share_my_number_shows_it_only_in_that_chat(client, seller, people, frozen):  # noqa: F811
    s, b, x, listing = people
    other_listing = new_listing(client, s, title="Old cycle", category="bicycles").json()
    c1 = start(client, b, listing["id"]).json()["id"]
    c2 = start(client, x, other_listing["id"]).json()["id"]
    frozen.tick(timedelta(seconds=30))
    r = post(client, s, c1, "share-number")
    assert r.status_code == 200 and r.json()["my_number_shared"] is True and r.json()["other_phone"] is None
    seen = chat(client, b, c1).json()
    assert seen["other_phone"].endswith(S_PHONE) and seen["messages"][-1]["kind"] == "NUMBER_SHARED"
    # never in the other chat, the inbox, the listing or the public profile
    assert chat(client, x, c2).json()["other_phone"] is None
    leak = (phones_in(client.get("/api/v1/market/chats", headers=b).json())
            + phones_in(client.get(f"/api/v1/market/listings/{listing['id']}", headers=b).json())
            + phones_in(client.get(f"/api/v1/market/users/{seen['other']['id']}", headers=b).json()))
    assert S_PHONE not in leak
    # sharing twice adds nothing
    post(client, s, c1, "share-number")
    assert [m["kind"] for m in chat(client, b, c1).json()["messages"]].count("NUMBER_SHARED") == 1


def test_request_accept_and_decline_with_24h_wait(client, people, frozen, relogin):
    s, b, x, listing = people
    c = start(client, b, listing["id"]).json()["id"]
    r = post(client, b, c, "request-number")
    assert r.status_code == 201 and r.json()["outgoing_request_pending"] is True
    assert post(client, b, c, "request-number").json()["error"] == "request_pending"
    incoming = chat(client, s, c).json()["incoming_request"]
    assert incoming is not None
    # the person who asked cannot answer their own request
    assert post(client, b, c, f"number-requests/{incoming['id']}/accept").status_code == 404
    assert post(client, s, c, f"number-requests/{incoming['id']}/decline").json()["incoming_request"] is None
    assert post(client, s, c, f"number-requests/{incoming['id']}/accept").json()["error"] == "request_answered"
    assert chat(client, b, c).json()["other_phone"] is None
    # ask again: refused at 23 h 59 m, allowed at exactly 24 h
    frozen.tick(timedelta(hours=23, minutes=59))
    s, b = relogin(S_PHONE, B_PHONE)
    r = post(client, b, c, "request-number")
    assert r.json()["error"] == "request_too_soon"
    assert chat(client, b, c).json()["can_request_at"] is not None
    frozen.tick(timedelta(minutes=1))
    assert post(client, b, c, "request-number").status_code == 201
    rid = chat(client, s, c).json()["incoming_request"]["id"]
    r = post(client, s, c, f"number-requests/{rid}/accept")
    assert r.status_code == 200 and r.json()["my_number_shared"] is True
    seen = chat(client, b, c).json()
    assert seen["other_phone"].endswith(S_PHONE)
    assert post(client, b, c, "request-number").json()["error"] == "number_already_shared"
    kinds = [m["kind"] for m in seen["messages"]]
    assert kinds.count("NUMBER_REQUESTED") == 2 and "REQUEST_DECLINED" in kinds and "REQUEST_ACCEPTED" in kinds


def test_sharing_answers_a_waiting_request(client, people):
    s, b, x, listing = people
    c = start(client, b, listing["id"]).json()["id"]
    post(client, b, c, "request-number")
    post(client, s, c, "share-number")
    seen = chat(client, b, c).json()
    assert seen["outgoing_request_pending"] is False and seen["other_phone"].endswith(S_PHONE)


def test_db_allows_only_one_pending_request_per_person(client, people, db):
    s, b, x, listing = people
    c = start(client, b, listing["id"]).json()["id"]
    post(client, b, c, "request-number")
    req = db.scalar(select(MarketNumberRequest))
    with pytest.raises(DBAPIError):
        with db.begin_nested():
            db.add(MarketNumberRequest(chat_id=req.chat_id, requester_customer_id=req.requester_customer_id))
            db.flush()


# ---------- block ----------

def test_block_stops_everything_both_ways_and_unblock_restores(client, people, frozen):
    s, b, x, listing = people
    c = start(client, b, listing["id"]).json()
    post(client, b, c["id"], "share-number")
    seller_id = c["other"]["id"]
    buyer_id = chat(client, s, c["id"]).json()["other"]["id"]
    assert client.post(f"/api/v1/market/users/{buyer_id}/block", headers=s).status_code == 204
    assert client.post(f"/api/v1/market/users/{buyer_id}/block", headers=s).status_code == 204  # twice: fine
    for h in (s, b):
        assert post(client, h, c["id"], "messages", json={"text": "hi"}).json()["error"] == "chat_blocked"
        assert post(client, h, c["id"], "request-number").json()["error"] == "chat_blocked"
        assert post(client, h, c["id"], "share-number").json()["error"] == "chat_blocked"
    other = new_listing(client, s, title="Lamp", category="home_kitchen").json()
    assert start(client, b, other["id"]).json()["error"] == "chat_blocked"
    seen_s, seen_b = chat(client, s, c["id"]).json(), chat(client, b, c["id"]).json()
    assert seen_s["blocked_by_me"] is True and seen_b["blocked_by_me"] is False and seen_b["blocked"] is True
    assert seen_s["other_phone"].endswith(B_PHONE)  # a number already shared stays visible (SPEC)
    blocks = client.get("/api/v1/market/blocks", headers=s).json()
    assert [p["person"]["id"] for p in blocks] == [buyer_id] and "phone" not in str(blocks)
    assert client.get("/api/v1/market/blocks", headers=b).json() == []
    assert client.post(f"/api/v1/market/users/{seller_id}/block", headers=s).status_code == 400  # yourself
    assert client.delete(f"/api/v1/market/users/{buyer_id}/block", headers=s).status_code == 204
    assert post(client, b, c["id"], "messages", json={"text": "thanks"}).status_code == 201


def test_cannot_block_yourself(client, people):
    s, b, x, listing = people
    me = client.get("/api/v1/market/me", headers=s).json()["customer_id"]
    assert client.post(f"/api/v1/market/users/{me}/block", headers=s).status_code == 400


# ---------- unread ----------

def test_unread_counts_for_both_sides(client, people, frozen):
    s, b, x, listing = people
    c = start(client, b, listing["id"]).json()["id"]
    unread = lambda h: client.get("/api/v1/market/chats/unread", headers=h).json()["unread"]  # noqa: E731
    assert unread(s) == 1 and unread(b) == 0
    frozen.tick(timedelta(minutes=1))
    post(client, b, c, "messages", json={"text": "Can you send more photos?"})
    assert unread(s) == 2
    assert client.get("/api/v1/market/chats", headers=s).json()[0]["unread"] == 2
    assert post(client, s, c, "read").status_code == 204
    assert unread(s) == 0
    frozen.tick(timedelta(minutes=1))
    post(client, s, c, "messages", json={"text": "Sure"})
    assert unread(b) == 1 and unread(s) == 0  # your own message is never unread for you


def test_polling_returns_only_newer_messages(client, people, frozen):
    s, b, x, listing = people
    c = start(client, b, listing["id"]).json()
    first = c["messages"][0]["id"]
    for t in ("one", "two"):
        frozen.tick(timedelta(seconds=5))
        post(client, s, c["id"], "messages", json={"text": t})
    assert [m["body"] for m in chat(client, b, c["id"], after=first).json()["messages"]] == ["one", "two"]


# ---------- limits ----------

def test_message_and_request_and_new_chat_limits(client, seller, people, redis, frozen):  # noqa: F811
    s, b, x, listing = people
    c = start(client, b, listing["id"]).json()["id"]  # message 1 of 60
    for i in range(cs.MESSAGES_PER_HOUR - 1):
        assert post(client, b, c, "messages", json={"text": f"m{i}"}).status_code == 201
    assert post(client, b, c, "messages", json={"text": "one too many"}).status_code == 429
    # new chats: 10 a day
    redis.flushall()
    for i in range(cs.NEW_CHATS_PER_DAY):
        sel = seller(f"98765011{i:02d}", name=f"Seller {i}")
        lst = new_listing(client, sel, title=f"Item {i}").json()
        assert start(client, x, lst["id"]).status_code == 201
    sel = seller("9876501199", name="Seller last")
    assert start(client, x, new_listing(client, sel, title="Item last").json()["id"]).status_code == 429
    # number requests: 5 a day (each in a different chat)
    redis.flushall()
    chats = [r["id"] for r in client.get("/api/v1/market/chats", headers=x).json()]
    for cid in chats[:cs.NUMBER_REQUESTS_PER_DAY]:
        assert post(client, x, cid, "request-number").status_code == 201
    assert post(client, x, chats[cs.NUMBER_REQUESTS_PER_DAY], "request-number").status_code == 429


# ---------- retention and data rules ----------

def test_chats_deleted_90_days_after_last_message_job_idempotent(client, people, frozen, db, relogin):
    s, b, x, listing = people
    old = start(client, b, listing["id"]).json()["id"]
    post(client, b, old, "request-number")
    post(client, s, old, "share-number")
    frozen.tick(timedelta(days=10))
    s, b = relogin(S_PHONE, B_PHONE)
    other = new_listing(client, s, title="Chair", category="furniture").json()
    recent = start(client, b, other["id"]).json()["id"]
    frozen.tick(timedelta(days=80) - timedelta(seconds=1))  # old chat: 89 d 23 h 59 m 59 s
    assert cs.delete_old_chats(db) == 0
    frozen.tick(timedelta(seconds=1))  # exactly 90 days
    assert cs.delete_old_chats(db) == 1
    assert cs.delete_old_chats(db) == 0
    ids = {str(i) for i in db.scalars(select(MarketChat.id))}
    assert recent in ids and old not in ids
    (b,) = relogin(B_PHONE)
    # messages, shares and requests went with the chat
    assert db.scalar(select(MarketNumberShare.id).where(MarketNumberShare.chat_id == old)) is None
    assert db.scalar(select(MarketMessage.id).where(MarketMessage.chat_id == old)) is None
    assert chat(client, b, old).status_code == 404


def test_messages_cannot_be_edited_in_the_database(client, people, db):
    s, b, x, listing = people
    start(client, b, listing["id"])
    with pytest.raises(DBAPIError):
        with db.begin_nested():
            db.execute(text("UPDATE market_messages SET body = 'changed'"))
