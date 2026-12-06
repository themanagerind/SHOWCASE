"""DPDP Act 2023 rights of a customer (audit P6-01): a copy of their data, and account deletion.

Deletion rules (owner decisions 2026-12-06):
- A customer deletes their own account (retailers ask a SUPER_ADMIN instead).
- For 120 days the account is only switched off and hidden: shops no longer see the person in their customer
  list, marketplace items are hidden, reviews show no name, open bookings are cancelled with their points
  returned, waiting discount requests are declined. Wallet points are kept frozen.
- Logging in again with the same number within 120 days brings everything back (points included; cancelled
  bookings stay cancelled).
- After 120 days a daily job removes the person for good: name, phone, address, location, consent, favourites /
  shop links, marketplace items and photos, review texts, login rows and notifications are deleted; the wallet is
  set to 0 by a ledger entry. Bookings and wallet entries stay as "Deleted user" so shops' and money records add
  up. The same number then signs up as a brand-new account.
"""
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta

from geoalchemy2.shape import to_shape
from sqlalchemy import delete, select, union, update
from sqlalchemy.orm import Session

from app.core import clock
from app.models import (
    Booking,
    Customer,
    Lead,
    MarketListing,
    MarketPhoto,
    Notification,
    RefreshToken,
    Retailer,
    RetailerCustomer,
    Review,
    ShopDiscountRequest,
    User,
    WalletLedger,
    WalletRedemption,
)
from app.models.enums import BookingStatus, WalletEntryType, WalletOwnerType
from app.services import wallet_service

RESTORE_WINDOW = timedelta(days=120)


def _iso(dt):
    return dt.isoformat() if dt else None


def export(db: Session, user: User, customer: Customer) -> dict:
    """Everything SHOWCASE keeps about this person, as plain JSON (DPDP right to access)."""
    location = None
    if customer.location is not None:
        p = to_shape(customer.location)
        location = {"lat": round(p.y, 6), "lng": round(p.x, 6)}
    shop_ids = union(
        select(RetailerCustomer.retailer_id).where(RetailerCustomer.customer_id == customer.id),
        select(Booking.retailer_id).where(Booking.customer_id == customer.id),
        select(Review.retailer_id).where(Review.customer_id == customer.id),
        select(ShopDiscountRequest.retailer_id).where(ShopDiscountRequest.customer_id == customer.id))
    shop_name = {r.id: r.shop_name for r in db.scalars(select(Retailer).where(Retailer.id.in_(shop_ids)))}
    wallet = wallet_service.get_wallet(db, WalletOwnerType.CUSTOMER, customer.id)
    ledger = db.scalars(select(WalletLedger).where(WalletLedger.wallet_id == wallet.id)
                        .order_by(WalletLedger.created_at)) if wallet else []
    return {
        "exported_at": _iso(clock.now()),
        "account": {"phone": user.phone, "name": user.name, "preferred_language": user.preferred_language,
                    "created_at": _iso(user.created_at), "last_login_at": _iso(user.last_login_at)},
        "profile": {"pincode": customer.pincode, "city": customer.city, "state": customer.state,
                    "society_name": customer.society_name, "address_line": customer.address_line,
                    "flat_number": customer.flat_number, "floor": customer.floor, "location": location,
                    "search_radius_km": customer.search_radius_km, "signup_source": customer.signup_source.value},
        "consent": {"contact_consent": customer.contact_consent, "consent_at": _iso(customer.consent_at)},
        "shops": [{"shop": shop_name.get(rc.retailer_id), "joined_at": _iso(rc.created_at), "source": rc.source.value,
                   "favourite": rc.is_favourite}
                  for rc in db.scalars(select(RetailerCustomer).where(RetailerCustomer.customer_id == customer.id))],
        "bookings": [{"booking_no": b.booking_no, "shop": shop_name.get(b.retailer_id), "product": b.product_name,
                      "price_paise": b.price_paise, "points_paise": b.discount_paise, "status": b.status.value,
                      "created_at": _iso(b.created_at), "purchased_at": _iso(b.purchased_at)}
                     for b in db.scalars(select(Booking).where(Booking.customer_id == customer.id)
                                         .order_by(Booking.created_at))],
        "shop_discounts": [{"shop": shop_name.get(d.retailer_id), "amount_paise": d.amount_paise, "note": d.note,
                            "status": d.status.value, "created_at": _iso(d.created_at)}
                           for d in db.scalars(select(ShopDiscountRequest)
                                               .where(ShopDiscountRequest.customer_id == customer.id))],
        "wallet": {"balance_paise": wallet.balance_paise if wallet else 0,
                   "entries": [{"type": e.entry_type.value, "amount_paise": e.amount_paise,
                                "balance_after_paise": e.balance_after_paise, "note": e.note,
                                "created_at": _iso(e.created_at)} for e in ledger]},
        "code_redemptions": [{"code": r.code_hint, "status": r.status.value, "amount_paise": r.amount_paise,
                              "created_at": _iso(r.created_at)}
                             for r in db.scalars(select(WalletRedemption)
                                                 .where(WalletRedemption.customer_id == customer.id))],
        "reviews": [{"shop": shop_name.get(r.retailer_id), "rating": r.rating, "comment": r.comment,
                     "created_at": _iso(r.created_at)}
                    for r in db.scalars(select(Review).where(Review.customer_id == customer.id))],
        "marketplace_items": [{"title": m.title, "description": m.description, "category": m.category,
                               "price_paise": m.price_paise, "city": m.city, "locality": m.locality,
                               "status": m.status.value, "created_at": _iso(m.created_at)}
                              for m in db.scalars(select(MarketListing)
                                                  .where(MarketListing.seller_customer_id == customer.id))],
        "logins": [{"device": t.user_agent, "started_at": _iso(t.session_started_at), "expires_at": _iso(t.expires_at),
                    "ended": t.revoked_at is not None}
                   for t in db.scalars(select(RefreshToken).where(RefreshToken.user_id == user.id)
                                       .order_by(RefreshToken.created_at))],
    }


