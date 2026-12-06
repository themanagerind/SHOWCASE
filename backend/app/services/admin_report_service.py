"""Admin overview reports and the customer list (owner request 2026-12-06). Read only.

Phone numbers: a SUPER_ADMIN sees full numbers and every such view is written to the audit log; SUPPORT sees them
masked (DPDP). Days and months are counted in Indian time.
"""
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import distinct, func, or_, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.dates import IST
from app.core.errors import NotFound
from app.models import (
    AdminUser,
    Booking,
    Customer,
    Plan,
    Retailer,
    RetailerCustomer,
    Subscription,
    SubscriptionPayment,
    User,
)
from app.models.enums import (
    LIVE_SUBSCRIPTION_STATUSES,
    AccountType,
    AdminRole,
    BookingStatus,
    MarketListingStatus,
    ShopApproval,
    SignupSource,
    SubscriptionPaymentStatus,
    SubscriptionStatus,
    WalletOwnerType,
)
from app.models.market import MarketListing
from app.models.wallet import Wallet
from app.services import subscription_service
from app.services.customer_service import mask_phone


def _ist_midnight(now: datetime) -> datetime:
    local = now.astimezone(IST)
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


def _month_start(now: datetime, months_back: int = 0) -> datetime:
    local = _ist_midnight(now).replace(day=1)
    for _ in range(months_back):
        local = (local - timedelta(days=1)).replace(day=1)
    return local


def overview(db: Session) -> dict:
    now = clock.now()
    today = _ist_midnight(now)
    count = lambda q: db.scalar(q) or 0  # noqa: E731

    customers = select(func.count()).select_from(Customer).join(User, User.id == Customer.user_id).where(
        Customer.deleted_at.is_(None), User.deleted_at.is_(None))
    users = {
        "total": count(customers),
        "today": count(customers.where(Customer.created_at >= today)),
        "last_7_days": count(customers.where(Customer.created_at >= today - timedelta(days=6))),
        "last_30_days": count(customers.where(Customer.created_at >= today - timedelta(days=29))),
        "from_the_manager": count(customers.where(Customer.signup_source == SignupSource.THE_MANAGER)),
    }

    shops_q = select(Retailer.approval_status, func.count()).where(Retailer.deleted_at.is_(None)).group_by(
        Retailer.approval_status)
    by_approval = {s.value: 0 for s in ShopApproval} | {s.value: n for s, n in db.execute(shops_q)}
    live_by_plan = dict(db.execute(
        select(Plan.code, func.count()).join(Subscription, Subscription.plan_id == Plan.id)
        .join(Retailer, Retailer.id == Subscription.retailer_id)
        .where(Subscription.status.in_(LIVE_SUBSCRIPTION_STATUSES), Retailer.deleted_at.is_(None),
               Retailer.approval_status == ShopApproval.APPROVED)
        .group_by(Plan.code)).all())
    shops = {
        "total": sum(by_approval.values()),
        "approved": by_approval["APPROVED"],
        "pending": by_approval["PENDING"],
        "rejected": by_approval["REJECTED"],
        "live_by_plan": {code: live_by_plan.get(code, 0) for code in ("BASIC", "PRO", "PREMIUM")},
        "on_trial": count(select(func.count()).select_from(Subscription).where(
            Subscription.status == SubscriptionStatus.TRIAL)),
        "expired": count(select(func.count()).select_from(Subscription).where(
            Subscription.status == SubscriptionStatus.EXPIRED)),
        "new_last_30_days": count(select(func.count()).select_from(Retailer).where(
            Retailer.deleted_at.is_(None), Retailer.created_at >= today - timedelta(days=29))),
    }

    oldest = db.scalar(select(func.min(Retailer.created_at)).where(
        Retailer.approval_status == ShopApproval.PENDING, Retailer.deleted_at.is_(None)))
    approvals = {"pending": by_approval["PENDING"], "oldest_waiting_since": oldest,
                 # shops that asked to delete their account (DPDP, audit P6-01); a SUPER_ADMIN handles them
                 "deletion_requests": count(select(func.count()).select_from(Retailer).where(
                     Retailer.deleted_at.is_(None), Retailer.deletion_requested_at.is_not(None)))}

    paid = select(func.coalesce(func.sum(SubscriptionPayment.amount_paise), 0)).where(
        SubscriptionPayment.status == SubscriptionPaymentStatus.PAID)
    this_month, last_month = _month_start(now), _month_start(now, 1)
    revenue = {
        "this_month_paise": count(paid.where(SubscriptionPayment.paid_at >= this_month)),
        "last_month_paise": count(paid.where(SubscriptionPayment.paid_at >= last_month,
                                             SubscriptionPayment.paid_at < this_month)),
        "total_paise": count(paid),
        "online_total_paise": count(paid.where(SubscriptionPayment.gateway != "manual")),
        "manual_total_paise": count(paid.where(SubscriptionPayment.gateway == "manual")),
        "payments_this_month": count(select(func.count()).select_from(SubscriptionPayment).where(
            SubscriptionPayment.status == SubscriptionPaymentStatus.PAID, SubscriptionPayment.paid_at >= this_month)),
    }

    live = (MarketListing.status == MarketListingStatus.ACTIVE) & (MarketListing.expires_at > now)
    marketplace = {
        "active_items": count(select(func.count()).select_from(MarketListing).where(live)),
        "sold_total": count(select(func.count()).select_from(MarketListing).where(
            MarketListing.status == MarketListingStatus.SOLD)),
        "sold_last_30_days": count(select(func.count()).select_from(MarketListing).where(
            MarketListing.status == MarketListingStatus.SOLD, MarketListing.sold_at >= today - timedelta(days=29))),
        "listed_last_30_days": count(select(func.count()).select_from(MarketListing).where(
            MarketListing.created_at >= today - timedelta(days=29))),
        "active_sellers": count(select(func.count(distinct(MarketListing.seller_customer_id))).where(live)),
    }
    return {"generated_at": now, "approvals": approvals, "users": users, "shops": shops, "revenue": revenue,
            "marketplace": marketplace}


