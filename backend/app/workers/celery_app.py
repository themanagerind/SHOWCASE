from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery("showcase", broker=settings.redis_url, backend=settings.redis_url, include=["app.workers.tasks"])
celery_app.conf.update(timezone="UTC", enable_utc=True, task_acks_late=True)
celery_app.conf.beat_schedule = {
    # SPEC 5: TRIAL/ACTIVE -> GRACE -> EXPIRED transitions and 3-day reminders (idempotent).
    "subscription-lifecycle-hourly": {"task": "subscriptions.run_lifecycle", "schedule": crontab(minute=5)},
    # SPEC 4.11: settle THE-MANAGER redemptions whose response was lost (same request_id).
    "wallet-redemption-retry": {"task": "wallet.retry_pending_redemptions", "schedule": crontab(minute="*/5")},
    # SPEC 4.4: 24h-old RESERVED bookings are forfeited; unanswered discount requests expire.
    "bookings-expire": {"task": "bookings.expire", "schedule": crontab(minute="*/5")},
    # SPEC 4.9: raw analytics events are kept 13 months (03:20 UTC daily).
    # SPEC 4.13: marketplace photos never attached to a listing/profile within a day are deleted.
    "market-orphan-photos": {"task": "market.delete_orphan_photos", "schedule": crontab(hour=3, minute=40)},
    # SPEC 4.13 (owner decision 2026-12-06): items past 30 days are deleted with their photo; no renewal.
    "market-purge-closed": {"task": "market.purge_closed", "schedule": crontab(hour=3, minute=45)},
    "analytics-purge": {"task": "analytics.purge_old_events", "schedule": crontab(hour=3, minute=20)},
    # Audit P6-04 (DPDP): login rows are deleted a day after their refresh token expired.
    "auth-purge-refresh-tokens": {"task": "auth.purge_expired_refresh_tokens", "schedule": crontab(hour=3, minute=50)},
    # Audit P7-01 / SPEC 4.2a: retailer uploads not used by the shop or any of its products after a day are deleted.
    "shops-orphan-photos": {"task": "shops.delete_orphan_photos", "schedule": crontab(hour=3, minute=55)},
    # Audit P12-02: proves beat + worker are alive (checked by /health/full).
    "ops-heartbeat": {"task": "ops.heartbeat", "schedule": crontab(minute="*/5")},
    # DPDP (audit P6-01): accounts deleted more than 120 days ago are removed for good (02:50 UTC).
    "privacy-purge-deleted": {"task": "privacy.purge_deleted_accounts", "schedule": crontab(hour=2, minute=50)},
    "leads-refresh": {"task": "leads.refresh_all", "schedule": crontab(hour=4, minute=10)},
}
