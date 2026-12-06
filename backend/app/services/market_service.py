"""Community Marketplace step 9a: listings, photos, search and public profiles (SPEC 4.13).

Privacy rules enforced here: a listing's exact point is stored rounded (~100 m) and never returned; the API
returns only a rounded distance. Public profiles never include phone, address, flat, floor or email.

Owner decisions 2026-12-06: only users without a Showcase shop may sell (a shop owner sells in their shop); one
photo per item; an item leaves with its photo. Removed or expired (30 days, no renewal) items are deleted with
their photo; a sold item's photo is deleted and only a bare record stays for the profile's "items sold" count.
"""
import io
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from geoalchemy2 import Geography
from geoalchemy2.elements import WKTElement
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import Float, and_, cast, delete, func, or_, select
from sqlalchemy.orm import Session

from app.core import clock, rate_limit
from app.core.errors import Conflict, DomainError, NotFound
from app.models import Customer, MarketListing, MarketPhoto, Retailer, User
from app.models.enums import MarketCondition, MarketListingStatus, MarketPhotoPurpose
from app.services import retailer_service

MAX_ACTIVE_LISTINGS = 5
LISTING_DAYS = 30
MAX_PHOTOS = 1  # owner decision 2026-12-06: one photo per item
RADII_KM = (2, 5, 10, 20, 30)
DEFAULT_RADIUS_KM = 10
MAX_RADIUS_KM = 30  # owner decision: a listing is never shown farther away than this
PAGE_SIZE = 20
MAX_OFFSET = 200
PHOTO_MAX_SIDE = 1600
PHOTO_MAX_PIXELS = 40_000_000  # refuse decompression bombs before decoding
ORPHAN_PHOTO_HOURS = 24
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


# ---------- photos ----------

def process_photo(raw: bytes) -> tuple[bytes, int, int]:
    """Validate and re-encode an uploaded image as JPEG. Re-encoding drops EXIF (GPS, phone model)."""
    if not raw:
        raise DomainError("No image received", code="photo_invalid")
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            if probe.format not in ALLOWED_FORMATS:
                raise DomainError("Only JPEG, PNG or WebP photos", code="photo_invalid")
            if probe.width * probe.height > PHOTO_MAX_PIXELS:
                raise DomainError("Photo is too large", code="photo_invalid")
            probe.verify()
        with Image.open(io.BytesIO(raw)) as img:
            img = ImageOps.exif_transpose(img)  # keep the phone's orientation before EXIF is dropped
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                bg = Image.new("RGB", img.size, (255, 255, 255))
                bg.paste(img, mask=img.split()[-1])
                img = bg
            else:
                img = img.convert("RGB")
            img.thumbnail((PHOTO_MAX_SIDE, PHOTO_MAX_SIDE))
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=82, optimize=True)  # no exif= argument: nothing is copied
            return out.getvalue(), img.width, img.height
    except DomainError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, SyntaxError):
        raise DomainError("This file is not a valid photo", code="photo_invalid") from None


def upload_photo(db: Session, user: User, raw: bytes, purpose: MarketPhotoPurpose) -> MarketPhoto:
    data, w, h = process_photo(raw)
    photo = MarketPhoto(owner_user_id=user.id, purpose=purpose, data=data, width=w, height=h, size_bytes=len(data),
                        created_at=clock.now())  # app clock: the orphan cleanup compares against it
    db.add(photo)
    db.commit()
    return photo


def servable_photo(db: Session, photo_id: uuid.UUID) -> bytes:
    """Photos are public by unguessable id, but only once attached to a visible listing or set as an avatar."""
    photo = db.get(MarketPhoto, photo_id)
    if photo is None:
        raise NotFound("Photo not found")
    if photo.listing_id is not None:
        listing = db.get(MarketListing, photo.listing_id)
        if listing is None or not is_live(listing):  # a closed item's photo is never served
            raise NotFound("Photo not found")
    elif not db.scalar(select(Customer.id).where(Customer.avatar_photo_id == photo.id)):
        raise NotFound("Photo not found")
    return photo.data


