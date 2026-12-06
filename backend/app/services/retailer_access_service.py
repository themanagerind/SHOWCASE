"""Who is a retailer (owner decision 2026-12-06).

Everyone signs up as a normal user. Only a SUPER_ADMIN makes a user a retailer ("upgrade"); from then on that phone
logs in to its RETAILER account and lands on the retailer dashboard. The customer data (points, history) stays saved
but is not used while the person is a retailer. The admin can take the role back: the shop is SUSPENDED (hidden,
nothing deleted) and the person logs in as a normal user again.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import Conflict, NotFound
from app.models import AdminUser, Booking, Customer, MarketListing, Retailer, User
from app.models.enums import AccountType, BookingStatus, MarketListingStatus, ShopApproval
from app.services import auth_service, plan_service, subscription_service


def _customer(db: Session, customer_id) -> tuple[Customer, User]:
    pair = db.execute(select(Customer, User).join(User, User.id == Customer.user_id).where(
        Customer.id == customer_id, Customer.deleted_at.is_(None), User.deleted_at.is_(None))).first()
    if pair is None:
        raise NotFound("User not found")
    return pair[0], pair[1]


def _shop_user(db: Session, phone: str) -> User | None:
    return db.scalar(select(User).where(User.phone == phone, User.account_type == AccountType.RETAILER))


def is_retailer(db: Session, phone: str) -> bool:
    u = _shop_user(db, phone)
    return u is not None and u.retailer_granted_at is not None


def blockers(db: Session, customer: Customer, user: User) -> list[str]:
    """Reasons the upgrade cannot happen yet (codes)."""
    out = []
    if user.admin is not None and user.admin.is_active:
        out.append("is_admin")
    if db.scalar(select(func.count()).select_from(Booking).where(
            Booking.customer_id == customer.id, Booking.status == BookingStatus.RESERVED)):
        out.append("open_bookings")
    if db.scalar(select(func.count()).select_from(MarketListing).where(
            MarketListing.seller_customer_id == customer.id, MarketListing.status == MarketListingStatus.ACTIVE,
            MarketListing.expires_at > clock.now())):
        out.append("active_listings")
    return out


_MESSAGES = {
    "is_admin": "An admin cannot be made a retailer",
    "open_bookings": "This user has open bookings; they must be closed first",
    "active_listings": "This user has items for sale in the marketplace; they must be removed or sold first",
}


def grant(db: Session, admin: AdminUser, customer_id) -> User:
    customer, user = _customer(db, customer_id)
    shop_user = _shop_user(db, user.phone)
    if shop_user is not None and shop_user.retailer_granted_at is not None:
        raise Conflict("This user is already a retailer", code="already_retailer")
    problems = blockers(db, customer, user)
    if problems:
        raise Conflict(_MESSAGES[problems[0]], code=f"upgrade_{problems[0]}")
    if shop_user is None:
        shop_user = User(phone=user.phone, name=user.name, preferred_language=user.preferred_language,
                         account_type=AccountType.RETAILER)
        db.add(shop_user)
        db.flush()
    shop_user.retailer_granted_at, shop_user.is_active = clock.now(), True
    shop = db.scalar(select(Retailer).where(Retailer.user_id == shop_user.id, Retailer.deleted_at.is_(None)))
    if shop is not None and shop.approval_status != ShopApproval.APPROVED:
        shop.approval_status, shop.rejection_reason = ShopApproval.APPROVED, None
        shop.reviewed_at, shop.reviewed_by_admin_id = clock.now(), admin.id
        if plan_service.get_live_subscription(db, shop.id) is None:
            subscription_service.start_trial_if_enabled(db, shop)
    auth_service.revoke_all_sessions(db, user.id)  # next login opens the retailer dashboard
    subscription_service.audit(db, admin, "retailer_granted", retailer_id=shop.id if shop else None,
                               new={"user_id": str(user.id), "customer_id": str(customer.id)})
    db.commit()
    return shop_user


def revoke(db: Session, admin: AdminUser, customer_id) -> None:
    customer, user = _customer(db, customer_id)
    shop_user = _shop_user(db, user.phone)
    if shop_user is None or shop_user.retailer_granted_at is None:
        raise Conflict("This user is not a retailer", code="not_retailer")
    shop_user.retailer_granted_at = None
    shop = db.scalar(select(Retailer).where(Retailer.user_id == shop_user.id, Retailer.deleted_at.is_(None)))
    if shop is not None:
        shop.approval_status, shop.reviewed_at, shop.reviewed_by_admin_id = ShopApproval.SUSPENDED, clock.now(), admin.id
    auth_service.revoke_all_sessions(db, shop_user.id)
    subscription_service.audit(db, admin, "retailer_revoked", retailer_id=shop.id if shop else None,
                               new={"user_id": str(user.id), "customer_id": str(customer.id)})
    db.commit()
