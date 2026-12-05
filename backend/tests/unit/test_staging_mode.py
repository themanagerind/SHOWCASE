"""Staging (test server): fixed OTP only for the listed test numbers; production never accepts these settings."""
import fakeredis
import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import Forbidden, Unauthorized
from app.services.otp_service import OtpService
from app.services.sms import NoSmsSender

STRONG = "a" * 64
SERVER = dict(jwt_secret=STRONG, database_url="postgresql+psycopg://app:s3cret@db/showcase",
              cors_origins=["https://test.showcase.in"], allowed_hosts=["api.test.showcase.in"])


def staging(**kw) -> Settings:
    base = dict(env="staging", sms_provider="test", test_phones=["9123456789", "+919000000101"], test_otp_code="246810")
    return Settings(**{**base, **SERVER, **kw})


def test_staging_starts_with_test_numbers_and_fixed_code():
    s = staging(the_manager_api_key="dev-shared-key")  # mock THE-MANAGER is fine on a test server
    assert s.env == "staging"


def test_staging_keeps_the_strict_server_rules():
    with pytest.raises(ValidationError) as e:
        Settings(env="staging", jwt_secret="b" * 40, sms_provider="console")
    msg = str(e.value)
    for part in ("at least 64", "DATABASE_URL", "SMS_PROVIDER=console", "localhost", "SMS_PROVIDER=test"):
        assert part in msg


@pytest.mark.parametrize("kw,part", [
    (dict(test_phones=[]), "TEST_PHONES"),
    (dict(test_otp_code=""), "TEST_OTP_CODE"),
    (dict(test_otp_code="12345"), "TEST_OTP_CODE"),
    (dict(test_otp_code="१२३४५६"), "TEST_OTP_CODE"),
])
def test_test_sms_needs_numbers_and_a_six_digit_code(kw, part):
    with pytest.raises(ValidationError, match=part):
        staging(**kw)


def test_production_refuses_test_login():
    for kw in (dict(sms_provider="test", test_phones=["9123456789"], test_otp_code="246810"),
               dict(sms_provider="msg91", test_phones=["9123456789"]),
               dict(sms_provider="msg91", test_otp_code="246810")):
        with pytest.raises(ValidationError, match="not allowed in production"):
            Settings(env="prod", **{**SERVER, **kw})


def test_only_listed_numbers_get_the_fixed_otp():
    redis = fakeredis.FakeRedis(decode_responses=True)
    otp = OtpService(redis, NoSmsSender(), staging())
    assert otp.request("9123456789", "1.1.1.1") == "+919123456789"
    assert otp.verify("9123456789", "246810") == "+919123456789"
    assert otp.request("9000000101", "1.1.1.1") == "+919000000101"  # listed with +91 in .env
    with pytest.raises(Unauthorized):
        otp.verify("9000000101", "111111")  # wrong code still counts as a failed attempt
    with pytest.raises(Forbidden) as e:
        otp.request("9876543210", "1.1.1.1")  # not listed: no login at all
    assert e.value.code == "not_test_number"


def test_fixed_otp_is_still_single_use_and_rate_limited():
    redis = fakeredis.FakeRedis(decode_responses=True)
    otp = OtpService(redis, NoSmsSender(), staging())
    otp.request("9123456789", "1.1.1.1")
    otp.verify("9123456789", "246810")
    with pytest.raises(Unauthorized):
        otp.verify("9123456789", "246810")  # used once already


def test_app_info_shows_test_mode_only_on_a_test_server(client, monkeypatch):
    from app import main

    assert client.get("/api/v1/app-info").json() == {"test_mode": False}
    monkeypatch.setattr(main, "_s", staging())
    assert client.get("/api/v1/app-info").json() == {"test_mode": True}
