"""Retailer leads, step 11 stage 1 (SPEC 4.10): customers showing interest, with their consent. PRO and PREMIUM."""
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.v1.retailers import wa_url
from app.core.dependencies import get_current_retailer
from app.db.session import get_db
from app.models import Retailer
from app.models.enums import LeadStatus
from app.services import lead_service

router = APIRouter(prefix="/retailers/me/leads", tags=["leads"])


class TopProductOut(BaseModel):
    name: str
    views: int


class LeadDetailsOut(BaseModel):
    product_views: int
    favourite: bool
    whatsapp_clicks: int
    call_clicks: int
    visit_days: int
    top_product: TopProductOut | None


class LeadOut(BaseModel):
    id: str
    name: str | None
    phone: str  # shown because the customer agreed that shops may contact them
    whatsapp_url: str | None
    score: int
    status: str
    details: LeadDetailsOut
    last_activity_at: datetime | None


class LeadsOut(BaseModel):
    hot_score: int
    window_days: int
    items: list[LeadOut]


class StatusIn(BaseModel):
    status: Literal["NEW", "CONTACTED", "CONVERTED", "DISMISSED"]


def _out(row: lead_service.LeadRow) -> LeadOut:
    l = row.lead
    return LeadOut(id=str(l.id), name=row.name, phone=row.phone, whatsapp_url=wa_url(row.phone), score=int(l.score),
                   status=l.status.value, details=LeadDetailsOut(**l.details), last_activity_at=l.last_activity_at)


@router.get("", response_model=LeadsOut)
def my_leads(dismissed: bool = Query(default=False), retailer: Retailer = Depends(get_current_retailer),
             db: Session = Depends(get_db)):
    rows = lead_service.list_leads(db, retailer, dismissed)
    return LeadsOut(hot_score=lead_service.HOT_SCORE, window_days=lead_service.WINDOW.days,
                    items=[_out(r) for r in rows])


@router.patch("/{lead_id}", response_model=LeadOut)
def set_status(lead_id: uuid.UUID, body: StatusIn, retailer: Retailer = Depends(get_current_retailer),
               db: Session = Depends(get_db)):
    return _out(lead_service.set_status(db, retailer, lead_id, LeadStatus(body.status)))
