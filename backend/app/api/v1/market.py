"""Community Marketplace API, step 9a (SPEC 4.13). Every endpoint needs a signed-in user except photo files."""
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field, StrictInt, StrictStr
from redis import Redis
from sqlalchemy.orm import Session

from app.core import rate_limit
from app.core.dependencies import get_current_user
from app.core.redis import get_redis
from app.db.session import get_db
from app.models import MarketListing, User
from app.models.enums import MARKET_CATEGORIES, MarketPhotoPurpose
from app.models.market import MAX_PRICE_PAISE
from app.services import market_service as ms

router = APIRouter(prefix="/market", tags=["market"])

Category = Literal[MARKET_CATEGORIES]  # type: ignore[valid-type]
Condition = Literal["LIKE_NEW", "GOOD", "FAIR"]


class ListingExtras(BaseModel):
    """Optional details (owner decision 2026-12-05). Category extras are checked in market_service.clean_details."""
    brand: str | None = Field(default=None, max_length=40)
    model: str | None = Field(default=None, max_length=60)
    purchase_year: int | None = None
    has_bill: bool | None = None
    has_warranty: bool | None = None
    price_negotiable: bool | None = None
    details: dict[str, StrictStr | StrictInt | None] | None = None


class ListingIn(ListingExtras):
    # Required: title, price, photos, condition. Category is optional ("other" when not chosen).
    title: str = Field(min_length=3, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    category: Category | None = None
    price_paise: int = Field(ge=0, le=MAX_PRICE_PAISE)
    condition: Condition
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    locality: str | None = Field(default=None, max_length=80)
    city: str | None = Field(default=None, max_length=80)
    photo_ids: list[uuid.UUID] = Field(min_length=1, max_length=ms.MAX_PHOTOS)
    show_whatsapp: bool = True  # seller's choice: "Chat on WhatsApp" button with their login number


class ListingUpdate(ListingExtras):
    title: str | None = Field(default=None, min_length=3, max_length=80)
    description: str | None = Field(default=None, max_length=2000)
    category: Category | None = None
    price_paise: int | None = Field(default=None, ge=0, le=MAX_PRICE_PAISE)
    condition: Condition | None = None
    locality: str | None = Field(default=None, max_length=80)
    photo_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=ms.MAX_PHOTOS)
    show_whatsapp: bool | None = None


class SellerOut(BaseModel):
    id: str
    name: str
    photo_url: str | None
    city: str | None
    member_since: datetime


class ListingCardOut(BaseModel):
    id: str
    title: str
    category: str
    price_paise: int
    condition: str
    locality: str | None
    city: str
    photo_url: str | None
    distance_km: int | None  # 0 = under 1 km; never an exact distance or point
    status: str
    created_at: datetime
    expires_at: datetime


class ListingOut(ListingCardOut):
    description: str | None
    photo_urls: list[str]
    is_mine: bool
    seller: SellerOut
    show_whatsapp: bool  # the number itself is never here: POST /listings/{id}/whatsapp on a tap
    brand: str | None
    model: str | None
    purchase_year: int | None
    has_bill: bool | None
    has_warranty: bool | None
    price_negotiable: bool | None
    details: dict[str, str | int]


class WhatsAppOut(BaseModel):
    number: str  # digits with country code, for https://wa.me/<number>


class SearchOut(BaseModel):
    mode: Literal["radius", "city", "none"]
    city: str | None
    items: list[ListingCardOut]
    has_more: bool


class PhotoOut(BaseModel):
    id: str
    url: str


class MarketMeOut(BaseModel):
    customer_id: str
    has_name: bool
    active_count: int
    max_active: int
    photo_url: str | None
    has_society: bool
    city: str | None


class AvatarIn(BaseModel):
    photo_id: uuid.UUID | None


class ProfileOut(BaseModel):
    id: str
    name: str
    photo_url: str | None
    city: str | None
    member_since: datetime
    sold_count: int
    listings: list[ListingCardOut]


def _card(l: MarketListing, photo_ids: list[uuid.UUID], distance: float | None) -> ListingCardOut:
    return ListingCardOut(
        id=str(l.id), title=l.title, category=l.category, price_paise=l.price_paise, condition=l.condition.value,
        locality=l.locality, city=l.city, photo_url=ms.photo_url(photo_ids[0]) if photo_ids else None,
        distance_km=ms.rounded_km(distance), status=ms.display_status(l), created_at=l.created_at,
        expires_at=l.expires_at,
    )


def _cards(db: Session, rows: list[tuple[MarketListing, float | None]]) -> list[ListingCardOut]:
    photos = ms.photo_ids_for(db, [l.id for l, _ in rows])
    return [_card(l, photos[l.id], d) for l, d in rows]


def _detail(db: Session, l: MarketListing, user: User, lat: float | None = None, lng: float | None = None) -> ListingOut:
    pids = ms.photo_ids_for(db, [l.id])[l.id]
    seller = ms.seller_card(db, l.seller_customer_id)
    mine = seller["id"] == ms.market_me(db, user)["customer_id"]
    card = _card(l, pids, None if mine else ms.distance_m(db, l, lat, lng))
    return ListingOut(**card.model_dump(), description=l.description, photo_urls=[ms.photo_url(p) for p in pids],
                      is_mine=mine, seller=SellerOut(**seller), show_whatsapp=l.show_whatsapp, brand=l.brand,
                      model=l.model, purchase_year=l.purchase_year, has_bill=l.has_bill, has_warranty=l.has_warranty,
                      price_negotiable=l.price_negotiable, details=l.details or {})


