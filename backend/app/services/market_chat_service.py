"""Community Marketplace step 9b: chat, number sharing and block (SPEC 4.13).

Privacy rules enforced here:
- a chat is visible only to its buyer and seller (anyone else gets "not found");
- a phone number is returned only inside the chat where its owner shared it (Share, or Accept on a request);
- a block (per person) stops new chats, messages and number requests in both directions.
"""
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from redis import Redis
from sqlalchemy import and_, case, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import clock, rate_limit
from app.core.errors import Conflict, DomainError, Forbidden, NotFound
from app.models import (
    Customer,
    MarketBlock,
    MarketChat,
    MarketListing,
    MarketMessage,
    MarketNumberRequest,
    MarketNumberShare,
    User,
)
from app.models.enums import MarketMessageKind, NumberRequestStatus
from app.services import market_service as ms

MAX_BODY = 1000
NEW_CHATS_PER_DAY = 10
MESSAGES_PER_HOUR = 60
NUMBER_REQUESTS_PER_DAY = 5
RE_REQUEST_AFTER = timedelta(hours=24)  # after a Decline, the same person may ask again after 24 h
RETENTION = timedelta(days=90)  # chats are deleted 90 days after their last message (owner decision)
INBOX_LIMIT = 100
MESSAGES_PAGE = 200

# Links are refused (scam protection, owner decision); phone numbers in text are allowed.
_TLDS = ("com|in|net|org|io|co|me|ly|xyz|app|link|info|biz|shop|site|online|store|top|club|live|page|ai|gl|to|"
         "gg|tk|ml|ga|cf|cc|ws|us|uk|eu|tv|pw|icu|vip|win|bid|loan|work|click|gov|edu|tech|cloud|dev")
LINK = re.compile(
    r"(?:https?://|hxxps?://|www\.|wa\.me/|t\.me/|bit\.ly/)"  # explicit link starts
    r"|\b[a-z0-9][a-z0-9-]{0,62}(?:\s*\.\s*[a-z0-9-]{1,63})*\s*\.\s*(?:" + _TLDS + r")\b(?:/|\s|$|[?#:,.!)])",
    re.IGNORECASE,
)


def contains_link(text: str) -> bool:
    return LINK.search(text + " ") is not None


def _check_text(text: str) -> str:
    body = (text or "").strip()
    if not body:
        raise DomainError("Write a message", code="validation_error")
    if len(body) > MAX_BODY:
        raise DomainError(f"A message can be at most {MAX_BODY} characters", code="validation_error")
    if contains_link(body):
        raise DomainError("Links are not allowed in messages", code="link_not_allowed")
    return body


# ---------- helpers ----------

def _me(db: Session, user: User) -> Customer:
    return ms._customer(db, user)


def is_blocked(db: Session, a: uuid.UUID, b: uuid.UUID) -> bool:
    return db.scalar(select(MarketBlock.id).where(or_(
        and_(MarketBlock.blocker_customer_id == a, MarketBlock.blocked_customer_id == b),
        and_(MarketBlock.blocker_customer_id == b, MarketBlock.blocked_customer_id == a),
    )).limit(1)) is not None


def _other(chat: MarketChat, me: uuid.UUID) -> uuid.UUID:
    return chat.seller_customer_id if chat.buyer_customer_id == me else chat.buyer_customer_id


def _chat(db: Session, me: Customer, chat_id: uuid.UUID, lock: bool = False) -> MarketChat:
    stmt = select(MarketChat).where(MarketChat.id == chat_id)
    chat = db.scalar(stmt.with_for_update() if lock else stmt)
    if chat is None or me.id not in (chat.buyer_customer_id, chat.seller_customer_id):
        raise NotFound("Chat not found")  # same answer for "does not exist" and "not yours"
    return chat


def _not_blocked(db: Session, chat: MarketChat) -> None:
    if is_blocked(db, chat.buyer_customer_id, chat.seller_customer_id):
        raise Forbidden("You can't send messages in this chat", code="chat_blocked")


def _add(db: Session, chat: MarketChat, sender: uuid.UUID, kind: MarketMessageKind, body: str | None = None,
         now: datetime | None = None) -> MarketMessage:
    now = now or clock.now()
    msg = MarketMessage(chat_id=chat.id, sender_customer_id=sender, kind=kind, body=body, created_at=now)
    db.add(msg)
    chat.last_message_at = now
    if sender == chat.buyer_customer_id:
        chat.buyer_read_at = now  # your own message is read by you
    else:
        chat.seller_read_at = now
    return msg


def _shared(db: Session, chat_id: uuid.UUID, owner: uuid.UUID) -> bool:
    return db.scalar(select(MarketNumberShare.id).where(
        MarketNumberShare.chat_id == chat_id, MarketNumberShare.owner_customer_id == owner)) is not None