# --- customers ---------------------------------------------------------------------------------------------------

@dataclass
class CustomerRow:
    id: uuid.UUID
    name: str | None
    phone: str
    city: str | None
    pincode: str | None
    joined_at: datetime
    signup_source: str
    shops_joined: int
    bookings: int
    wallet_paise: int
    has_shop_account: bool


def _phone(admin: AdminUser, phone: str) -> str:
    return phone if admin.role == AdminRole.SUPER_ADMIN else mask_phone(phone)


def _rows(db: Session, admin: AdminUser, pairs: list[tuple[Customer, User]]) -> list[CustomerRow]:
    ids = [c.id for c, _ in pairs]
    if not ids:
        return []
    joined = dict(db.execute(select(RetailerCustomer.customer_id, func.count()).where(
        RetailerCustomer.customer_id.in_(ids)).group_by(RetailerCustomer.customer_id)).all())
    bookings = dict(db.execute(select(Booking.customer_id, func.count()).where(
        Booking.customer_id.in_(ids)).group_by(Booking.customer_id)).all())
    wallets = dict(db.execute(select(Wallet.owner_id, Wallet.balance_paise).where(
        Wallet.owner_type == WalletOwnerType.CUSTOMER, Wallet.owner_id.in_(ids))).all())
    phones = [u.phone for _, u in pairs]
    shop_phones = set(db.scalars(select(User.phone).where(  # made a retailer by the SUPER_ADMIN
        User.account_type == AccountType.RETAILER, User.phone.in_(phones), User.retailer_granted_at.is_not(None))))
    return [CustomerRow(id=c.id, name=u.name, phone=_phone(admin, u.phone), city=c.city, pincode=c.pincode,
                        joined_at=c.created_at, signup_source=c.signup_source.value, shops_joined=joined.get(c.id, 0),
                        bookings=bookings.get(c.id, 0), wallet_paise=wallets.get(c.id, 0),
                        has_shop_account=u.phone in shop_phones)
            for c, u in pairs]


def list_customers(db: Session, admin: AdminUser, q: str | None, limit: int, offset: int) -> tuple[int, list[CustomerRow]]:
    base = (select(Customer, User).join(User, User.id == Customer.user_id)
            .where(Customer.deleted_at.is_(None), User.deleted_at.is_(None)))
    if q and q.strip():
        from app.services.discovery_service import _like_escape

        term = q.strip()
        like = f"%{_like_escape(term.lower())}%"
        digits = "".join(ch for ch in term if ch.isdigit())
        conds = [func.lower(User.name).like(like, escape="\\"), Customer.city.like(like, escape="\\"),
                 Customer.pincode == term]
        if len(digits) >= 4 and admin.role == AdminRole.SUPER_ADMIN:  # SUPPORT cannot find people by number
            conds.append(User.phone.like(f"%{digits}%"))
        base = base.where(or_(*conds))
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    pairs = [(c, u) for c, u in db.execute(base.order_by(Customer.created_at.desc(), Customer.id)
                                             .limit(limit).offset(offset)).all()]
    rows = _rows(db, admin, pairs)
    if admin.role == AdminRole.SUPER_ADMIN and rows:
        subscription_service.audit(db, admin, "customers_viewed", new={
            "query": (q or "").strip()[:60], "offset": offset, "count": len(rows)})
        db.commit()
    return total, rows


