"""Admin-editable platform settings (SPEC 5), stored as JSON rows in platform_settings."""
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DomainError
from app.models import PlatformSetting

DEFAULTS: dict[str, dict] = {
    "trial": {"enabled": True, "duration_value": 30, "duration_unit": "days", "plan_code": "PRO"},
    "grace_days_default": {"days": 7},
    "gst": {"rate_bps": 1800, "inclusive": True},
    "shipping_markup": {"type": "FIXED", "value_paise": 0},
    # Which SHOWCASE logo the dashboards show as a watermark (owner request 2026-12-06); files in
    # frontend/public/logos/<name>.png.
    "brand": {"logo": "gadgets"},
    # DPDP Act 2023 (audit P6-01): the person customers write to about their data. Placeholder until the owner /
    # lawyer fills it in admin Settings — no production launch before that (owner decision 2026-12-06).
    "grievance": {"name": "", "email": "", "phone": ""},
    # Where an unhappy customer can talk to SHOWCASE before deleting their account (owner request 2026-12-07).
    "support": {"whatsapp": "", "phone": ""},
    # Shown on About and Terms (owner decision 2026-12-07): filled by the owner/lawyer before launch.
    "company": {"name": "", "address": "", "email": "", "city": ""},
}

LOGOS = ("gadgets", "fashion")


def get(db: Session, key: str) -> dict:
    row = db.scalar(select(PlatformSetting).where(PlatformSetting.key == key))
    return {**DEFAULTS.get(key, {}), **(row.value if row else {})}


def validate(key: str, value: dict) -> dict:
    def need(cond: bool, msg: str) -> None:
        if not cond:
            raise DomainError(msg, code="invalid_setting")

    need(key in DEFAULTS, f"Unknown setting '{key}'")
    if key == "trial":
        need(isinstance(value.get("enabled"), bool), "trial.enabled must be true/false")
        need(isinstance(value.get("duration_value"), int) and 1 <= value["duration_value"] <= 365, "duration 1-365")
        need(value.get("duration_unit") in ("days", "months"), "duration_unit must be days or months")
        need(value.get("plan_code") in ("BASIC", "PRO", "PREMIUM"), "plan_code must be BASIC, PRO or PREMIUM")
    elif key == "grace_days_default":
        need(isinstance(value.get("days"), int) and 0 <= value["days"] <= 90, "grace days 0-90")
    elif key == "gst":
        need(isinstance(value.get("rate_bps"), int) and 0 <= value["rate_bps"] <= 2800, "GST rate 0-28%")
        need(isinstance(value.get("inclusive"), bool), "gst.inclusive must be true/false")
    elif key == "brand":
        need(value.get("logo") in LOGOS, f"logo must be one of {', '.join(LOGOS)}")
    elif key == "grievance":
        for f, n in (("name", 80), ("email", 120), ("phone", 20)):
            need(isinstance(value.get(f), str) and len(value[f].strip()) <= n, f"grievance.{f}: text up to {n}")
        email, phone = value["email"].strip(), value["phone"].strip()
        need(not email or re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is not None, "grievance.email is not valid")
        need(not phone or re.fullmatch(r"\+?[0-9 -]{8,20}", phone) is not None, "grievance.phone is not valid")
        value = {f: value[f].strip() for f in ("name", "email", "phone")}
    elif key == "company":
        for f, n in (("name", 120), ("address", 300), ("email", 120), ("city", 60)):
            need(isinstance(value.get(f), str) and len(value[f].strip()) <= n, f"company.{f}: text up to {n}")
        email = value["email"].strip()
        need(not email or re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is not None, "company.email is not valid")
        value = {f: value[f].strip() for f in ("name", "address", "email", "city")}
    elif key == "support":
        for f in ("whatsapp", "phone"):
            v = value.get(f)
            need(isinstance(v, str) and (not v.strip() or re.fullmatch(r"\+?[0-9 -]{8,20}", v.strip()) is not None),
                 f"support.{f} is not a valid number")
        value = {f: value[f].strip() for f in ("whatsapp", "phone")}
    elif key == "shipping_markup":
        need(value.get("type") in ("FIXED", "PERCENT") and isinstance(value.get("value_paise"), int), "invalid markup")
    return {k: value[k] for k in DEFAULTS[key]}


def put(db: Session, key: str, value: dict, admin_id: Any) -> tuple[dict, dict]:
    """Returns (old, new). Caller writes the audit entry and commits."""
    clean = validate(key, value)
    old = get(db, key)
    row = db.scalar(select(PlatformSetting).where(PlatformSetting.key == key))
    if row is None:
        db.add(PlatformSetting(key=key, value=clean, updated_by_admin_id=admin_id))
    else:
        row.value = clean
        row.updated_by_admin_id = admin_id
    return old, clean
