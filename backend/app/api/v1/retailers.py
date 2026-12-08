import io
import uuid
from urllib.parse import quote

import qrcode
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from redis import Redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock, rate_limit
from app.core.config import get_settings
from app.core.redis import get_redis
from app.core.dependencies import get_current_retailer, get_current_user, require_plan, require_plan_or_pending
from app.db.session import get_db
from app.models import PartnerType, Retailer, Subscription, User
from app.models.enums import ShopApproval
from app.schemas.retailer import (
    KeepIn,
    PartnerTypeOut,
    PhotoOut,
    ProductCreate,
    ProductOut,
    ProductUpdate,
    RetailerCreate,
    RetailerOwnerOut,
    RetailerPublicOut,
    RetailerUpdate,
    ShareOut,
    StorefrontOut,
    SwapIn,
    SwapOut,
)
from app.services import customer_service, partner_type_service, plan_service, product_service, retailer_service, shop_photo_service

router = APIRouter(prefix="/retailers", tags=["retailers"])


def _share_link(retailer: Retailer, source: str) -> str:
    return f"{get_settings().public_base_url}/{retailer.slug}?src={source}"


def wa_url(number: str | None) -> str | None:
    if not number:
        return None
    digits = "".join(ch for ch in number if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    return f"https://wa.me/{digits}"


def _public_out(retailer: Retailer, max_photos: int | None = None) -> RetailerPublicOut:
    lat, lng = retailer_service.lat_lng(retailer)
    return RetailerPublicOut(
        slug=retailer.slug, shop_name=retailer.shop_name, category=retailer.category,
        description=retailer.description, photos=shop_photo_service.visible(retailer.photos, max_photos), address_line=retailer.address_line,
        city=retailer.city, state=retailer.state, pincode=retailer.pincode, lat=lat, lng=lng,
        timings=retailer.timings, phone=retailer.phone, whatsapp_number=retailer.whatsapp_number,
        whatsapp_url=wa_url(retailer.whatsapp_number), payment_link=retailer.payment_link, upi_id=retailer.upi_id,
        rating_avg=float(retailer.rating_avg), rating_count=retailer.rating_count,
    )


def _owner_out(db: Session, retailer: Retailer) -> RetailerOwnerOut:
    sub = plan_service.get_live_subscription(db, retailer.id)
    features = plan_service.PlanFeatures.from_plan(sub.plan) if sub else None
    pending = retailer.approval_status != ShopApproval.APPROVED
    product_limits = plan_service.product_features(db, retailer) if pending and sub is None else features
    locked = product_service.is_locked(retailer, features, clock.now()) if retailer.first_swap_done else False
    pt = db.get(PartnerType, retailer.partner_type_id) if retailer.partner_type_id else None
    return RetailerOwnerOut(
        **_public_out(retailer).model_dump(),
        id=retailer.id,
        plan_code=features.code if features else None, subscription_status=sub.status.value if sub else None,
        products_locked_until=retailer.products_locked_until if locked else None,
        can_change_products_now=product_limits is not None and not locked,
        swap_locks=features.weekly_swap if features else True,
        first_listing_free=not retailer.first_swap_done,
        active_products=product_service.active_count(db, retailer.id),
        max_photos=plan_service.photo_features(db, retailer).max_photos,
        max_products=product_limits.max_products if product_limits else None,
        customers_count=customer_service.count_customers(db, retailer),
        share_link=_share_link(retailer, "link"),
        plan_expired=sub is None and db.scalar(select(Subscription.id).where(Subscription.retailer_id == retailer.id)) is not None,
        approval_status=retailer.approval_status.value, rejection_reason=retailer.rejection_reason,
        deletion_requested_at=retailer.deletion_requested_at, partner_type_id=retailer.partner_type_id,
        partner_type_code=pt.code if pt else None, partner_type_name=pt.name if pt else None,
    )


def _dump(model) -> dict:
    data = model.model_dump(exclude_unset=True)
    if data.get("payment_link") is not None:
        data["payment_link"] = str(data["payment_link"])
    return data


@router.post("", response_model=RetailerOwnerOut, status_code=201)
def create_shop(body: RetailerCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = body.model_dump()
    if data.get("payment_link") is not None:
        data["payment_link"] = str(data["payment_link"])
    return _owner_out(db, retailer_service.create(db, user, data))


@router.get("/me", response_model=RetailerOwnerOut)
def my_shop(retailer: Retailer = Depends(get_current_retailer), db: Session = Depends(get_db)):
    return _owner_out(db, retailer)


@router.patch("/me", response_model=RetailerOwnerOut)
def update_shop(body: RetailerUpdate, retailer: Retailer = Depends(get_current_retailer), db: Session = Depends(get_db)):
    return _owner_out(db, retailer_service.update(db, retailer, _dump(body)))


@router.post("/me/resubmit", response_model=RetailerOwnerOut)
def resubmit(retailer: Retailer = Depends(get_current_retailer), db: Session = Depends(get_db)):
    """A rejected shop, after fixing its details, asks the platform owner for approval again."""
    return _owner_out(db, retailer_service.resubmit(db, retailer))


@router.post("/me/deletion-request", response_model=RetailerOwnerOut)
def request_deletion(retailer: Retailer = Depends(get_current_retailer), db: Session = Depends(get_db)):
    """DPDP (audit P6-01): a shop cannot delete itself (owner decision 2026-12-06); it asks, a SUPER_ADMIN acts."""
    if retailer.deletion_requested_at is None:
        retailer.deletion_requested_at = clock.now()
        db.commit()
    return _owner_out(db, retailer)


@router.delete("/me/deletion-request", response_model=RetailerOwnerOut)
def cancel_deletion_request(retailer: Retailer = Depends(get_current_retailer), db: Session = Depends(get_db)):
    retailer.deletion_requested_at = None
    db.commit()
    return _owner_out(db, retailer)


@router.get("/me/share", response_model=ShareOut)
def share(retailer: Retailer = Depends(require_plan())):  # closed while expired (SPEC 5)
    link = _share_link(retailer, "link")
    text = f"{retailer.shop_name} is now online! See our products: {link}"
    return ShareOut(
        link=link, qr_link=_share_link(retailer, "qr"),
        whatsapp_share_url=f"https://wa.me/?text={quote(text)}", qr_png_url="/api/v1/retailers/me/qr",
    )


@router.get("/me/qr", response_class=Response, responses={200: {"content": {"image/png": {}}}})
def qr_png(retailer: Retailer = Depends(require_plan())):
    buf = io.BytesIO()
    qrcode.make(_share_link(retailer, "qr"), box_size=10, border=2).save(buf, format="PNG")
    return Response(
        buf.getvalue(), media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{retailer.slug}-qr.png"'},
    )


@router.get("/me/products", response_model=list[ProductOut])
def my_products(retailer: Retailer = Depends(require_plan_or_pending()), db: Session = Depends(get_db)):
    return product_service.list_own(db, retailer)


@router.post("/me/products", response_model=ProductOut, status_code=201)
def add_product(
    body: ProductCreate,
    retailer: Retailer = Depends(get_current_retailer),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return product_service.add_product(db, retailer, user, body.model_dump())


@router.patch("/me/products/{product_id}", response_model=ProductOut)
def edit_product(
    product_id: uuid.UUID, body: ProductUpdate,
    retailer: Retailer = Depends(require_plan_or_pending()), db: Session = Depends(get_db),  # closed while expired (SPEC 5)
):
    return product_service.edit_product(db, retailer, product_id, body.model_dump(exclude_unset=True))


@router.delete("/me/products/{product_id}", status_code=204)
def remove_product(
    product_id: uuid.UUID,
    retailer: Retailer = Depends(get_current_retailer),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product_service.remove_product(db, retailer, user, product_id)


@router.post("/me/products/swap", response_model=SwapOut)
def swap_products(
    body: SwapIn,
    retailer: Retailer = Depends(get_current_retailer),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    record = product_service.swap(db, retailer, user, body.remove, [p.model_dump() for p in body.add])
    return SwapOut(
        added_product_ids=record.added_product_ids, removed_product_ids=record.removed_product_ids,
        locked_until=record.locked_until,
    )


@router.post("/me/products/keep", status_code=204)
def keep_products(body: KeepIn, retailer: Retailer = Depends(get_current_retailer), db: Session = Depends(get_db)):
    product_service.keep_products(db, retailer, body.keep)


@router.post("/me/photos", response_model=PhotoOut, status_code=201)
async def upload_photo(request: Request, retailer: Retailer = Depends(get_current_retailer),
                       db: Session = Depends(get_db), redis: Redis = Depends(get_redis)):
    """Raw image body (Content-Type image/jpeg|png|webp), at most 1 MB — the app shrinks photos before upload."""
    rate_limit.hit(redis, "shop_photo", str(retailer.id), 60, 3600)
    photo = shop_photo_service.upload(db, retailer, await request.body())
    return PhotoOut(id=str(photo.id), url=shop_photo_service.photo_url(photo.id))


@router.get("/media/{photo_id}.jpg")
def media(photo_id: uuid.UUID, db: Session = Depends(get_db)):
    return Response(content=shop_photo_service.servable(db, photo_id), media_type="image/jpeg", headers={
        "Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})


@router.get("/partner-types", response_model=list[PartnerTypeOut])
def partner_types(db: Session = Depends(get_db)):
    """The types a Partner can choose (hidden ones left out). Must stay above /{slug}."""
    return [PartnerTypeOut(id=t.id, code=t.code, name=t.name)
            for t in partner_type_service.list_types(db, active_only=True)]


@router.get("/{slug}", response_model=StorefrontOut)
def storefront(slug: str, db: Session = Depends(get_db)):
    retailer = retailer_service.get_public(db, slug)
    limit = plan_service.photo_features(db, retailer).max_photos
    products = [ProductOut.model_validate(p).model_copy(update={"photos": shop_photo_service.visible(p.photos, limit)})
                for p in product_service.list_public(db, retailer)]
    return StorefrontOut(shop=_public_out(retailer, limit), products=products)