def delete_orphan_photos(db: Session) -> int:
    """Daily job: uploads never attached to a listing or profile within a day are deleted."""
    cutoff = clock.now() - timedelta(hours=ORPHAN_PHOTO_HOURS)
    in_use = select(Customer.avatar_photo_id).where(Customer.avatar_photo_id.is_not(None))
    n = db.execute(delete(MarketPhoto).where(
        MarketPhoto.listing_id.is_(None), MarketPhoto.created_at < cutoff, MarketPhoto.id.not_in(in_use),
    )).rowcount
    db.commit()
    return n


def photo_url(photo_id: uuid.UUID | None) -> str | None:
    return f"/api/v1/market/media/{photo_id}.jpg" if photo_id else None


# ---------- listings ----------

def _customer(db: Session, user: User, lock: bool = False) -> Customer:
    stmt = select(Customer).where(Customer.user_id == user.id, Customer.deleted_at.is_(None))
    if lock:
        stmt = stmt.with_for_update()
    customer = db.scalar(stmt)
    if customer is None:
        raise NotFound("Customer profile not found")
    return customer


def is_live(listing: MarketListing, now: datetime | None = None) -> bool:
    return listing.status == MarketListingStatus.ACTIVE and listing.expires_at > (now or clock.now())


def display_status(listing: MarketListing) -> str:
    if listing.status == MarketListingStatus.ACTIVE and not is_live(listing):
        return "EXPIRED"
    return listing.status.value


def _live_filter(now: datetime):
    return and_(MarketListing.status == MarketListingStatus.ACTIVE, MarketListing.expires_at > now)


def _count_live(db: Session, customer_id: uuid.UUID, exclude: uuid.UUID | None = None) -> int:
    stmt = select(func.count()).select_from(MarketListing).where(
        MarketListing.seller_customer_id == customer_id, _live_filter(clock.now()))
    if exclude is not None:
        stmt = stmt.where(MarketListing.id != exclude)
    return db.scalar(stmt)


def rounded_point(lat: float, lng: float) -> WKTElement:
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise DomainError("Invalid location", code="invalid_location")
    return WKTElement(f"POINT({round(lng, 3)} {round(lat, 3)})", srid=4326)


def _attach_photos(db: Session, user: User, listing: MarketListing, photo_ids: list[uuid.UUID]) -> None:
    if not 1 <= len(photo_ids) <= MAX_PHOTOS or len(set(photo_ids)) != len(photo_ids):
        raise DomainError("Add one photo", code="photos_count")
    photos = db.scalars(select(MarketPhoto).where(MarketPhoto.id.in_(photo_ids)).with_for_update()).all()
    by_id = {p.id: p for p in photos}
    for pid in photo_ids:
        p = by_id.get(pid)
        if (p is None or p.owner_user_id != user.id or p.purpose != MarketPhotoPurpose.LISTING
                or p.listing_id not in (None, listing.id)):
            raise DomainError("One of the photos cannot be used", code="photo_invalid")
    # Photos dropped from this listing are deleted (they belong to nobody else).
    db.execute(delete(MarketPhoto).where(MarketPhoto.listing_id == listing.id, MarketPhoto.id.not_in(photo_ids)))
    now = clock.now()
    for pos, pid in enumerate(photo_ids):
        p = by_id[pid]
        p.listing_id, p.position = listing.id, pos
        p.attached_at = p.attached_at or now


def _clean_text(value: str | None, max_len: int) -> str | None:
    value = " ".join((value or "").split()) if max_len <= 120 else (value or "").strip()
    return value[:max_len] or None


# ---------- optional details (owner decision 2026-12-05) ----------
YEARS_BACK = 30  # purchase year: this year back to 30 years ago
_FUEL = {"PETROL", "DIESEL", "CNG", "ELECTRIC"}
_MATERIAL = {"WOOD", "METAL", "PLASTIC", "OTHER"}
STORAGE_GB = (8, 16, 32, 64, 128, 256, 512, 1024)
RAM_GB = (1, 2, 3, 4, 6, 8, 12, 16)


def _one_of(allowed):
    def check(v):
        return v if v in allowed and not isinstance(v, bool) else None
    return check


def _int_range(lo: int, hi: int):
    def check(v):
        return v if isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi else None
    return check


