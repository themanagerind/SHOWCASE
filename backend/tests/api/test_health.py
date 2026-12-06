"""Audit P12-02: readiness check used by Docker's healthcheck (restart) and uptime monitoring."""
from app.core.redis import get_redis
from app.main import app


def test_liveness_and_readiness_ok(client):
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/health/ready")
    assert r.status_code == 200 and r.json() == {"status": "ok", "db": "ok", "redis": "ok"}


def test_readiness_503_when_redis_is_down(client):
    class DeadRedis:
        def ping(self):
            raise ConnectionError("secret-host:6379 refused")

    app.dependency_overrides[get_redis] = lambda: DeadRedis()
    r = client.get("/health/ready")
    assert r.status_code == 503
    assert r.json() == {"status": "down", "db": "ok", "redis": "down"}
    assert "secret-host" not in r.text  # no internal details leak


def test_full_health_reports_jobs_and_backup(client, redis, frozen, tmp_path, monkeypatch):
    """Audit P12-02: one URL for an uptime monitor: db, redis, background jobs heartbeat, daily backup."""
    from datetime import timedelta

    from app import main
    from app.core import clock
    from app.services import monitoring

    r = client.get("/health/full")
    assert r.status_code == 503 and r.json()["jobs"] == "down" and r.json()["backup"] == "off"  # no heartbeat yet
    monitoring.beat(redis)
    assert client.get("/health/full").json() == {"status": "ok", "db": "ok", "redis": "ok", "jobs": "ok",
                                                 "backup": "off"}
    frozen.tick(timedelta(minutes=16))
    assert client.get("/health/full").json()["jobs"] == "stale"
    monitoring.beat(redis)

    monkeypatch.setattr(main._s, "backup_dir", str(tmp_path))
    assert client.get("/health/full").json()["backup"] == "down"  # backup folder without LAST_OK
    (tmp_path / "LAST_OK").write_text(clock.now().strftime("%Y-%m-%dT%H:%M:%SZ") + "\n")
    assert client.get("/health/full").status_code == 200
    frozen.tick(timedelta(hours=27))
    monitoring.beat(redis)
    r = client.get("/health/full")
    assert r.status_code == 503 and r.json()["backup"] == "stale"
    assert client.get("/health/ready").status_code == 200  # Docker's check does not depend on jobs/backup
