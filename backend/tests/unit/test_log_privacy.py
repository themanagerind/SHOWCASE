"""Audit P6-02: access logs never keep GPS, phone numbers or search words from query strings."""
import logging

from app.core import log_privacy
from app.core.log_privacy import DropQueryValues, scrub_path


def test_scrub_path_keeps_path_and_names_only():
    assert scrub_path("/api/v1/discovery/shops?lat=22.7196&lng=75.8577&radius_km=5") == \
        "/api/v1/discovery/shops?lat=…&lng=…&radius_km=…"
    assert scrub_path("/api/v1/admin/users?q=9123456789") == "/api/v1/admin/users?q=…"
    assert scrub_path("/api/v1/health") == "/api/v1/health"


def test_uvicorn_access_record_is_scrubbed():
    rec = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                            ("1.2.3.4:5", "GET", "/api/v1/discovery/shops?lat=22.71&lng=75.85", "1.1", 200), None)
    assert DropQueryValues().filter(rec)
    line = rec.getMessage()
    assert "22.71" not in line and "75.85" not in line and "lat=…" in line and line.endswith(" 200")


def test_filter_installed_once_on_uvicorn_access():
    import app.main  # noqa: F401  (installs it)

    log_privacy.install()
    assert sum(isinstance(f, DropQueryValues) for f in logging.getLogger("uvicorn.access").filters) == 1
