import itertools

from geoalchemy2.elements import WKTElement

from app.models import AdminUser, Customer, Retailer, User
from app.models.enums import AccountType, ShopApproval

_seq = itertools.count(1)


def make_user(db, phone: str | None = None, account_type: AccountType = AccountType.CUSTOMER) -> User:
    user = User(phone=phone or f"+9190000{next(_seq):05d}", account_type=account_type)
    if account_type == AccountType.RETAILER:
        from app.core import clock

        user.retailer_granted_at = clock.now()  # retailers are made by the SUPER_ADMIN (2026-12-06)
    db.add(user)
    db.flush()
    return user


def make_customer(db, **kw) -> Customer:
    c = Customer(user_id=make_user(db).id, **kw)
    db.add(c)
    db.flush()
    return c


def make_admin(db) -> AdminUser:
    a = AdminUser(user_id=make_user(db).id)
    db.add(a)
    db.flush()
    return a


def point(lat: float, lng: float) -> WKTElement:
    return WKTElement(f"POINT({lng} {lat})", srid=4326)


def make_retailer(db, user: User | None = None, **kw) -> Retailer:
    n = next(_seq)
    defaults = dict(
        slug=f"shop-{n}",
        shop_name=f"Shop {n}",
        category="electronics",
        address_line="1 MG Road",
        city="indore",
        pincode="452001",
        location=point(22.7196, 75.8577),
        approval_status=ShopApproval.APPROVED,  # most tests are about live shops; approval has its own tests
    )
    defaults.update(kw)
    r = Retailer(user_id=(user or make_user(db, account_type=AccountType.RETAILER)).id, **defaults)
    db.add(r)
    db.flush()
    return r


def make_subscription(db, retailer: Retailer, plan_code: str = "BASIC", status: str = "ACTIVE"):
    from sqlalchemy import select

    from app.models import Plan, Subscription
    from app.models.enums import SubscriptionStatus

    plan = db.scalar(select(Plan).where(Plan.code == plan_code))
    sub = Subscription(retailer_id=retailer.id, plan_id=plan.id, status=SubscriptionStatus(status))
    db.add(sub)
    db.flush()
    return sub


def make_shop(db, plan_code: str | None = "BASIC", status: str = "ACTIVE", **kw) -> Retailer:
    retailer = make_retailer(db, **kw)
    if plan_code:
        make_subscription(db, retailer, plan_code, status)
    return retailer


def product_data(n: int = 1, **kw) -> dict:
    data = {"name": f"Product {n}", "price_paise": 10000 * n, "wallet_discount_paise": 1000 * n, "stock_qty": 5}
    data.update(kw)
    return data


def point_from(db, lat: float, lng: float, meters: float, bearing_deg: float = 0.0):
    """Exact geodesic point `meters` away from (lat, lng) — used for radius boundary tests."""
    from sqlalchemy import func, select

    origin = func.ST_GeogFromText(f"SRID=4326;POINT({lng} {lat})")
    return db.scalar(select(func.ST_Project(origin, meters, func.radians(bearing_deg))))


def make_super_admin(db, role: str = "SUPER_ADMIN"):
    from app.models import AdminUser
    from app.models.enums import AdminRole

    a = AdminUser(user_id=make_user(db).id, role=AdminRole(role))
    db.add(a)
    db.flush()
    return a