def _short_text(max_len: int):
    def check(v):
        if not isinstance(v, str):
            return None
        text = " ".join(v.split())
        return text if 0 < len(text) <= max_len else None  # too long is refused, never cut
    return check


# Category → allowed extra fields and their checks. Other categories take no extras.
DETAIL_FIELDS: dict[str, dict] = {
    "mobiles": {"storage_gb": _one_of(set(STORAGE_GB)), "ram_gb": _one_of(set(RAM_GB))},
    "vehicles": {"km_driven": _int_range(0, 1_000_000), "fuel": _one_of(_FUEL), "owner": _one_of({1, 2, 3})},
    "furniture": {"material": _one_of(_MATERIAL)},
    "fashion": {"size": _short_text(20)},
}


def clean_details(category: str, details: dict | None) -> dict:
    """Keep only fields that belong to the category, each checked; empty values are dropped.
    A field from another category or a bad value is refused, so nothing odd is shown to buyers."""
    allowed = DETAIL_FIELDS.get(category, {})
    out = {}
    for key, value in (details or {}).items():
        if value is None or value == "":
            continue
        check = allowed.get(key)
        if check is None:
            raise DomainError(f"'{key}' does not apply to this category", code="validation_error")
        good = check(value)
        if good is None:
            raise DomainError(f"Invalid value for '{key}'", code="validation_error")
        out[key] = good
    return out


def _check_year(year: int | None) -> int | None:
    if year is None:
        return None
    this_year = clock.now().year
    if not this_year - YEARS_BACK <= year <= this_year:
        raise DomainError("Purchase year is out of range", code="validation_error")
    return year


def _apply_optional(listing: MarketListing, data: dict) -> None:
    for field, max_len in (("brand", 40), ("model", 60)):
        if field in data:
            setattr(listing, field, _clean_text(data[field], max_len))
    if "purchase_year" in data:
        listing.purchase_year = _check_year(data["purchase_year"])
    for field in ("has_bill", "has_warranty", "price_negotiable"):
        if field in data:
            setattr(listing, field, data[field])


def is_shop_owner(db: Session, user_id: uuid.UUID) -> bool:
    return db.scalar(select(Retailer.id).where(Retailer.user_id == user_id, Retailer.deleted_at.is_(None))) is not None


def _require_not_shop_owner(db: Session, user: User) -> None:
    if is_shop_owner(db, user.id):
        raise DomainError("Shop owners sell in their Showcase shop, not in the Community Marketplace",
                          code="shop_owner_cannot_sell")


def _drop_photos(db: Session, listing_ids) -> None:
    db.execute(delete(MarketPhoto).where(MarketPhoto.listing_id.in_(listing_ids)))


def create_listing(db: Session, user: User, data: dict) -> MarketListing:
    _require_not_shop_owner(db, user)
    if not (user.name or "").strip():
        raise DomainError("Add your name in your profile before listing", code="name_required")
    customer = _customer(db, user, lock=True)  # serialises the 5-listing check per account
    if _count_live(db, customer.id) >= MAX_ACTIVE_LISTINGS:
        raise Conflict(f"You can have at most {MAX_ACTIVE_LISTINGS} active listings", code="listing_limit")
    city = retailer_service.normalize_city(data.get("city") or customer.city or "")
    if not city:
        raise DomainError("City is required", code="city_required")
    title = _clean_text(data["title"], 80)
    if not title or len(title) < 3:
        raise DomainError("Title is too short", code="validation_error")
    listing = MarketListing(
        seller_customer_id=customer.id, title=title, description=_clean_text(data.get("description"), 2000),
        category=data.get("category") or "other", price_paise=data["price_paise"],
        condition=MarketCondition(data["condition"]),
        location=rounded_point(data["lat"], data["lng"]), locality=_clean_text(data.get("locality"), 80), city=city,
        society_name=customer.society_name, expires_at=clock.now() + timedelta(days=LISTING_DAYS),
        show_whatsapp=data.get("show_whatsapp", True), created_at=clock.now(),
    )
    _apply_optional(listing, data)
    listing.details = clean_details(listing.category, data.get("details"))
    db.add(listing)
    db.flush()
    _attach_photos(db, user, listing, data["photo_ids"])
    db.commit()
    return listing


