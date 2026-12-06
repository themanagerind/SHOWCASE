"""Lead scoring, stage 1: rules (SPEC 4.10, step 11; owner decisions 2026-12-05).

score = product views x1 + favourite x3 + WhatsApp/call clicks x5 + repeat visit days x2, over the last 30 days.
A customer with score >= 10 is a lead for that shop. Only signed-in customers who gave "retailer may contact me"
consent are ever scored or shown (DPDP); browser-only visitors never become leads. PRO and PREMIUM (`ml_leads`).

Leads are refreshed when the retailer opens the list and nightly for every shop. The retailer's status
(CONTACTED / CONVERTED / DISMISSED) is never overwritten by a refresh. A NEW lead whose interest faded below the
line is deleted; a lead is deleted at once when its customer withdraws consent or the shop loses the feature.
"""
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core import clock
from app.core.errors import NotFound
from app.models import Customer, Lead, Product, Retailer, ShopEvent, User
from app.models.enums import LeadStatus, ShopEventType
from app.services import plan_service

WINDOW = timedelta(days=30)
HOT_SCORE = 10
W_VIEW, W_FAVOURITE, W_CLICK, W_REPEAT_DAY = 1, 3, 5, 2
FEATURE = "ml_leads"
MODEL_VERSION = "rules-v1"
LIST_LIMIT = 200

_IST_DAY = func.date(func.timezone("Asia/Kolkata", ShopEvent.created_at))
_LEAD_EVENTS = (ShopEventType.PRODUCT_VIEW, ShopEventType.FAVOURITE_ADD, ShopEventType.WHATSAPP_CLICK,
                ShopEventType.CALL_CLICK, ShopEventType.SHOP_VIEW)


@dataclass
class Activity:
    product_views: int = 0
    favourite: bool = False
    whatsapp_clicks: int = 0
    call_clicks: int = 0
    visit_days: int = 0
    last_at: datetime | None = None

    @property
    def repeat_days(self) -> int:
        return max(0, self.visit_days - 1)

    @property
    def score(self) -> int:
        return (self.product_views * W_VIEW + (W_FAVOURITE if self.favourite else 0)
                + (self.whatsapp_clicks + self.call_clicks) * W_CLICK + self.repeat_days * W_REPEAT_DAY)


def _consented():
    return select(Customer.id).where(Customer.contact_consent.is_(True), Customer.deleted_at.is_(None))


def activity(db: Session, retailer_id: uuid.UUID, now: datetime) -> dict[uuid.UUID, Activity]:
    """Per consenting customer: what they did at this shop in the last 30 days."""
    base = (ShopEvent.retailer_id == retailer_id, ShopEvent.customer_id.in_(_consented()),
            ShopEvent.created_at > now - WINDOW, ShopEvent.created_at <= now)
    out: dict[uuid.UUID, Activity] = {}
    for cid, etype, n, last in db.execute(
            select(ShopEvent.customer_id, ShopEvent.event_type, func.count(), func.max(ShopEvent.created_at))
            .where(*base, ShopEvent.event_type.in_(_LEAD_EVENTS))
            .group_by(ShopEvent.customer_id, ShopEvent.event_type)):
        a = out.setdefault(cid, Activity())
        a.last_at = max(a.last_at, last) if a.last_at else last
        if etype == ShopEventType.PRODUCT_VIEW:
            a.product_views = n
        elif etype == ShopEventType.FAVOURITE_ADD:
            a.favourite = True  # counted once, however often re-added
        elif etype == ShopEventType.WHATSAPP_CLICK:
            a.whatsapp_clicks = n
        elif etype == ShopEventType.CALL_CLICK:
            a.call_clicks = n
    # Visit days: different IST days with any activity at the shop (the first day is not a "repeat").
    for cid, days in db.execute(select(ShopEvent.customer_id, func.count(func.distinct(_IST_DAY)))
                                .where(*base).group_by(ShopEvent.customer_id)):
        out.setdefault(cid, Activity()).visit_days = days
    return out


def _top_product(db: Session, retailer_id: uuid.UUID, customer_id: uuid.UUID, now: datetime) -> dict | None:
    pid = ShopEvent.meta["product_id"].astext
    row = db.execute(
        select(pid, func.count().label("n")).where(
            ShopEvent.retailer_id == retailer_id, ShopEvent.customer_id == customer_id,
            ShopEvent.event_type == ShopEventType.PRODUCT_VIEW, ShopEvent.created_at > now - WINDOW,
            ShopEvent.created_at <= now)
        .group_by(pid).order_by(func.count().desc(), pid).limit(1)).first()
    if row is None:
        return None
    name = db.scalar(select(Product.name).where(Product.id == uuid.UUID(row[0]), Product.retailer_id == retailer_id))
    return {"name": name, "views": row[1]} if name else None


