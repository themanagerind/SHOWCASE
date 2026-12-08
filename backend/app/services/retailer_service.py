import re

from geoalchemy2.elements import WKTElement
from geoalchemy2.shape import to_shape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, DomainError, Forbidden, NotFound
from app.models import AdminUser, Retailer, User
from app.models.enums import AccountType, ShopApproval
from app.services import plan_service

SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,58})[a-z0-9]$")
# Every top-level frontend route must be here, or a shop link would open that page (tests check frontend/app).
RESERVED_SLUGS = {
    "welcome", "retailer", "favourites", "profile", "offline", "manifest", "sw", "icon", "icons", "events",
    "me", "api", "admin", "app", "login", "logo", "logos", "logout", "signup", "auth", "settings", "shops", "shop", "retailers",
    "discover", "search", "credits", "wallet", "bookings", "orders", "help", "market", "about", "terms", "privacy", "static", "_next",
    "screenshots", "robots", "sitemap", "not-found", "dashboard", "partner-types",
}


def normalize_city(city: str) -> str:
    return " ".join(city.strip().lower().split())


def validate_slug(slug: str) -> str:
    slug = slug.strip().lower()
    if not SLUG_RE.match(slug) or "--" in slug:
        raise DomainError("Slug must be 3-60 chars: a-z, 0-9 and single hyphens", code="invalid_slug")
    if slug in RESERVED_SLUGS:
        raise DomainError("This shop link is reserved", code="slug_reserved")
    return slug


def to_point(lat: float, lng: float) -> WKTElement:
    return WKTElement(f"POINT({lng} {lat})", srid=4326)


def lat_lng(retailer: Retailer) -> tuple[float, float]:
    p = to_shape(retailer.location)
    return p.y, p.x


def owned_by_person(db: Session, retailer: Retailer, user_id) -> bool:
    """True when `user_id` belongs to the shop's owner: their retailer account or their customer account with the
    same phone (one person, two separate accounts; owner decision 2026-12-06). Blocks self-dealing."""
    phones = db.scalars(select(User.phone).where(User.id.in_([retailer.user_id, user_id]))).all()
    return retailer.user_id == user_id or (len(phones) == 2 and phones[0] == phones[1])


def require_retailer_account(user: User) -> None:
    if user.account_type != AccountType.RETAILER or user.retailer_granted_at is None:
        raise Forbidden("Log in as a shop owner to manage a shop", code="retailer_account_only")


def get_by_user(db: Session, user: User) -> Retailer:
    require_retailer_account(user)
    retailer = db.scalar(select(Retailer).where(Retailer.user_id == user.id, Retailer.deleted_at.is_(None)))
    if retailer is None:
        raise NotFound("You do not have a shop yet", code="no_shop")
    return retailer


def _slug_taken(db: Session, slug: str) -> bool:
    return db.scalar(select(Retailer.id).where(Retailer.slug == slug)) is not None


def create(db: Session, user: User, data: dict) -> Retailer:
    from app.services import shop_photo_service

    shop_photo_service.check_photos(db, None, data.get("photos"))
    """Only a person a SUPER_ADMIN made a retailer gets here. The shop is ready but not online (PENDING) until the
    SUPER_ADMIN switches on Go live; the free trial starts then (owner decisions 2026-12-06)."""
    require_retailer_account(user)
    # SPEC: one phone number = one shop.
    if db.scalar(select(Retailer.id).where(Retailer.user_id == user.id)) is not None:
        raise Conflict("This phone number already has a shop", code="shop_exists")
    slug = validate_slug(data.pop("slug"))
    if _slug_taken(db, slug):
        raise Conflict("This shop link is already taken", code="slug_taken")
    lat, lng = data.pop("lat"), data.pop("lng")
    data["city"] = normalize_city(data["city"])
    if data.get("partner_type_id") is not None:
        from app.services import partner_type_service

        partner_type_service.check_choice(db, None, data["partner_type_id"])
    retailer = Retailer(user_id=user.id, slug=slug, location=to_point(lat, lng), **data)
    retailer.approval_status = ShopApproval.PENDING
    db.add(retailer)
    db.commit()
    db.refresh(user)
    return retailer


def require_approved(retailer: Retailer) -> None:
    if retailer.approval_status != ShopApproval.APPROVED:
        raise Forbidden("Your shop is waiting for approval", code="shop_not_approved")