def _own_listing(db: Session, user: User, listing_id: uuid.UUID, lock: bool = True) -> tuple[Customer, MarketListing]:
    customer = _customer(db, user, lock=lock)
    stmt = select(MarketListing).where(MarketListing.id == listing_id)
    listing = db.scalar(stmt.with_for_update() if lock else stmt)
    if listing is None or listing.seller_customer_id != customer.id:
        raise NotFound("Listing not found")
    return customer, listing


def update_listing(db: Session, user: User, listing_id: uuid.UUID, data: dict) -> MarketListing:
    _, listing = _own_listing(db, user, listing_id)
    if not is_live(listing):
        raise DomainError("This listing is closed", code="listing_closed")
    if "title" in data:
        title = _clean_text(data["title"], 80)
        if not title or len(title) < 3:
            raise DomainError("Title is too short", code="validation_error")
        listing.title = title
    if "description" in data:
        listing.description = _clean_text(data["description"], 2000)
    if "locality" in data:
        listing.locality = _clean_text(data["locality"], 80)
    for field in ("price_paise", "show_whatsapp"):
        if field in data:
            setattr(listing, field, data[field])
    _apply_optional(listing, data)
    if "category" in data and data["category"] != listing.category:
        listing.category = data["category"] or "other"
        if "details" not in data:  # extras of the old category no longer apply
            listing.details = {}
    if "details" in data:
        listing.details = clean_details(listing.category, data["details"])
    if "condition" in data:
        listing.condition = MarketCondition(data["condition"])
    if "photo_ids" in data:
        _attach_photos(db, user, listing, data["photo_ids"])
    db.commit()
    return listing


def mark_sold(db: Session, user: User, listing_id: uuid.UUID) -> None:
    """The item leaves the marketplace and its photo is deleted; a bare record stays for the "items sold" count."""
    _, listing = _own_listing(db, user, listing_id)
    if not is_live(listing):
        raise DomainError("This listing is closed", code="listing_closed")
    listing.status, listing.sold_at = MarketListingStatus.SOLD, clock.now()
    _drop_photos(db, [listing.id])
    db.commit()


def remove_listing(db: Session, user: User, listing_id: uuid.UUID) -> None:
    """Deleted with its photo (a sold item's record stays for the count)."""
    _, listing = _own_listing(db, user, listing_id)
    if listing.status != MarketListingStatus.SOLD:
        db.delete(listing)  # the photo goes with it (ON DELETE CASCADE)
        db.commit()


def purge_closed(db: Session, now: datetime | None = None) -> dict:
    """Nightly: items past their 30 days are deleted with their photo (the seller lists again, with a photo).
    Also clears any photo still left on a sold item. Until the job runs, an expired item is shown to nobody."""
    now = now or clock.now()
    expired = db.execute(delete(MarketListing).where(
        MarketListing.status != MarketListingStatus.SOLD, MarketListing.expires_at <= now)).rowcount
    _drop_photos(db, select(MarketListing.id).where(MarketListing.status == MarketListingStatus.SOLD))
    db.commit()
    return {"expired_deleted": expired}


def forget_seller(db: Session, user_id: uuid.UUID) -> None:
    """The user opened a Showcase shop: their unsold items leave the marketplace with their photos (caller commits)."""
    customer_ids = select(Customer.id).where(Customer.user_id == user_id)
    sold = select(MarketListing.id).where(MarketListing.seller_customer_id.in_(customer_ids),
                                          MarketListing.status == MarketListingStatus.SOLD)
    _drop_photos(db, sold)
    db.execute(delete(MarketListing).where(MarketListing.seller_customer_id.in_(customer_ids),
                                           MarketListing.status != MarketListingStatus.SOLD))


def my_listings(db: Session, user: User) -> list[MarketListing]:
    """Only live items: sold, removed and expired ones are gone from the seller's list too."""
    customer = _customer(db, user)
    return list(db.scalars(select(MarketListing).where(
        MarketListing.seller_customer_id == customer.id, _live_filter(clock.now()),
    ).order_by(MarketListing.created_at.desc())))


