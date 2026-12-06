"""Security audit: unsafe settings are refused; API sends security headers and caps body size."""
import pytest
from pydantic import ValidationError

from app.core.config import Settings

STRONG = "a" * 64


def test_placeholder_jwt_secret_is_refused():
    with pytest.raises(ValidationError, match="placeholder"):
        Settings(jwt_secret="CHANGE_ME_TO_A_LONG_RANDOM_STRING", env="dev")


def test_production_refuses_dev_settings():
    with pytest.raises(ValidationError) as e:
        Settings(env="prod", jwt_secret="b" * 40)
    msg = str(e.value)
    for part in ("at least 64", "DATABASE_URL", "SMS_PROVIDER=console", "localhost", "ALLOWED_HOSTS"):
        assert part in msg


def test_production_with_real_settings_starts():
    s = Settings(env="prod", jwt_secret=STRONG, database_url="postgresql+psycopg://app:s3cret@db/showcase",
                 sms_provider="msg91", cors_origins=["https://showcase.in"], allowed_hosts=["api.showcase.in"])
    assert s.env == "prod"


def test_console_sms_never_used_outside_dev(monkeypatch):
    from app.core import config
    from app.services import sms

    prod = Settings(env="prod", jwt_secret=STRONG, database_url="postgresql+psycopg://a:b@db/x", sms_provider="msg91",
                    cors_origins=["https://showcase.in"], allowed_hosts=["api.showcase.in"])
    monkeypatch.setattr(config, "get_settings", lambda: prod)
    with pytest.raises(RuntimeError):
        sms.get_sms_sender()


def test_security_headers_and_body_limit(client):
    r = client.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"
    big = client.post("/api/v1/auth/otp/request", content=b"x" * 1_000_001, headers={"Content-Type": "application/json"})
    assert big.status_code == 413


