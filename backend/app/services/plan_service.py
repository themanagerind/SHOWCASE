import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden
from app.models import Plan, Subscription
from app.models.enums import LIVE_SUBSCRIPTION_STATUSES


DEFAULT_MAX_PHOTOS = {"BASIC": 2, "PRO": 4, "PREMIUM": 8}  # used until the admin sets max_photos


@dataclass(frozen=True)
class PlanFeatures:
    code: str
    max_products: int | None  # None = unlimited
    weekly_swap: bool
    visibility_scope: str
    raw: dict
    max_photos: int = 2  # photos per product and for the shop (SPEC 4.2a)

    @classmethod
    def from_plan(cls, plan: Plan) -> "PlanFeatures":
        f = plan.features or {}
        return cls(
            code=plan.code,
            max_products=f.get("max_products"),
            weekly_swap=bool(f.get("weekly_swap", True)),
            visibility_scope=f.get("visibility_scope", "PINCODE"),
            raw=f,
            max_photos=f.get("max_photos") or DEFAULT_MAX_PHOTOS.get(plan.code, 2),
        )

    def has(self, feature: str) -> bool:
        return bool(self.raw.get(feature))


def get_live_subscription(db: Session, retailer_id: uuid.UUID) -> Subscription | None:
    """Subscription in TRIAL/ACTIVE/GRACE, or None. There is no free plan."""
    return db.scalar(
        select(Subscription).where(
            Subscription.retailer_id == retailer_id, Subscription.status.in_(LIVE_SUBSCRIPTION_STATUSES)
        )
    )


def get_live_features(db: Session, retailer_id: uuid.UUID) -> PlanFeatures | None:
    sub = get_live_subscription(db, retailer_id)
    return PlanFeatures.from_plan(sub.plan) if sub else None


def require_live_features(db: Session, retailer_id: uuid.UUID, feature: str | None = None) -> PlanFeatures:
    features = get_live_features(db, retailer_id)
    if features is None:
        raise Forbidden("An active subscription is required", code="subscription_required")
    if feature is not None and not features.has(feature):
        raise Forbidden(f"Your plan does not include '{feature}'", code="plan_feature_missing")
    return features


PENDING_PLAN_CODE = "BASIC"


def product_features(db: Session, retailer) -> PlanFeatures:
    """Limits for adding products. A shop waiting for approval (or sent back) may prepare its products with the
    smallest plan's limits, so whatever plan it chooses after approval fits (owner decision 2026-12-06)."""
    from app.models import Plan
    from app.models.enums import ShopApproval

    features = get_live_features(db, retailer.id)
    if features is not None:
        return features
    if retailer.approval_status != ShopApproval.APPROVED:
        return PlanFeatures.from_plan(db.scalar(select(Plan).where(Plan.code == PENDING_PLAN_CODE)))
    raise Forbidden("An active subscription is required", code="subscription_required")


def photo_features_for_new_shop(db: Session) -> PlanFeatures:
    from app.models import Plan

    return PlanFeatures.from_plan(db.scalar(select(Plan).where(Plan.code == PENDING_PLAN_CODE)))


def photo_features(db: Session, retailer) -> PlanFeatures:
    """Photo limit: the live plan's; without one (waiting for approval, or expired) the smallest plan's."""
    return get_live_features(db, retailer.id) or photo_features_for_new_shop(db)