def refresh(db: Session, retailer_id: uuid.UUID, now: datetime | None = None) -> None:
    """Re-score one shop. Leaves the retailer's own status choices alone."""
    now = now or clock.now()
    acts = activity(db, retailer_id, now)
    existing = {l.customer_id: l for l in db.scalars(select(Lead).where(Lead.retailer_id == retailer_id))}
    for cid, lead in existing.items():
        a = acts.get(cid)
        hot = a is not None and a.score >= HOT_SCORE
        if not hot and (lead.status == LeadStatus.NEW or not _still_consented(db, cid)):
            db.delete(lead)  # interest faded (or consent gone); a retailer-handled lead stays as their record
    for cid, a in acts.items():
        lead = existing.get(cid)
        if lead is not None and lead in db.deleted:
            lead = None
        if a.score < HOT_SCORE and lead is None:
            continue
        details = {
            "product_views": a.product_views, "favourite": a.favourite, "whatsapp_clicks": a.whatsapp_clicks,
            "call_clicks": a.call_clicks, "visit_days": a.visit_days,
            "top_product": _top_product(db, retailer_id, cid, now),
        }
        if lead is None:
            lead = Lead(retailer_id=retailer_id, customer_id=cid, status=LeadStatus.NEW, created_at=now)
            db.add(lead)
        lead.score = Decimal(a.score)
        lead.model_version = MODEL_VERSION
        lead.last_activity_at = a.last_at
        lead.details = details
        lead.reason = _reason_en(details)
    db.flush()


def _still_consented(db: Session, customer_id: uuid.UUID) -> bool:
    return db.scalar(select(Customer.id).where(Customer.id == customer_id, Customer.id.in_(_consented()))) is not None


def _reason_en(d: dict) -> str:
    """English summary kept in the table (the app builds the text in the retailer's language from `details`)."""
    parts = []
    if d["top_product"]:
        parts.append(f"viewed {d['top_product']['name']} {d['top_product']['views']} times")
    if d["favourite"]:
        parts.append("added your shop to favourites")
    clicks = d["whatsapp_clicks"] + d["call_clicks"]
    if clicks:
        parts.append(f"tapped WhatsApp/call {clicks} times")
    if d["visit_days"] > 1:
        parts.append(f"visited on {d['visit_days']} days")
    return "; ".join(parts) or "active at your shop"


@dataclass
class LeadRow:
    lead: Lead
    name: str | None
    phone: str


def list_leads(db: Session, retailer: Retailer, dismissed: bool = False) -> list[LeadRow]:
    plan_service.require_live_features(db, retailer.id, FEATURE)
    refresh(db, retailer.id)
    db.commit()
    status = Lead.status == LeadStatus.DISMISSED if dismissed else Lead.status != LeadStatus.DISMISSED
    rows = db.execute(
        select(Lead, User.name, User.phone).join(Customer, Customer.id == Lead.customer_id)
        .join(User, User.id == Customer.user_id)
        .where(Lead.retailer_id == retailer.id, status, Customer.contact_consent.is_(True),
               Customer.deleted_at.is_(None))
        .order_by(Lead.status != LeadStatus.NEW, Lead.score.desc(), Lead.last_activity_at.desc().nulls_last(),
                  Lead.id)
        .limit(LIST_LIMIT)).all()
    return [LeadRow(lead=l, name=n, phone=p) for l, n, p in rows]


def set_status(db: Session, retailer: Retailer, lead_id: uuid.UUID, status: LeadStatus) -> LeadRow:
    plan_service.require_live_features(db, retailer.id, FEATURE)
    lead = db.scalar(select(Lead).where(Lead.id == lead_id, Lead.retailer_id == retailer.id).with_for_update())
    if lead is None or not _still_consented(db, lead.customer_id):
        raise NotFound("Lead not found")  # same answer for another shop's lead
    lead.status = status
    db.commit()
    name, phone = db.execute(select(User.name, User.phone).join(Customer, Customer.user_id == User.id)
                             .where(Customer.id == lead.customer_id)).one()
    return LeadRow(lead=lead, name=name, phone=phone)


def forget_customer(db: Session, customer_id: uuid.UUID) -> None:
    """Consent withdrawn: the customer's leads disappear from every shop at once (caller commits)."""
    db.execute(delete(Lead).where(Lead.customer_id == customer_id))


def refresh_all(db: Session, now: datetime | None = None) -> dict:
    """Nightly job: re-score shops with the feature; drop leads of shops without it and of non-consenting customers."""
    now = now or clock.now()
    dropped = db.execute(delete(Lead).where(Lead.customer_id.not_in(_consented()))).rowcount
    scored = 0
    for rid in db.scalars(select(Retailer.id)):
        features = plan_service.get_live_features(db, rid)
        if features is not None and features.has(FEATURE):
            refresh(db, rid, now)
            scored += 1
        else:
            dropped += db.execute(delete(Lead).where(Lead.retailer_id == rid)).rowcount
        db.commit()
    return {"shops_scored": scored, "leads_dropped": dropped}