def approve(db: Session, admin: AdminUser, retailer: Retailer, action: str = "shop_approved") -> Retailer:
    """Platform owner approves: the shop can go online, and the free trial (if enabled) starts now."""
    from app.services import subscription_service

    if retailer.approval_status == ShopApproval.APPROVED:
        raise Conflict("This shop is already live", code="already_approved")
    if retailer.approval_status == ShopApproval.SUSPENDED:  # brought back only with "Make retailer" on the user
        raise Conflict("This Partner was removed; make the user a Partner again", code="shop_suspended")
    old = retailer.approval_status.value
    retailer.approval_status, retailer.rejection_reason = ShopApproval.APPROVED, None
    retailer.reviewed_at, retailer.reviewed_by_admin_id = clock.now(), admin.id
    if plan_service.get_live_subscription(db, retailer.id) is None:
        subscription_service.start_trial_if_enabled(db, retailer)
    subscription_service.audit(db, admin, action, retailer_id=retailer.id,
                               old={"approval": old}, new={"approval": "APPROVED"})
    db.commit()
    return retailer


def set_live(db: Session, admin: AdminUser, retailer: Retailer, live: bool) -> Retailer:
    """Go live ON/OFF by the SUPER_ADMIN, any time (owner decisions 2026-12-06). ON puts the shop online and starts
    the free trial the first time; OFF hides it (back to waiting for Go live), nothing is deleted."""
    if live:
        return approve(db, admin, retailer, action="shop_live_on")
    if retailer.approval_status != ShopApproval.APPROVED:
        raise Conflict("This shop is not live", code="not_live")
    from app.services import subscription_service

    retailer.approval_status = ShopApproval.PENDING
    retailer.reviewed_at, retailer.reviewed_by_admin_id = clock.now(), admin.id
    subscription_service.audit(db, admin, "shop_live_off", retailer_id=retailer.id,
                               old={"approval": "APPROVED"}, new={"approval": "PENDING"})
    db.commit()
    return retailer


def reject(db: Session, admin: AdminUser, retailer: Retailer, reason: str) -> Retailer:
    if retailer.approval_status != ShopApproval.PENDING:
        raise Conflict("Only a shop waiting for approval can be rejected", code="not_pending")
    reason = " ".join(reason.split())
    if len(reason) < 3:
        raise DomainError("Give a reason", code="reason_required")
    retailer.approval_status, retailer.rejection_reason = ShopApproval.REJECTED, reason[:300]
    retailer.reviewed_at, retailer.reviewed_by_admin_id = clock.now(), admin.id
    from app.services import subscription_service

    subscription_service.audit(db, admin, "shop_rejected", retailer_id=retailer.id, old={"approval": "PENDING"},
                               new={"approval": "REJECTED", "reason": retailer.rejection_reason})
    db.commit()
    return retailer


def resubmit(db: Session, retailer: Retailer) -> Retailer:
    """After fixing what the admin asked for, a rejected shop asks for approval again."""
    if retailer.approval_status != ShopApproval.REJECTED:
        raise Conflict("Only a rejected shop can be sent again", code="not_rejected")
    retailer.approval_status = ShopApproval.PENDING
    db.commit()
    return retailer


def update(db: Session, retailer: Retailer, data: dict) -> Retailer:
    from app.services import shop_photo_service

    if "photos" in data:
        shop_photo_service.check_photos(db, retailer, data["photos"])
    if "slug" in data:
        slug = validate_slug(data.pop("slug"))
        if slug != retailer.slug:
            if _slug_taken(db, slug):
                raise Conflict("This shop link is already taken", code="slug_taken")
            retailer.slug = slug
    lat, lng = data.pop("lat", None), data.pop("lng", None)
    if (lat is None) != (lng is None):
        raise DomainError("lat and lng must be updated together", code="invalid_location")
    if lat is not None:
        retailer.location = to_point(lat, lng)
    if "city" in data:
        data["city"] = normalize_city(data["city"])
    if "partner_type_id" in data:
        from app.services import partner_type_service

        partner_type_service.check_choice(db, retailer, data["partner_type_id"])
    for key, value in data.items():
        setattr(retailer, key, value)
    db.commit()
    return retailer


def get_public(db: Session, slug: str) -> Retailer:
    """Public storefront: only shops with a TRIAL/ACTIVE/GRACE subscription are visible (no free plan)."""
    retailer = db.scalar(select(Retailer).where(Retailer.slug == slug.lower(), Retailer.deleted_at.is_(None),
                                                Retailer.approval_status == ShopApproval.APPROVED))
    if retailer is None or plan_service.get_live_subscription(db, retailer.id) is None:
        raise NotFound("Shop not found")
    return retailer
