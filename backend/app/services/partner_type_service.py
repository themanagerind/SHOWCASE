"""Partner types (owner decisions 2026-12-08, SPEC 3).

- Built-in: Product, Services, Manufacturer. A SUPER_ADMIN adds more, renames or hides them; nothing is deleted.
- A Partner has exactly one type and chooses it; a hidden type cannot be newly chosen, but a Partner who already
  has it keeps it. Existing shops start with no type and are asked to choose.
- Customers do not see the type; admins can filter the Partners list by it.
"""
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, DomainError, NotFound
from app.models import AdminUser, PartnerType, Retailer

MAX_TYPES = 50


def clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not 2 <= len(name) <= 40:
        raise DomainError("Type name must be 2 to 40 characters", code="invalid_partner_type_name")
    return name


def list_types(db: Session, *, active_only: bool) -> list[PartnerType]:
    q = select(PartnerType).order_by(PartnerType.sort_order, func.lower(PartnerType.name))
    if active_only:
        q = q.where(PartnerType.is_active.is_(True))
    return list(db.scalars(q))


def counts(db: Session) -> dict[uuid.UUID, int]:
    rows = db.execute(select(Retailer.partner_type_id, func.count()).where(Retailer.deleted_at.is_(None),
                                                                          Retailer.partner_type_id.is_not(None))
                      .group_by(Retailer.partner_type_id))
    return {tid: n for tid, n in rows}


def _get(db: Session, type_id: uuid.UUID) -> PartnerType:
    t = db.get(PartnerType, type_id)
    if t is None:
        raise NotFound("Partner type not found", code="partner_type_not_found")
    return t


def _name_taken(db: Session, name: str, except_id: uuid.UUID | None = None) -> bool:
    q = select(PartnerType.id).where(func.lower(PartnerType.name) == name.lower())
    if except_id is not None:
        q = q.where(PartnerType.id != except_id)
    return db.scalar(q) is not None


def add(db: Session, admin: AdminUser, name: str) -> PartnerType:
    from app.services.subscription_service import audit

    name = clean_name(name)
    if _name_taken(db, name):
        raise Conflict("A type with this name already exists", code="partner_type_exists")
    if db.scalar(select(func.count()).select_from(PartnerType)) >= MAX_TYPES:
        raise Conflict(f"At most {MAX_TYPES} Partner types", code="too_many_partner_types")
    t = PartnerType(name=name, is_active=True, sort_order=100)
    db.add(t)
    db.flush()
    audit(db, admin, "partner_type_added", new={"id": str(t.id), "name": name})
    db.commit()
    return t


def edit(db: Session, admin: AdminUser, type_id: uuid.UUID, *, name: str | None, is_active: bool | None) -> PartnerType:
    from app.services.subscription_service import audit

    t = _get(db, type_id)
    old = {"name": t.name, "is_active": t.is_active}
    if name is not None:
        name = clean_name(name)
        if name != t.name:
            if _name_taken(db, name, except_id=t.id):
                raise Conflict("A type with this name already exists", code="partner_type_exists")
            t.name = name
            t.code = None  # a renamed built-in type shows the new name in every language
    if is_active is not None:
        t.is_active = is_active
    new = {"name": t.name, "is_active": t.is_active}
    if new != old:
        audit(db, admin, "partner_type_changed", old={"id": str(t.id), **old}, new={"id": str(t.id), **new})
    db.commit()
    return t


def check_choice(db: Session, retailer: Retailer | None, type_id: uuid.UUID) -> uuid.UUID:
    """A Partner (or admin) may pick any visible type, or keep the hidden one the shop already has."""
    t = db.get(PartnerType, type_id)
    if t is None or (not t.is_active and (retailer is None or retailer.partner_type_id != t.id)):
        raise DomainError("Choose one of the listed Partner types", code="invalid_partner_type")
    return t.id


def set_for_shop(db: Session, admin: AdminUser, retailer: Retailer, type_id: uuid.UUID) -> Retailer:
    from app.services.subscription_service import audit

    new_id = check_choice(db, retailer, type_id)
    if new_id != retailer.partner_type_id:
        audit(db, admin, "partner_type_set", retailer_id=retailer.id,
              old={"partner_type_id": str(retailer.partner_type_id) if retailer.partner_type_id else None},
              new={"partner_type_id": str(new_id)})
        retailer.partner_type_id = new_id
    db.commit()
    return retailer
