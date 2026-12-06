from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


LOCAL_HOSTS = ("localhost", "127.0.0.1", "api")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # staging = a test server for real testers: fixed OTP for listed numbers, mock THE-MANAGER, Razorpay test keys.
    env: Literal["dev", "test", "staging", "prod"] = "dev"  # anything else ("Prod", "production") refuses to start
    database_url: str = "postgresql+psycopg://showcase:showcase@localhost:5432/showcase"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    refresh_token_days: int = 30  # sliding: unused for this long -> logged out
    admin_session_hours: int = 12  # admins are logged out this long after login, even if active

    otp_length: int = 6
    otp_ttl_seconds: int = 300
    otp_max_verify_attempts: int = 5
    otp_send_limit_per_phone_10min: int = 3
    otp_send_limit_per_phone_day: int = 10
    otp_send_limit_per_ip_hour: int = 30
    otp_verify_limit_per_ip_10min: int = 30

    public_base_url: str = "http://localhost:3000"
    cors_origins: list[str] = ["http://localhost:3000"]
    # Host headers the API answers to (QA: any Host used to be accepted). localhost, 127.0.0.1 and the
    # docker service name "api" are always allowed for health checks and the web app's server-side calls.
    allowed_hosts: list[str] = []

    # Razorpay (retailer plan billing). Empty = online payment off; admins record payments manually.
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""

    # THE-MANAGER wallet integration (SPEC 4.11) — flow not built yet
    the_manager_base_url: str = "http://localhost:8000"
    the_manager_api_key: str = ""

    # "console" prints OTPs to the log and is allowed only in dev/test. Production needs a real SMS provider.
    # "test" sends nothing: only TEST_PHONES may log in, with the fixed TEST_OTP_CODE (dev/test/staging only).
    sms_provider: str = "console"
    test_phones: list[str] = []  # e.g. ["9123456789", "9000000101"]
    test_otp_code: str = ""
    max_body_bytes: int = 1_000_000
    # Audit P5-01: requests per minute from one IP address to the API (0 = off). Generous because many mobile users
    # share one IP (carrier NAT); the per-action limits (OTP, bookings, uploads) stay the real guard.
    ip_requests_per_minute: int = 600
    # Folder where the backup service writes LAST_OK (mounted read-only into the API); /health/full checks it.
    backup_dir: str | None = None

    @field_validator("jwt_secret")
    @classmethod
    def _no_placeholder_secret(cls, v: str) -> str:
        if "CHANGE_ME" in v.upper():
            raise ValueError("JWT_SECRET is still the placeholder from .env.example — generate one: openssl rand -hex 32")
        return v

    @model_validator(mode="after")
    def _production_must_not_use_dev_settings(self) -> "Settings":
        problems = []
        if self.sms_provider == "test":
            if not self.test_phones:
                problems.append("SMS_PROVIDER=test needs TEST_PHONES (the numbers allowed to log in)")
            if not (self.test_otp_code.isascii() and self.test_otp_code.isdigit()
                    and len(self.test_otp_code) == self.otp_length):
                problems.append(f"TEST_OTP_CODE must be {self.otp_length} digits")
        if self.env in ("dev", "test"):
            if problems:
                raise ValueError("Invalid settings: " + "; ".join(problems))
            return self
        # staging and prod: a reachable server, so the same strict secrets/CORS rules apply to both.
        if len(self.jwt_secret) < 64:
            problems.append("JWT_SECRET must be at least 64 characters (openssl rand -hex 32)")
        if "showcase:showcase@" in self.database_url or "CHANGE_ME" in self.database_url:
            problems.append("DATABASE_URL uses a default/placeholder password")
        if self.sms_provider == "console":
            problems.append("SMS_PROVIDER=console would write OTP codes to the log")
        if any("localhost" in o for o in self.cors_origins):
            problems.append("CORS_ORIGINS still points at localhost")
        if not [h for h in self.allowed_hosts if h not in LOCAL_HOSTS]:
            problems.append('ALLOWED_HOSTS must list the API host name, e.g. ["api.showcase.in"]')
        if self.env == "staging" and self.sms_provider != "test":
            problems.append("ENV=staging needs SMS_PROVIDER=test (fixed OTP for TEST_PHONES only)")
        if self.env == "prod":
            if self.sms_provider == "test" or self.test_phones or self.test_otp_code:
                problems.append("SMS_PROVIDER=test / TEST_PHONES / TEST_OTP_CODE are not allowed in production")
            if self.the_manager_api_key in ("dev-shared-key",):
                problems.append("THE_MANAGER_API_KEY is the dev mock key")
        if problems:
            raise ValueError(f"Unsafe {'production' if self.env == 'prod' else 'staging'} settings: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
