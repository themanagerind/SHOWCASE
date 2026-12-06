from app.db.session import SessionLocal
from app.services import (
    analytics_service, auth_service, booking_service, lead_service, market_service, shop_photo_service,
    subscription_service, wallet_service,
)
from app.services.the_manager import get_the_manager_client
from app.workers.celery_app import celery_app


@celery_app.task(name="subscriptions.run_lifecycle")
def run_subscription_lifecycle() -> dict:
    with SessionLocal() as db:
        return subscription_service.run_lifecycle(db)


@celery_app.task(name="wallet.retry_pending_redemptions")
def retry_pending_redemptions() -> dict:
    with SessionLocal() as db:
        return wallet_service.retry_pending(db, get_the_manager_client())


@celery_app.task(name="bookings.expire")
def expire_bookings() -> dict:
    with SessionLocal() as db:
        return {"forfeited": booking_service.forfeit_expired(db),
                "discount_requests_expired": booking_service.expire_discount_requests(db)}


@celery_app.task(name="analytics.purge_old_events")
def purge_old_events() -> dict:
    with SessionLocal() as db:
        return {"deleted": analytics_service.purge_old(db)}


@celery_app.task(name="leads.refresh_all")
def refresh_leads() -> dict:
    with SessionLocal() as db:
        return lead_service.refresh_all(db)


@celery_app.task(name="market.delete_orphan_photos")
def delete_orphan_market_photos() -> dict:
    with SessionLocal() as db:
        return {"deleted": market_service.delete_orphan_photos(db)}


@celery_app.task(name="market.purge_closed")
def purge_closed_market_listings() -> dict:
    with SessionLocal() as db:
        return market_service.purge_closed(db)


@celery_app.task(name="auth.purge_expired_refresh_tokens")
def purge_expired_refresh_tokens() -> dict:
    with SessionLocal() as db:
        return {"deleted": auth_service.purge_expired_refresh_tokens(db)}


@celery_app.task(name="shops.delete_orphan_photos")
def delete_orphan_shop_photos() -> dict:
    with SessionLocal() as db:
        return {"deleted": shop_photo_service.delete_orphans(db)}


@celery_app.task(name="ops.heartbeat")
def heartbeat() -> dict:
    """Audit P12-02: /health/full reports 'jobs: down' if this has not run for 15 minutes."""
    from app.core.redis import get_redis
    from app.services import monitoring

    monitoring.beat(get_redis())
    return {"ok": True}


@celery_app.task(name="privacy.purge_deleted_accounts")
def purge_deleted_accounts() -> dict:
    """DPDP (audit P6-01): accounts deleted more than 120 days ago are removed for good."""
    from app.services import privacy_service

    with SessionLocal() as db:
        return {"purged": privacy_service.purge_expired(db)}
