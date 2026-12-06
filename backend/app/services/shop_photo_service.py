"""Retailer photo upload (SPEC 4.2a).

The phone shrinks the photo first (1600 px, under 900 KB); the server re-encodes it as JPEG (which drops EXIF:
GPS, phone model) with the same code as marketplace photos. A shop or product may only use photos uploaded by
that same shop, and at most the plan's `max_photos`.
"""
import uuid
from datetime import timedelta

from sqlalchemy import String, cast, delete, exists, literal, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import DomainError, NotFound
from app.models import Product, Retailer, ShopPhoto
from app.services import plan_service
from app.services.market_service import process_photo

from app.schemas.retailer import OWN_PHOTO_URL as OWN_URL

URL_PREFIX = "/api/v1/retailers/media/"


def photo_url(photo_id: uuid.UUID) -> str:
    return f"{URL_PREFIX}{photo_id}.jpg"


def upload(db: Session, retailer: Retailer, raw: bytes) -> ShopPhoto:
    data, w, h = process_photo(raw)
    photo = ShopPhoto(retailer_id=retailer.id, data=data, width=w, height=h, size_bytes=len(data))
    db.add(photo)
    db.commit()
    return photo


def servable(db: Session, photo_id: uuid.UUID) -> bytes:
    photo = db.get(ShopPhoto, photo_id)
    if photo is None:
        raise NotFound("Photo not found")
    return photo.data


def check_photos(db: Session, retailer: Retailer | None, photos: list[str] | None) -> None:
    """Raise unless every uploaded photo belongs to this shop and the list fits the plan's photo limit."""
    if not photos:
        return
    if len(set(photos)) != len(photos):
        raise DomainError("The same photo is added twice", code="photo_duplicate")
    if retailer is not None:
        limit = plan_service.photo_features(db, retailer).max_photos
    else:
        limit = plan_service.photo_features_for_new_shop(db).max_photos
    if len(photos) > limit:
        raise DomainError(f"Your plan allows {limit} photos", code="photo_limit")
    ids = [uuid.UUID(m.group(1)) for u in photos if (m := OWN_URL.match(u))]
    if not ids:
        return
    owned = set() if retailer is None else set(db.scalars(
        select(ShopPhoto.id).where(ShopPhoto.id.in_(ids), ShopPhoto.retailer_id == retailer.id)))
    if owned != set(ids):
        raise DomainError("Use photos uploaded from your own shop", code="photo_not_yours")


def visible(photos: list[str], max_photos: int | None) -> list[str]:
    """After a plan downgrade, customers see only the first max_photos (nothing is deleted). Old links to other
    websites are never shown (audit P5-03)."""
    photos = [u for u in photos or [] if OWN_URL.match(u)]
    return photos[:max_photos] if max_photos is not None else photos


ORPHAN_AFTER = timedelta(days=1)


def delete_orphans(db: Session) -> int:
    """Daily job (audit P7-01): an upload used by neither its shop nor any of that shop's products (hidden and
    removed products included, so nothing that may come back loses its photo) is deleted once it is a day old."""
    url = literal(URL_PREFIX) + cast(ShopPhoto.id, String) + literal(".jpg")
    used_by_shop = exists().where(Retailer.id == ShopPhoto.retailer_id, Retailer.photos.has_key(url))
    used_by_product = exists().where(Product.retailer_id == ShopPhoto.retailer_id, Product.photos.has_key(url))
    n = db.execute(delete(ShopPhoto).where(ShopPhoto.created_at < clock.now() - ORPHAN_AFTER,
                                           ~used_by_shop, ~used_by_product)
                   .execution_options(synchronize_session=False)).rowcount
    db.commit()
    return n
