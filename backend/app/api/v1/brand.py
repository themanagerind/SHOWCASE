"""Public brand settings the app needs before login (owner request 2026-12-06)."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import settings_service

router = APIRouter(tags=["brand"])


class BrandOut(BaseModel):
    logo: str
    logo_url: str


@router.get("/brand", response_model=BrandOut)
def brand(db: Session = Depends(get_db)):
    """The logo chosen by the platform owner in admin Settings (dashboard watermark)."""
    logo = settings_service.get(db, "brand")["logo"]
    if logo not in settings_service.LOGOS:  # a stored value from an older list falls back to the default
        logo = settings_service.DEFAULTS["brand"]["logo"]
    return BrandOut(logo=logo, logo_url=f"/logos/{logo}.webp")