@router.post("/photos", response_model=PhotoOut, status_code=201)
async def upload_photo(request: Request, purpose: Literal["LISTING", "AVATAR"] = "LISTING",
                       user: User = Depends(get_current_user), db: Session = Depends(get_db),
                       redis: Redis = Depends(get_redis)):
    """Raw image body (Content-Type image/jpeg|png|webp), at most 1 MB — the app shrinks photos before upload."""
    rate_limit.hit(redis, "market_photo", str(user.id), 30, 3600)
    raw = await request.body()
    photo = ms.upload_photo(db, user, raw, MarketPhotoPurpose(purpose))
    return PhotoOut(id=str(photo.id), url=ms.photo_url(photo.id))


@router.get("/media/{photo_id}.jpg")
def media(photo_id: uuid.UUID, db: Session = Depends(get_db)):
    data = ms.servable_photo(db, photo_id)
    return Response(content=data, media_type="image/jpeg", headers={
        "Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.get("/me", response_model=MarketMeOut)
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return MarketMeOut(**ms.market_me(db, user))


@router.put("/me/avatar", response_model=MarketMeOut)
def set_avatar(body: AvatarIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ms.set_avatar(db, user, body.photo_id)
    return MarketMeOut(**ms.market_me(db, user))


@router.get("/me/listings", response_model=list[ListingCardOut])
def my_listings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _cards(db, [(l, None) for l in ms.my_listings(db, user)])


@router.get("/listings", response_model=SearchOut)
def search(
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
    radius_km: int = Query(default=ms.DEFAULT_RADIUS_KM, description="2, 5, 10, 20 or 30 (maximum)"),
    category: Category | None = None,
    q: str | None = Query(default=None, max_length=60),
    min_price_paise: int | None = Query(default=None, ge=0, le=MAX_PRICE_PAISE),
    max_price_paise: int | None = Query(default=None, ge=0, le=MAX_PRICE_PAISE),
    society_only: bool = False,
    sort: Literal["new", "near", "price_low", "price_high"] = "new",
    offset: int = Query(default=0, ge=0, le=ms.MAX_OFFSET),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    res = ms.search(db, user, ms.SearchQuery(
        lat=lat, lng=lng, radius_km=radius_km, category=category, q=q, min_price_paise=min_price_paise,
        max_price_paise=max_price_paise, society_only=society_only, sort=sort, offset=offset))
    return SearchOut(mode=res.mode, city=res.city, items=_cards(db, res.items), has_more=res.has_more)


@router.post("/listings", response_model=ListingOut, status_code=201)
def create(body: ListingIn, user: User = Depends(get_current_user), db: Session = Depends(get_db),
           redis: Redis = Depends(get_redis)):
    rate_limit.hit(redis, "market_listing_create", str(user.id), 20, 86400)
    listing = ms.create_listing(db, user, body.model_dump())
    return _detail(db, listing, user)


@router.get("/listings/{listing_id}", response_model=ListingOut)
def detail(listing_id: uuid.UUID, lat: float | None = Query(default=None, ge=-90, le=90),
           lng: float | None = Query(default=None, ge=-180, le=180),
           user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _detail(db, ms.get_listing(db, user, listing_id), user, lat, lng)


CLEARABLE = ("description", "locality", "brand", "model", "purchase_year", "has_bill", "has_warranty",
             "price_negotiable", "details")  # sending null clears these on edit


@router.patch("/listings/{listing_id}", response_model=ListingOut)
def edit(listing_id: uuid.UUID, body: ListingUpdate, user: User = Depends(get_current_user),
         db: Session = Depends(get_db)):
    data = {k: v for k, v in body.model_dump(exclude_unset=True).items()
            if v is not None or k in CLEARABLE}
    return _detail(db, ms.update_listing(db, user, listing_id, data), user)


@router.post("/listings/{listing_id}/whatsapp", response_model=WhatsAppOut)
def whatsapp(listing_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db),
             redis: Redis = Depends(get_redis)):
    """The seller's number, only when a buyer taps "Chat on WhatsApp" (30 a day per person)."""
    return WhatsAppOut(number=ms.whatsapp_number(db, redis, user, listing_id))


@router.post("/listings/{listing_id}/renew", response_model=ListingOut)
def renew(listing_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _detail(db, ms.renew_listing(db, user, listing_id), user)


@router.post("/listings/{listing_id}/sold", response_model=ListingOut)
def sold(listing_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _detail(db, ms.mark_sold(db, user, listing_id), user)


@router.post("/listings/{listing_id}/remove", status_code=204)
def remove(listing_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ms.remove_listing(db, user, listing_id)
    return Response(status_code=204)


@router.get("/users/{customer_id}", response_model=ProfileOut)
def profile(customer_id: uuid.UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = ms.public_profile(db, customer_id)
    return ProfileOut(id=str(p.customer.id), name=p.name, photo_url=ms.photo_url(p.customer.avatar_photo_id),
                      city=p.customer.city, member_since=p.customer.created_at, sold_count=p.sold_count,
                      listings=_cards(db, [(l, None) for l in p.active]))
