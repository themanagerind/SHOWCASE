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