def test_chunked_body_over_limit_is_rejected_without_buffering(client):
    """Security audit pass 2: no Content-Length (chunked) must not bypass the body limit."""
    def chunks():
        for _ in range(20):
            yield b"x" * 100_000  # 2 MB in total, sent without Content-Length

    r = client.post("/api/v1/auth/otp/request", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_env_must_be_exact():
    for bad in ("Prod", "production", " prod"):
        with pytest.raises(ValidationError):
            Settings(env=bad, jwt_secret=STRONG)


def test_every_frontend_route_is_a_reserved_slug():
    """A shop slug equal to a frontend page would make its share link open that page."""
    import pathlib

    from app.services.retailer_service import RESERVED_SLUGS

    app_dir = pathlib.Path(__file__).resolve().parents[3] / "frontend" / "app"
    routes = {p.name for p in app_dir.iterdir() if p.is_dir() and not p.name.startswith(("[", "("))}
    public = {p.stem for p in (app_dir.parent / "public").iterdir()}
    assert routes and routes <= RESERVED_SLUGS, routes - RESERVED_SLUGS
    assert public <= RESERVED_SLUGS | {f for f in public if f.startswith("icon")}, public - RESERVED_SLUGS


def test_non_ascii_digits_are_not_a_phone_number():
    from app.core.errors import DomainError
    from app.core.phone import normalize_indian_mobile

    for raw in ("9८७६५४३२१०", "9８７６５４３２１０", "9٨٧٦٥٤٣٢١٠"):
        with pytest.raises(DomainError):
            normalize_indian_mobile(raw)
    assert normalize_indian_mobile("9876543210") == "+919876543210"


# ---- QA pass fixes ---------------------------------------------------------------------------------

def test_production_needs_a_real_allowed_host():
    base = dict(env="prod", jwt_secret=STRONG, database_url="postgresql+psycopg://a:b@db/x", sms_provider="msg91",
                cors_origins=["https://showcase.in"])
    for bad in ([], ["localhost"], ["localhost", "api"]):
        with pytest.raises(ValidationError, match="ALLOWED_HOSTS"):
            Settings(**base, allowed_hosts=bad)
    assert Settings(**base, allowed_hosts=["api.showcase.in"]).allowed_hosts == ["api.showcase.in"]


def test_unknown_host_header_is_refused(client):
    """QA: 'Host: evil.example' used to get 200. Known hosts still work."""
    assert client.get("/api/v1/app-info", headers={"Host": "evil.example"}).status_code == 400
    assert client.get("/api/v1/app-info", headers={"Host": "localhost:8001"}).status_code == 200
    assert client.get("/api/v1/app-info").status_code == 200  # TestClient's own "testserver"


def test_large_json_is_gzipped_but_auth_answers_are_not(client, login):
    """QA: JSON was sent uncompressed. Login answers (tokens) stay uncompressed (BREACH)."""
    data = login("9000000001")
    r = client.get("/openapi.json", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": data["refresh_token"]},
                    headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and "content-encoding" not in r.headers
    small = client.get("/api/v1/app-info", headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in small.headers  # under 1 KB: not worth compressing


def test_api_container_hides_server_banner():
    """Audit P5-02: the API must not announce `server: uvicorn` (and so its version range) to the internet."""
    from pathlib import Path

    compose = (Path(__file__).resolve().parents[3] / "docker-compose.yml").read_text()
    api_cmd = next(line for line in compose.splitlines() if "uvicorn app.main:app" in line)
    assert "--no-server-header" in api_cmd


def test_compose_restarts_services_and_checks_api_readiness():
    """Audit P12-02: every service restarts after a crash/reboot; the API healthcheck uses /health/ready."""
    from pathlib import Path

    import yaml

    compose = yaml.safe_load((Path(__file__).resolve().parents[3] / "docker-compose.yml").read_text())
    services = compose["services"]
    assert all(s.get("restart") == "unless-stopped" for s in services.values())
    assert "/health/ready" in " ".join(services["api"]["healthcheck"]["test"])
    assert services["api"]["depends_on"]["redis"]["condition"] == "service_healthy"


def test_one_ip_is_limited_per_minute_but_health_is_not(client, frozen):
    """Audit P5-01: a general per-IP limit in front of every API endpoint (429 with Retry-After)."""
    from app.main import IpRateLimitMiddleware, app

    mw = next(m for m in app.user_middleware if m.cls is IpRateLimitMiddleware)
    old = mw.kwargs["per_minute"]
    mw.kwargs["per_minute"] = 5
    app.middleware_stack = None  # rebuild with the small limit
    try:
        codes = [client.get("/api/v1/app-info").status_code for _ in range(6)]
        assert codes == [200] * 5 + [429]
        r = client.get("/api/v1/app-info")
        assert r.json()["error"] == "rate_limited" and r.headers["retry-after"] == "60"
        assert r.headers["x-content-type-options"] == "nosniff"
        assert client.get("/health").status_code == 200  # monitors are never blocked
        frozen.tick(60)
        assert client.get("/api/v1/app-info").status_code == 200  # next minute
    finally:
        mw.kwargs["per_minute"] = old
        app.middleware_stack = None


def test_internal_addresses_are_not_rate_limited():
    from app.main import _internal

    assert _internal("172.18.0.5") and _internal("127.0.0.1") and _internal("10.0.0.2") and _internal("::1")
    assert not _internal("49.36.10.20") and not _internal("testclient")


def test_compose_has_daily_checked_backups_that_git_ignores():
    """Audit P12-01: a backup service runs ops/backup.sh; backup files (personal data) can never be committed."""
    import subprocess
    from pathlib import Path

    import yaml

    root = Path(__file__).resolve().parents[3]
    svc = yaml.safe_load((root / "docker-compose.yml").read_text())["services"]["backup"]
    assert svc["restart"] == "unless-stopped" and "/backup.sh" in " ".join(svc["entrypoint"])
    script = (root / "ops" / "backup.sh").read_text()
    assert "pg_restore --list" in script and "-mtime" in script and "LAST_OK" in script
    ignored = subprocess.run(["git", "check-ignore", "-q", "backups/showcase-1.dump"], cwd=root)
    assert ignored.returncode == 0