def get_listing(db: Session, viewer: User, listing_id: uuid.UUID) -> MarketListing:
    """Only live items can be opened, by anyone (the seller included)."""
    listing = db.get(MarketListing, listing_id)
    if listing is None or not is_live(listing):
        raise NotFound("Listing not found")
    return listing


WHATSAPP_PER_DAY = 30  # sellers' numbers one person can open a day, so numbers cannot be collected in bulk


def whatsapp_number(db: Session, redis, viewer: User, listing_id: uuid.UUID) -> str:
    """The seller's login number, digits only for wa.me, given only on a tap (never in listing data).
    Live listings whose seller turned the button on; not for your own listing."""
    listing = get_listing(db, viewer, listing_id)
    if not is_live(listing) or not listing.show_whatsapp:
        raise NotFound("Listing not found")
    seller = db.get(Customer, listing.seller_customer_id)
    if seller.user_id == viewer.id:
        raise DomainError("This is your own listing", code="own_listing")
    rate_limit.hit(redis, "market_whatsapp", str(viewer.id), WHATSAPP_PER_DAY, 86400)
    phone = db.scalar(select(User.phone).where(User.id == seller.user_id))
    digits = "".join(ch for ch in phone if ch.isdigit())
    return "91" + digits if len(digits) == 10 else digits


def distance_m(db: Session, listing: MarketListing, lat: float | None, lng: float | None) -> float | None:
    if lat is None or lng is None:
        return None
    return db.scalar(select(func.ST_Distance(MarketListing.location, _here(lat, lng))).where(
        MarketListing.id == listing.id))


def _here(lat: float, lng: float):
    return cast(func.ST_SetSRID(func.ST_MakePoint(lng, lat), 4326), Geography(srid=4326))


def rounded_km(distance: float | None) -> int | None:
    """0 means "under 1 km". Whole km only, so the exact point cannot be worked out from repeated searches."""
    if distance is None:
        return None
    return 0 if distance < 1000 else round(distance / 1000)


def photo_ids_for(db: Session, listing_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[uuid.UUID]]:
    out: dict[uuid.UUID, list[uuid.UUID]] = {i: [] for i in listing_ids}
    if not listing_ids:
        return out
    for lid, pid in db.execute(select(MarketPhoto.listing_id, MarketPhoto.id).where(
            MarketPhoto.listing_id.in_(listing_ids)).order_by(MarketPhoto.listing_id, MarketPhoto.position)):
        out[lid].append(pid)
    return out


# ---------- search ----------

@dataclass
class SearchQuery:
    lat: float | None = None
    lng: float | None = None
    radius_km: int = DEFAULT_RADIUS_KM
    category: str | None = None
    q: str | None = None
    min_price_paise: int | None = None
    max_price_paise: int | None = None
    society_only: bool = False
    sort: str = "new"  # new | near | price_low | price_high
    offset: int = 0


