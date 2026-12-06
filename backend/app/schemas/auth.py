import uuid

from typing import Literal

from pydantic import BaseModel, Field


class OtpRequestIn(BaseModel):
    phone: str = Field(min_length=10, max_length=20)


class OtpRequestOut(BaseModel):
    phone: str
    expires_in_seconds: int


class OtpVerifyIn(BaseModel):
    phone: str = Field(min_length=10, max_length=20)
    code: str = Field(pattern=r"^\d{4,8}$")
    # Ignored since 2026-12-06 (one login; the server picks the account). Kept so older app versions still work.
    account_type: Literal["CUSTOMER", "RETAILER"] | None = None


class RefreshIn(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    id: uuid.UUID
    phone: str
    name: str | None
    preferred_language: str
    account_type: str
    roles: list[str]


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut
