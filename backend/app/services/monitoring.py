"""Health checks for Docker and an outside uptime monitor (audit P12-02).

/health/ready  -> db, redis            (Docker healthcheck: can this container serve?)
/health/full   -> db, redis, jobs, backup  (uptime monitor: is the whole system working?)
Answers carry only "ok" / "down" / "stale" / "off" per part, never error text.
"""
from datetime import datetime, timedelta
from pathlib import Path

from redis import Redis
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import clock

HEARTBEAT_KEY = "ops:jobs_heartbeat"
HEARTBEAT_MAX_AGE = timedelta(minutes=15)  # the beat schedule writes it every 5 minutes
BACKUP_MAX_AGE = timedelta(hours=26)  # daily backup + 2 hours of slack


def db_status(db: Session) -> str:
    try:
        db.execute(text("SELECT 1"))
        return "ok"
    except Exception:  # noqa: BLE001 - any failure means "down"
        return "down"


def redis_status(redis: Redis) -> str:
    try:
        redis.ping()
        return "ok"
    except Exception:  # noqa: BLE001
        return "down"


def beat(redis: Redis) -> None:
    """Called by the scheduled job: proves the scheduler (beat) and a worker are both running."""
    redis.set(HEARTBEAT_KEY, clock.now().isoformat(), ex=int(HEARTBEAT_MAX_AGE.total_seconds()) * 4)


def jobs_status(redis: Redis) -> str:
    try:
        last = redis.get(HEARTBEAT_KEY)
    except Exception:  # noqa: BLE001
        return "down"
    if not last:
        return "down"
    return "ok" if clock.now() - datetime.fromisoformat(last) <= HEARTBEAT_MAX_AGE else "stale"


def backup_status(backup_dir: str | None) -> str:
    """'off' when this API cannot see the backup folder (local development)."""
    if not backup_dir:
        return "off"
    try:
        last = datetime.fromisoformat((Path(backup_dir) / "LAST_OK").read_text().strip().replace("Z", "+00:00"))
    except (OSError, ValueError):
        return "down"
    return "ok" if clock.now() - last <= BACKUP_MAX_AGE else "stale"
