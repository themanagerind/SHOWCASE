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


class LegalOut(BaseModel):
    grievance_name: str
    grievance_email: str
    grievance_phone: str
    grievance_set: bool  # false until the owner fills admin Settings -> Grievance Officer
    support_whatsapp_url: str | None = None  # "talk to us first" before deleting an account
    support_phone: str | None = None
    company_name: str = ""  # About / Terms; empty until the owner fills admin Settings -> Company details
    company_address: str = ""
    company_email: str = ""
    company_city: str = ""  # courts of this city for disputes (Terms)
    company_set: bool = False


@router.get("/legal", response_model=LegalOut)
def legal(db: Session = Depends(get_db)):
    """DPDP Act 2023 (audit P6-01): the contact shown on the public privacy page."""
    from app.api.v1.retailers import wa_url

    g, s, c = (settings_service.get(db, k) for k in ("grievance", "support", "company"))
    return LegalOut(grievance_name=g["name"], grievance_email=g["email"], grievance_phone=g["phone"],
                    grievance_set=bool(g["name"] and (g["email"] or g["phone"])),
                    support_whatsapp_url=wa_url(s["whatsapp"]), support_phone=s["phone"] or None,
                    company_name=c["name"], company_address=c["address"], company_email=c["email"],
                    company_city=c["city"], company_set=bool(c["name"] and c["address"]))