def _share(db: Session, chat: MarketChat, owner: uuid.UUID, now: datetime) -> bool:
    """Returns True when the number was not shared in this chat before."""
    if _shared(db, chat.id, owner):
        return False
    db.add(MarketNumberShare(chat_id=chat.id, owner_customer_id=owner, created_at=now))
    return True


def _pending(db: Session, chat_id: uuid.UUID, requester: uuid.UUID) -> MarketNumberRequest | None:
    return db.scalar(select(MarketNumberRequest).where(
        MarketNumberRequest.chat_id == chat_id, MarketNumberRequest.requester_customer_id == requester,
        MarketNumberRequest.status == NumberRequestStatus.PENDING).with_for_update())


def _next_request_at(db: Session, chat_id: uuid.UUID, requester: uuid.UUID) -> datetime | None:
    last_decline = db.scalar(select(func.max(MarketNumberRequest.answered_at)).where(
        MarketNumberRequest.chat_id == chat_id, MarketNumberRequest.requester_customer_id == requester,
        MarketNumberRequest.status == NumberRequestStatus.DECLINED))
    return last_decline + RE_REQUEST_AFTER if last_decline else None


# ---------- start / send ----------

def start_chat(db: Session, redis: Redis, user: User, listing_id: uuid.UUID, text: str) -> MarketChat:
    """Buyer's first message on a listing. Asking again opens the same chat (and sends the message there)."""
    me = _me(db, user)
    body = _check_text(text)
    existing = db.scalar(select(MarketChat).where(MarketChat.listing_id == listing_id,
                                                  MarketChat.buyer_customer_id == me.id))
    if existing is not None:
        send_message(db, redis, user, existing.id, body)
        return existing
    listing = db.get(MarketListing, listing_id)
    if listing is None or not ms.is_live(listing):
        raise NotFound("Listing not found")  # sold / expired / removed: no new chats
    if listing.seller_customer_id == me.id:
        raise DomainError("This is your own listing", code="own_listing")
    if not (user.name or "").strip():
        raise DomainError("Add your name in your profile before chatting", code="name_required")
    if is_blocked(db, me.id, listing.seller_customer_id):
        raise Forbidden("You can't send messages to this person", code="chat_blocked")
    rate_limit.hit(redis, "market_chat_new", str(me.id), NEW_CHATS_PER_DAY, 86400)
    rate_limit.hit(redis, "market_msg", str(me.id), MESSAGES_PER_HOUR, 3600)
    now = clock.now()
    chat = MarketChat(listing_id=listing.id, buyer_customer_id=me.id, seller_customer_id=listing.seller_customer_id,
                      last_message_at=now, buyer_read_at=now, created_at=now)
    db.add(chat)
    try:
        db.flush()
    except IntegrityError:  # the same buyer started it in a parallel request
        db.rollback()
        chat = db.scalar(select(MarketChat).where(MarketChat.listing_id == listing_id,
                                                  MarketChat.buyer_customer_id == me.id))
        send_message(db, redis, user, chat.id, body, count=False)
        return chat
    _add(db, chat, me.id, MarketMessageKind.TEXT, body, now)
    db.commit()
    return chat


def send_message(db: Session, redis: Redis, user: User, chat_id: uuid.UUID, text: str,
                 count: bool = True) -> MarketMessage:
    me = _me(db, user)
    body = _check_text(text)
    chat = _chat(db, me, chat_id, lock=True)
    _not_blocked(db, chat)
    if count:
        rate_limit.hit(redis, "market_msg", str(me.id), MESSAGES_PER_HOUR, 3600)
    msg = _add(db, chat, me.id, MarketMessageKind.TEXT, body)
    db.commit()
    return msg


# ---------- numbers ----------

def share_number(db: Session, user: User, chat_id: uuid.UUID) -> MarketChat:
    me = _me(db, user)
    chat = _chat(db, me, chat_id, lock=True)
    _not_blocked(db, chat)
    now = clock.now()
    if _share(db, chat, me.id, now):
        _add(db, chat, me.id, MarketMessageKind.NUMBER_SHARED, now=now)
        # Sharing answers the other person's waiting request for my number.
        req = _pending(db, chat.id, _other(chat, me.id))
        if req is not None:
            req.status, req.answered_at = NumberRequestStatus.ACCEPTED, now
    db.commit()
    return chat