@dataclass
class SearchResult:
    mode: str  # "radius" | "city" | "none"
    city: str | None
    items: list[tuple[MarketListing, float | None]]
    has_more: bool


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search(db: Session, viewer: User, q: SearchQuery) -> SearchResult:
    if q.radius_km not in RADII_KM:  # also enforces the 30 km maximum
        raise DomainError("Invalid distance", code="validation_error")
    customer = _customer(db, viewer)
    now = clock.now()
    stmt = select(MarketListing).where(_live_filter(now), MarketListing.seller_customer_id != customer.id)
    if q.lat is not None and q.lng is not None:
        here = _here(q.lat, q.lng)
        distance = func.ST_Distance(MarketListing.location, here)
        stmt = stmt.add_columns(cast(distance, Float).label("distance_m")).where(
            func.ST_DWithin(MarketListing.location, here, min(q.radius_km, MAX_RADIUS_KM) * 1000))
        mode, city = "radius", None
    elif customer.city:
        distance = None
        stmt = stmt.add_columns(cast(None, Float).label("distance_m")).where(
            func.lower(MarketListing.city) == customer.city.lower())
        mode, city = "city", customer.city
    else:
        return SearchResult(mode="none", city=None, items=[], has_more=False)
    if q.category:
        stmt = stmt.where(MarketListing.category == q.category)
    if q.q:
        term = " ".join(q.q.split())[:60]
        if term:
            like = f"%{_like_escape(term)}%"
            stmt = stmt.where(or_(MarketListing.title.ilike(like, escape="\\"),
                                  MarketListing.brand.ilike(like, escape="\\"),
                                  MarketListing.model.ilike(like, escape="\\")))
    if q.min_price_paise is not None:
        stmt = stmt.where(MarketListing.price_paise >= q.min_price_paise)
    if q.max_price_paise is not None:
        stmt = stmt.where(MarketListing.price_paise <= q.max_price_paise)
    if q.society_only:
        if not customer.society_name:
            return SearchResult(mode=mode, city=city, items=[], has_more=False)
        stmt = stmt.where(func.lower(MarketListing.society_name) == customer.society_name.lower())
    order = {
        "near": [distance.asc()] if distance is not None else [],
        "price_low": [MarketListing.price_paise.asc()],
        "price_high": [MarketListing.price_paise.desc()],
    }.get(q.sort, [])
    stmt = stmt.order_by(*order, MarketListing.created_at.desc(), MarketListing.id)
    offset = max(0, min(q.offset, MAX_OFFSET))
    rows = db.execute(stmt.offset(offset).limit(PAGE_SIZE + 1)).all()
    return SearchResult(mode=mode, city=city, items=[(r[0], r[1]) for r in rows[:PAGE_SIZE]],
                        has_more=len(rows) > PAGE_SIZE and offset + PAGE_SIZE <= MAX_OFFSET)


# ---------- profile ----------

@dataclass
class PublicProfile:
    customer: Customer
    name: str
    sold_count: int
    active: list[MarketListing]


def public_profile(db: Session, customer_id: uuid.UUID) -> PublicProfile:
    customer = db.scalar(select(Customer).where(Customer.id == customer_id, Customer.deleted_at.is_(None)))
    user = db.get(User, customer.user_id) if customer else None
    if customer is None or user is None or user.deleted_at is not None or not (user.name or "").strip():
        raise NotFound("Profile not found")
    sold = db.scalar(select(func.count()).select_from(MarketListing).where(
        MarketListing.seller_customer_id == customer.id, MarketListing.status == MarketListingStatus.SOLD))
    active = list(db.scalars(select(MarketListing).where(
        MarketListing.seller_customer_id == customer.id, _live_filter(clock.now()),
    ).order_by(MarketListing.created_at.desc())))
    return PublicProfile(customer=customer, name=user.name.strip(), sold_count=sold, active=active)


def seller_card(db: Session, customer_id: uuid.UUID) -> dict:
    customer = db.get(Customer, customer_id)
    user = db.get(User, customer.user_id)
    return {"id": str(customer.id), "name": (user.name or "").strip(), "photo_url": photo_url(customer.avatar_photo_id),
            "city": customer.city, "member_since": customer.created_at}


def set_avatar(db: Session, user: User, photo_id: uuid.UUID | None) -> Customer:
    customer = _customer(db, user, lock=True)
    old = customer.avatar_photo_id
    if photo_id is not None:
        photo = db.get(MarketPhoto, photo_id)
        if photo is None or photo.owner_user_id != user.id or photo.purpose != MarketPhotoPurpose.AVATAR:
            raise DomainError("This photo cannot be used", code="photo_invalid")
        photo.attached_at = photo.attached_at or clock.now()
    customer.avatar_photo_id = photo_id
    db.flush()
    if old and old != photo_id:
        db.execute(delete(MarketPhoto).where(MarketPhoto.id == old))
    db.commit()
    return customer


def market_me(db: Session, user: User) -> dict:
    customer = _customer(db, user)
    return {"has_name": bool((user.name or "").strip()), "is_shop_owner": is_shop_owner(db, user.id), "active_count": _count_live(db, customer.id),
            "max_active": MAX_ACTIVE_LISTINGS, "photo_url": photo_url(customer.avatar_photo_id),
            "has_society": bool(customer.society_name), "city": customer.city, "customer_id": str(customer.id)}