def customer_detail(db: Session, admin: AdminUser, customer_id: uuid.UUID) -> dict:
    pair = db.execute(select(Customer, User).join(User, User.id == Customer.user_id).where(
        Customer.id == customer_id, Customer.deleted_at.is_(None))).first()
    if pair is None:
        raise NotFound("Customer not found")
    customer, user = pair
    row = _rows(db, admin, [(customer, user)])[0]
    shops = db.execute(select(Retailer.slug, Retailer.shop_name, RetailerCustomer.source, RetailerCustomer.is_favourite,
                              RetailerCustomer.created_at)
                       .join(RetailerCustomer, RetailerCustomer.retailer_id == Retailer.id)
                       .where(RetailerCustomer.customer_id == customer.id)
                       .order_by(RetailerCustomer.created_at.desc()).limit(50)).all()
    bookings = db.execute(select(Booking.booking_no, Booking.product_name, Booking.status, Booking.price_paise,
                                 Booking.discount_paise, Booking.created_at, Retailer.shop_name)
                          .join(Retailer, Retailer.id == Booking.retailer_id)
                          .where(Booking.customer_id == customer.id)
                          .order_by(Booking.created_at.desc()).limit(20)).all()
    now = clock.now()
    listings = db.execute(select(MarketListing.status, MarketListing.expires_at)
                          .where(MarketListing.seller_customer_id == customer.id)).all()
    from app.services import retailer_access_service

    shop = db.execute(select(Retailer.id, Retailer.slug, Retailer.shop_name, Retailer.approval_status)
                      .join(User, User.id == Retailer.user_id)
                      .where(User.phone == user.phone, User.account_type == AccountType.RETAILER,
                             Retailer.deleted_at.is_(None))).first()
    retailer = {
        "is_retailer": row.has_shop_account,
        "shop": {"id": shop[0], "slug": shop[1], "shop_name": shop[2], "approval_status": shop[3].value} if shop else None,
        "blockers": [] if row.has_shop_account else retailer_access_service.blockers(db, customer, user),
    }
    if admin.role == AdminRole.SUPER_ADMIN:
        subscription_service.audit(db, admin, "customer_viewed", new={"customer_id": str(customer.id)})
        db.commit()
    return {
        "retailer": retailer,
        "customer": row,
        "contact_consent": customer.contact_consent,
        "language": user.preferred_language,
        "last_login_at": user.last_login_at,
        "shops": [{"slug": s, "shop_name": n, "source": src.value, "is_favourite": fav, "joined_at": at}
                  for s, n, src, fav, at in shops],
        "bookings": [{"booking_no": no, "product_name": p, "status": st.value, "price_paise": pr,
                      "discount_paise": d, "created_at": at, "shop_name": sn}
                     for no, p, st, pr, d, at, sn in bookings],
        "market": {
            "active": sum(1 for st, exp in listings if st == MarketListingStatus.ACTIVE and exp > now),
            "sold": sum(1 for st, _ in listings if st == MarketListingStatus.SOLD),
        },
    }


def shop_stats(db: Session, retailer: Retailer) -> dict:
    """Activity numbers on the admin's shop page."""
    from app.services import customer_service, product_service

    by_status = dict(db.execute(select(Booking.status, func.count()).where(Booking.retailer_id == retailer.id)
                                .group_by(Booking.status)).all())
    return {
        "approval_status": retailer.approval_status.value,
        "rejection_reason": retailer.rejection_reason,
        "category": retailer.category,
        "address": f"{retailer.address_line}, {retailer.city} {retailer.pincode}",
        "created_at": retailer.created_at,
        "active_products": product_service.active_count(db, retailer.id),
        "customers": customer_service.count_customers(db, retailer),
        "bookings": {s.value: by_status.get(s, 0) for s in BookingStatus},
        "rating_avg": float(retailer.rating_avg or 0),
        "rating_count": retailer.rating_count or 0,
    }