def request_number(db: Session, redis: Redis, user: User, chat_id: uuid.UUID) -> MarketNumberRequest:
    me = _me(db, user)
    chat = _chat(db, me, chat_id, lock=True)
    _not_blocked(db, chat)
    other = _other(chat, me.id)
    if _shared(db, chat.id, other):
        raise Conflict("Their number is already shared with you", code="number_already_shared")
    if _pending(db, chat.id, me.id) is not None:
        raise Conflict("You already asked; wait for their answer", code="request_pending")
    now = clock.now()
    again = _next_request_at(db, chat.id, me.id)
    if again is not None and now < again:
        raise Conflict("You can ask again 24 hours after they declined", code="request_too_soon")
    rate_limit.hit(redis, "market_number_req", str(me.id), NUMBER_REQUESTS_PER_DAY, 86400)
    req = MarketNumberRequest(chat_id=chat.id, requester_customer_id=me.id, created_at=now)
    db.add(req)
    _add(db, chat, me.id, MarketMessageKind.NUMBER_REQUESTED, now=now)
    db.commit()
    return req


def answer_request(db: Session, user: User, chat_id: uuid.UUID, request_id: uuid.UUID, accept: bool) -> MarketChat:
    me = _me(db, user)
    chat = _chat(db, me, chat_id, lock=True)
    req = db.scalar(select(MarketNumberRequest).where(
        MarketNumberRequest.id == request_id, MarketNumberRequest.chat_id == chat.id).with_for_update())
    if req is None or req.requester_customer_id == me.id:
        raise NotFound("Request not found")  # only the person who was asked can answer
    if req.status != NumberRequestStatus.PENDING:
        raise Conflict("This request was already answered", code="request_answered")
    _not_blocked(db, chat)
    now = clock.now()
    req.answered_at = now
    if accept:
        req.status = NumberRequestStatus.ACCEPTED
        _share(db, chat, me.id, now)
        _add(db, chat, me.id, MarketMessageKind.REQUEST_ACCEPTED, now=now)
    else:
        req.status = NumberRequestStatus.DECLINED
        _add(db, chat, me.id, MarketMessageKind.REQUEST_DECLINED, now=now)
    db.commit()
    return chat


# ---------- reading ----------

def mark_read(db: Session, user: User, chat_id: uuid.UUID) -> None:
    me = _me(db, user)
    chat = _chat(db, me, chat_id, lock=True)
    now = clock.now()
    if chat.buyer_customer_id == me.id:
        chat.buyer_read_at = now
    else:
        chat.seller_read_at = now
    db.commit()


def _phone(db: Session, customer_id: uuid.UUID) -> str | None:
    return db.scalar(select(User.phone).join(Customer, Customer.user_id == User.id).where(Customer.id == customer_id))


@dataclass
class ChatView:
    chat: MarketChat
    listing: MarketListing
    me: uuid.UUID
    other: uuid.UUID
    i_am_seller: bool
    messages: list[MarketMessage]
    has_older: bool
    my_number_shared: bool
    other_phone: str | None  # only when the other person shared it in THIS chat
    incoming_request: MarketNumberRequest | None  # they asked for my number, waiting for me
    outgoing_pending: bool
    can_request_at: datetime | None  # set while a re-request is not allowed yet
    blocked_by_me: bool
    blocked: bool  # either direction: no sending


def view(db: Session, user: User, chat_id: uuid.UUID, after: uuid.UUID | None = None) -> ChatView:
    me = _me(db, user)
    chat = _chat(db, me, chat_id)
    other = _other(chat, me.id)
    q = select(MarketMessage).where(MarketMessage.chat_id == chat.id)
    has_older = False
    if after is not None:
        mark = db.scalar(select(MarketMessage).where(MarketMessage.id == after, MarketMessage.chat_id == chat.id))
        if mark is not None:
            q = q.where(or_(MarketMessage.created_at > mark.created_at,
                            and_(MarketMessage.created_at == mark.created_at, MarketMessage.id > mark.id)))
        msgs = list(db.scalars(q.order_by(MarketMessage.created_at, MarketMessage.id).limit(MESSAGES_PAGE)))
    else:  # the latest page, oldest first
        rows = list(db.scalars(q.order_by(MarketMessage.created_at.desc(), MarketMessage.id.desc())
                               .limit(MESSAGES_PAGE + 1)))
        has_older = len(rows) > MESSAGES_PAGE
        msgs = list(reversed(rows[:MESSAGES_PAGE]))
    incoming = db.scalar(select(MarketNumberRequest).where(
        MarketNumberRequest.chat_id == chat.id, MarketNumberRequest.requester_customer_id == other,
        MarketNumberRequest.status == NumberRequestStatus.PENDING))
    outgoing = db.scalar(select(MarketNumberRequest.id).where(
        MarketNumberRequest.chat_id == chat.id, MarketNumberRequest.requester_customer_id == me.id,
        MarketNumberRequest.status == NumberRequestStatus.PENDING)) is not None
    again = _next_request_at(db, chat.id, me.id)
    blocked_by_me = db.scalar(select(MarketBlock.id).where(
        MarketBlock.blocker_customer_id == me.id, MarketBlock.blocked_customer_id == other)) is not None
    return ChatView(
        chat=chat, listing=db.get(MarketListing, chat.listing_id), me=me.id, other=other,
        i_am_seller=chat.seller_customer_id == me.id, messages=msgs, has_older=has_older,
        my_number_shared=_shared(db, chat.id, me.id),
        other_phone=_phone(db, other) if _shared(db, chat.id, other) else None,
        incoming_request=incoming, outgoing_pending=outgoing,
        can_request_at=again if again is not None and clock.now() < again else None,
        blocked_by_me=blocked_by_me, blocked=blocked_by_me or is_blocked(db, me.id, other),
    )


