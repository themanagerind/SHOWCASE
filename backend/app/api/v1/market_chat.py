"""Community Marketplace chat, number sharing and block, step 9b (SPEC 4.13). Every endpoint needs a signed-in user."""
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from redis import Redis
from sqlalchemy.orm import Session

from app.api.v1.market import ListingCardOut, SellerOut, _cards
from app.core.dependencies import get_current_user
from app.core.redis import get_redis
from app.db.session import get_db
from app.models import MarketMessage, User
from app.services import market_chat_service as cs
from app.services import market_service as ms

router = APIRouter(prefix="/market", tags=["market-chat"])


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=cs.MAX_BODY)


class MessageOut(BaseModel):
    id: str
    mine: bool
    kind: str  # TEXT | NUMBER_SHARED | NUMBER_REQUESTED | REQUEST_ACCEPTED | REQUEST_DECLINED
    body: str | None
    created_at: datetime


class RequestOut(BaseModel):
    id: str
    created_at: datetime


class ChatOut(BaseModel):
    id: str
    listing: ListingCardOut
    other: SellerOut  # public card only: name, photo, city, member since — never the phone
    i_am_seller: bool
    messages: list[MessageOut]
    has_older: bool
    my_number_shared: bool
    other_phone: str | None  # only after the other person shared it in this chat
    incoming_request: RequestOut | None
    outgoing_request_pending: bool
    can_request_at: datetime | None
    blocked_by_me: bool
    blocked: bool


class InboxItemOut(BaseModel):
    id: str
    listing: ListingCardOut
    other: SellerOut
    i_am_seller: bool
    last_kind: str | None
    last_body: str | None
    last_mine: bool
    last_message_at: datetime
    unread: int
    blocked: bool


class UnreadOut(BaseModel):
    unread: int


class BlockedOut(BaseModel):
    person: SellerOut
    blocked_at: datetime


def _msg(m: MarketMessage, me: uuid.UUID) -> MessageOut:
    return MessageOut(id=str(m.id), mine=m.sender_customer_id == me, kind=m.kind.value, body=m.body,
                      created_at=m.created_at)


def _chat_out(db: Session, v: cs.ChatView) -> ChatOut:
    return ChatOut(
        id=str(v.chat.id), listing=_cards(db, [(v.listing, None)])[0], other=SellerOut(**ms.seller_card(db, v.other)),
        i_am_seller=v.i_am_seller, messages=[_msg(m, v.me) for m in v.messages], has_older=v.has_older,
        my_number_shared=v.my_number_shared, other_phone=v.other_phone,
        incoming_request=RequestOut(id=str(v.incoming_request.id), created_at=v.incoming_request.created_at)
        if v.incoming_request else None,
        outgoing_request_pending=v.outgoing_pending, can_request_at=v.can_request_at,
        blocked_by_me=v.blocked_by_me, blocked=v.blocked,
    )


@router.post("/listings/{listing_id}/chats", response_model=ChatOut, status_code=201)
def start(listing_id: uuid.UUID, body: TextIn, user: User = Depends(get_current_user), db: Session = Depends(get_db),
          redis: Redis = Depends(get_redis)):
    chat = cs.start_chat(db, redis, user, listing_id, body.text)
    return _chat_out(db, cs.view(db, user, chat.id))


@router.get("/chats", response_model=list[InboxItemOut])
def inbox(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = cs.inbox(db, user)
    cards = _cards(db, [(r.listing, None) for r in rows])
    me = ms._customer(db, user).id
    return [InboxItemOut(
        id=str(r.chat.id), listing=card, other=SellerOut(**ms.seller_card(db, r.other)), i_am_seller=r.i_am_seller,
        last_kind=r.last.kind.value if r.last else None, last_body=r.last.body if r.last else None,
        last_mine=bool(r.last and r.last.sender_customer_id == me), last_message_at=r.chat.last_message_at,
        unread=r.unread, blocked=r.blocked) for r, card in zip(rows, cards)]


@router.get("/chats/unread", response_model=UnreadOut)
def unread(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return UnreadOut(unread=cs.unread_count(db, user))


@router.get("/chats/{chat_id}", response_model=ChatOut)
def detail(chat_id: uuid.UUID, after: uuid.UUID | None = Query(default=None),
           user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """`after` = id of the newest message the app already has: only newer messages are returned (polling)."""
    return _chat_out(db, cs.view(db, user, chat_id, after))


@router.post("/chats/{chat_id}/messages", response_model=MessageOut, status_code=201)
def send(chat_id: uuid.UUID, body: TextIn, user: User = Depends(get_current_user), db: Session = Depends(get_db),
         redis: Redis = Depends(get_redis)):
    m = cs.send_message(db, redis, user, chat_id, body.text)
    return _msg(m, m.sender_customer_id)


@router.post("/chats/{chat_id}/read", status_code=204)
def read(chat_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cs.mark_read(db, user, chat_id)
    return Response(status_code=204)


@router.post("/chats/{chat_id}/share-number", response_model=ChatOut)
def share_number(chat_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cs.share_number(db, user, chat_id)
    return _chat_out(db, cs.view(db, user, chat_id))


@router.post("/chats/{chat_id}/request-number", response_model=ChatOut, status_code=201)
def request_number(chat_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db),
                   redis: Redis = Depends(get_redis)):
    cs.request_number(db, redis, user, chat_id)
    return _chat_out(db, cs.view(db, user, chat_id))


@router.post("/chats/{chat_id}/number-requests/{request_id}/accept", response_model=ChatOut)
def accept(chat_id: uuid.UUID, request_id: uuid.UUID, user: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    cs.answer_request(db, user, chat_id, request_id, accept=True)
    return _chat_out(db, cs.view(db, user, chat_id))


@router.post("/chats/{chat_id}/number-requests/{request_id}/decline", response_model=ChatOut)
def decline(chat_id: uuid.UUID, request_id: uuid.UUID, user: User = Depends(get_current_user),
            db: Session = Depends(get_db)):
    cs.answer_request(db, user, chat_id, request_id, accept=False)
    return _chat_out(db, cs.view(db, user, chat_id))


@router.get("/blocks", response_model=list[BlockedOut])
def blocks(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [BlockedOut(person=SellerOut(**card), blocked_at=b.created_at) for b, card in cs.my_blocks(db, user)]


@router.post("/users/{customer_id}/block", status_code=204)
def block(customer_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cs.block(db, user, customer_id)
    return Response(status_code=204)


@router.delete("/users/{customer_id}/block", status_code=204)
def unblock(customer_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cs.unblock(db, user, customer_id)
    return Response(status_code=204)