# ---- account deletion -----------------------------------------------------------------------------------------

@dataclass
class DeletionPreview:
    points_paise: int
    open_bookings: int
    restore_until: str


def preview(db: Session, customer: Customer) -> DeletionPreview:
    wallet = wallet_service.get_wallet(db, WalletOwnerType.CUSTOMER, customer.id)
    open_bookings = len(db.scalars(select(Booking.id).where(
        Booking.customer_id == customer.id, Booking.status == BookingStatus.RESERVED)).all())
    return DeletionPreview(points_paise=wallet.balance_paise, open_bookings=open_bookings,
                           restore_until=(clock.now() + RESTORE_WINDOW).date().isoformat())


def delete_account(db: Session, user: User, customer: Customer) -> None:
    """Start of the 120-day window: switch off and hide (see module doc). Logs out every device."""
    from app.services import auth_service, booking_service

    now = clock.now()
    customer = db.scalar(select(Customer).where(Customer.id == customer.id).with_for_update())
    if customer.deleted_at is not None:
        return
    booking_service.close_for_deleted_account(db, customer, now)
    customer.deleted_at = now
    auth_service.revoke_all_sessions(db, user.id)
    db.commit()


def on_login(db: Session, user: User) -> str | None:
    """Called when this number logs in. Deleted less than 120 days ago -> "restored" (points and all);
    more than 120 days and the daily purge has not run yet -> purged now -> "purged" (a new account starts)."""
    customer = db.scalar(select(Customer).where(Customer.user_id == user.id).with_for_update())
    if customer is None or customer.deleted_at is None:
        return None
    if clock.now() - customer.deleted_at <= RESTORE_WINDOW:
        customer.deleted_at = None
        return "restored"
    _purge_one(db, customer.id)
    db.flush()
    return "purged"


def purge_expired(db: Session) -> int:
    """Daily job: accounts deleted more than 120 days ago are removed for good (see module doc). Idempotent."""
    cutoff = clock.now() - RESTORE_WINDOW
    ids = db.scalars(select(Customer.id).join(User, User.id == Customer.user_id).where(
        Customer.deleted_at.is_not(None), Customer.deleted_at < cutoff, User.deleted_at.is_(None))).all()
    for customer_id in ids:
        _purge_one(db, customer_id)
        db.commit()
    return len(ids)


def _purge_one(db: Session, customer_id: uuid.UUID) -> None:
    now = clock.now()
    customer = db.scalar(select(Customer).where(Customer.id == customer_id).with_for_update())
    user = db.scalar(select(User).where(User.id == customer.user_id).with_for_update())
    wallet = wallet_service.get_wallet(db, WalletOwnerType.CUSTOMER, customer.id, lock=True)
    if wallet.balance_paise:
        wallet_service.post(db, wallet, WalletEntryType.ACCOUNT_DELETED, -wallet.balance_paise,
                            reference_type="customer", reference_id=customer.id, note="Account deleted (120 days)")
    listing_ids = select(MarketListing.id).where(MarketListing.seller_customer_id == customer.id)
    db.execute(delete(MarketPhoto).where(MarketPhoto.owner_user_id == user.id))
    db.execute(update(Customer).where(Customer.id == customer.id).values(avatar_photo_id=None))
    db.execute(delete(MarketListing).where(MarketListing.id.in_(listing_ids)))
    db.execute(delete(RetailerCustomer).where(RetailerCustomer.customer_id == customer.id))
    db.execute(delete(Lead).where(Lead.customer_id == customer.id))
    db.execute(update(Review).where(Review.customer_id == customer.id).values(comment=None))
    db.execute(delete(Notification).where(Notification.user_id == user.id))
    db.execute(delete(RefreshToken).where(RefreshToken.user_id == user.id))
    db.execute(update(WalletRedemption).where(WalletRedemption.customer_id == customer.id).values(code_sent=""))
    for field in ("pincode", "city", "location", "society_name", "address_line", "flat_number", "floor", "state"):
        setattr(customer, field, None)
    customer.contact_consent, customer.consent_at = False, None
    # The number is freed: the same person signing up again gets a brand-new account.
    user.phone = "x" + secrets.token_hex(7)  # 15 chars, never a valid mobile number
    user.name, user.is_active, user.deleted_at, user.last_login_at = None, False, now, None