def _unread_expr(me_id: uuid.UUID):
    """Messages from the other person newer than my last read time, per chat."""
    my_read = case((MarketChat.buyer_customer_id == me_id, MarketChat.buyer_read_at), else_=MarketChat.seller_read_at)
    return (select(func.count()).select_from(MarketMessage).where(
        MarketMessage.chat_id == MarketChat.id, MarketMessage.sender_customer_id != me_id,
        or_(my_read.is_(None), MarketMessage.created_at > my_read)).correlate(MarketChat).scalar_subquery())


@dataclass
class InboxRow:
    chat: MarketChat
    listing: MarketListing
    other: uuid.UUID
    i_am_seller: bool
    last: MarketMessage | None
    unread: int
    blocked: bool = field(default=False)


def inbox(db: Session, user: User) -> list[InboxRow]:
    me = _me(db, user)
    rows = db.execute(select(MarketChat, _unread_expr(me.id)).where(
        or_(MarketChat.buyer_customer_id == me.id, MarketChat.seller_customer_id == me.id))
        .order_by(MarketChat.last_message_at.desc(), MarketChat.id).limit(INBOX_LIMIT)).all()
    out = []
    for chat, unread in rows:
        last = db.scalar(select(MarketMessage).where(MarketMessage.chat_id == chat.id)
                         .order_by(MarketMessage.created_at.desc(), MarketMessage.id.desc()).limit(1))
        other = _other(chat, me.id)
        out.append(InboxRow(chat=chat, listing=db.get(MarketListing, chat.listing_id), other=other,
                            i_am_seller=chat.seller_customer_id == me.id, last=last, unread=unread,
                            blocked=is_blocked(db, me.id, other)))
    return out


def unread_count(db: Session, user: User) -> int:
    me = _me(db, user)
    return db.scalar(select(func.coalesce(func.sum(_unread_expr(me.id)), 0)).where(
        or_(MarketChat.buyer_customer_id == me.id, MarketChat.seller_customer_id == me.id))) or 0


def chat_count(db: Session, listing_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(MarketChat).where(MarketChat.listing_id == listing_id))


def my_chat_for(db: Session, user: User, listing_id: uuid.UUID) -> uuid.UUID | None:
    me = _me(db, user)
    return db.scalar(select(MarketChat.id).where(MarketChat.listing_id == listing_id,
                                                 MarketChat.buyer_customer_id == me.id))


# ---------- block ----------

def block(db: Session, user: User, customer_id: uuid.UUID) -> None:
    me = _me(db, user)
    if customer_id == me.id:
        raise DomainError("You can't block yourself", code="validation_error")
    if db.get(Customer, customer_id) is None:
        raise NotFound("Person not found")
    if db.scalar(select(MarketBlock.id).where(MarketBlock.blocker_customer_id == me.id,
                                              MarketBlock.blocked_customer_id == customer_id)) is None:
        db.add(MarketBlock(blocker_customer_id=me.id, blocked_customer_id=customer_id, created_at=clock.now()))
        try:
            db.commit()
        except IntegrityError:  # blocked twice at once: already done
            db.rollback()


def unblock(db: Session, user: User, customer_id: uuid.UUID) -> None:
    me = _me(db, user)
    db.execute(delete(MarketBlock).where(MarketBlock.blocker_customer_id == me.id,
                                         MarketBlock.blocked_customer_id == customer_id))
    db.commit()


def my_blocks(db: Session, user: User) -> list[tuple[MarketBlock, dict]]:
    me = _me(db, user)
    rows = db.scalars(select(MarketBlock).where(MarketBlock.blocker_customer_id == me.id)
                      .order_by(MarketBlock.created_at.desc()))
    return [(b, ms.seller_card(db, b.blocked_customer_id)) for b in rows]


# ---------- retention ----------

def delete_old_chats(db: Session) -> int:
    """Daily job: a chat (with its messages, shares and requests) is deleted 90 days after its last message."""
    n = db.execute(delete(MarketChat).where(MarketChat.last_message_at <= clock.now() - RETENTION)).rowcount
    db.commit()
    return n
