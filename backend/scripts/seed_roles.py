"""Dev/staging-only test accounts for every role, plus the demo shops (owner request 2026-12-06).

Usage: python -m scripts.seed_roles
Prints the list of numbers and, for a fixed OTP, the TEST_PHONES value to put in .env (SMS_PROVIDER=test).
Safe to run again: existing accounts are left as they are.
"""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import AdminUser, Customer, Product, Retailer, RetailerCustomer, User
from app.models.enums import AccountType, AdminRole, JoinSource, ShopApproval, WalletEntryType, WalletOwnerType
from app.services import wallet_service
from app.services.retailer_service import to_point
from scripts import seed_demo


@dataclass(frozen=True)
class Account:
    phone: str  # 10 digits
    login: str  # which login page
    role: str
    note: str


ACCOUNTS: list[Account] = [
    Account("9000000001", "/login", "SUPER_ADMIN", "Admin: everything (approve shops, plans, settings, logo)"),
    Account("9000000002", "/login", "SUPPORT", "Admin: view only, grace, record payments"),
    Account("9000000011", "/login", "Customer", "Profile done, ₹500 wallet points, Sharma shop in favourites, consent ON"),
    Account("9000000012", "/login", "Customer", "Profile done, no points, consent OFF"),
    Account("9876543210", "/retailer/login", "Retailer (approved)", "sharma-electronics, BASIC plan, 4 products"),
    Account("9876543210", "/login", "Customer", "Same number as the Sharma shop: separate customer account"),
    Account("9000000100", "/retailer/login", "Retailer (approved)", "gupta-kirana, PRO plan (analytics, leads)"),
    Account("9000000101", "/retailer/login", "Retailer (approved)", "verma-fashion, PREMIUM plan"),
    Account("9000000102", "/retailer/login", "Retailer (approved)", "jain-mobile, BASIC plan"),
    Account("9000000021", "/retailer/login", "Retailer (pending)", "patel-general-store, waiting for approval"),
    Account("9000000022", "/retailer/login", "Retailer (rejected)", "khan-footwear, rejected with a reason; can resubmit"),
]
NEW_SIGNUP = ["9000000031", "9000000032", "9000000033", "9000000034", "9000000035"]  # no account yet


def _user(db: Session, phone: str, name: str, account: AccountType) -> tuple[User, bool]:
    full = "+91" + phone
    user = db.scalar(select(User).where(User.phone == full, User.account_type == account))
    if user is not None:
        return user, False
    user = User(phone=full, name=name, account_type=account)
    db.add(user)
    db.flush()
    return user, True


def _customer(db: Session, phone: str, name: str, *, consent: bool) -> Customer:
    user, new = _user(db, phone, name, AccountType.CUSTOMER)
    customer = db.scalar(select(Customer).where(Customer.user_id == user.id))
    if customer is None:
        customer = Customer(user_id=user.id)
        db.add(customer)
    if new:
        customer.city, customer.pincode = "indore", "452001"
        customer.contact_consent, customer.consent_at = consent, (clock.now() if consent else None)
    db.flush()
    return customer


def _waiting_shop(db: Session, phone: str, slug: str, name: str, approval: ShopApproval, reason: str | None) -> None:
    user, _ = _user(db, phone, name, AccountType.RETAILER)
    if db.scalar(select(Retailer).where(Retailer.user_id == user.id)) is not None:
        return
    shop = Retailer(user_id=user.id, slug=slug, shop_name=name, category="General", address_line="Vijay Nagar",
                    city="indore", pincode="452010", location=to_point(22.7531, 75.8936), whatsapp_number="+91" + phone,
                    approval_status=approval, rejection_reason=reason,
                    reviewed_at=clock.now() if approval == ShopApproval.REJECTED else None)
    db.add(shop)
    db.flush()
    db.add(Product(retailer_id=shop.id, name="Sample product", price_paise=19900, wallet_discount_paise=1000,
                   stock_qty=3, activated_at=clock.now()))  # prepared while waiting (BASIC limits)


def seed(db: Session) -> None:
    """Creates every account in ACCOUNTS that does not exist yet. Commits."""
    seed_demo.seed(db)
    for phone, role in (("9000000001", AdminRole.SUPER_ADMIN), ("9000000002", AdminRole.SUPPORT)):
        customer = _customer(db, phone, f"Test {role.value.title().replace('_', ' ')}", consent=False)
        if db.scalar(select(AdminUser).where(AdminUser.user_id == customer.user_id)) is None:
            db.add(AdminUser(user_id=customer.user_id, role=role))

    rich = _customer(db, "9000000011", "Neha Customer", consent=True)
    wallet = wallet_service.get_wallet(db, WalletOwnerType.CUSTOMER, rich.id, lock=True)
    if wallet.balance_paise == 0:
        wallet_service.post(db, wallet, WalletEntryType.CODE_REDEEMED, 50000, reference_type="demo_seed",
                            note="Test points (demo seed)")
    sharma = db.scalar(select(Retailer).where(Retailer.slug == "sharma-electronics"))
    if db.scalar(select(RetailerCustomer).where(RetailerCustomer.retailer_id == sharma.id,
                                                RetailerCustomer.customer_id == rich.id)) is None:
        db.add(RetailerCustomer(retailer_id=sharma.id, customer_id=rich.id, source=JoinSource.LINK, is_favourite=True))
    _customer(db, "9000000012", "Amit Customer", consent=False)

    _waiting_shop(db, "9000000021", "patel-general-store", "Patel General Store", ShopApproval.PENDING, None)
    _waiting_shop(db, "9000000022", "khan-footwear", "Khan Footwear", ShopApproval.REJECTED,
                  "Please add the full shop address with a landmark.")
    db.commit()


def test_phones() -> list[str]:
    return sorted({a.phone for a in ACCOUNTS} | set(NEW_SIGNUP))


def main() -> None:
    if get_settings().env == "prod":
        raise SystemExit("refusing to create test accounts in prod")
    with SessionLocal() as db:
        seed(db)
    print("Test accounts (OTP: the fixed TEST_OTP_CODE, or the 'DEV OTP' line in the api log):\n")
    for a in ACCOUNTS:
        print(f"  {a.phone}  {a.login:<16} {a.role:<20} {a.note}")
    print(f"  {', '.join(NEW_SIGNUP)}  (no account: use for a new customer or a new shop signup)\n")
    print("For a fixed OTP put these in .env:")
    print("  SMS_PROVIDER=test")
    print(f"  TEST_PHONES={test_phones()}".replace("'", '"'))
    print("  TEST_OTP_CODE=123456")


if __name__ == "__main__":
    main()
