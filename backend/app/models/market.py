"""Community Marketplace: used items between people (SPEC 4.13)."""
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Model
from app.models.enums import MARKET_CATEGORIES, MarketCondition, MarketListingStatus, MarketPhotoPurpose
from app.models.types import geo_point, pg_enum

MAX_PRICE_PAISE = 10**10  # ₹10 crore: far above any used item, stops typos/overflow


class MarketListing(Model):
    __tablename__ = "market_listings"
    __table_args__ = (
        CheckConstraint(f"price_paise >= 0 AND price_paise <= {MAX_PRICE_PAISE}", name="price_range"),
        CheckConstraint("category IN (" + ", ".join(f"'{c}'" for c in MARKET_CATEGORIES) + ")", name="category_known"),
        CheckConstraint("purchase_year IS NULL OR purchase_year BETWEEN 1950 AND 2100", name="purchase_year_range"),
        CheckConstraint("jsonb_typeof(details) = 'object'", name="details_object"),
        Index("ix_market_listings_location", "location", postgresql_using="gist"),
        Index("ix_market_listings_seller_status", "seller_customer_id", "status"),
        Index("ix_market_listings_status_expires", "status", "expires_at"),
    )

    seller_customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    title: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(String(2000))
    category: Mapped[str] = mapped_column(String(20))
    price_paise: Mapped[int] = mapped_column(BigInteger)
    condition: Mapped[MarketCondition] = mapped_column(pg_enum(MarketCondition, "market_condition"))
    # Stored rounded to ~100 m (3 decimals); never returned by the API, only a rounded distance.
    location = mapped_column(geo_point(), nullable=False)
    locality: Mapped[str | None] = mapped_column(String(80))
    city: Mapped[str] = mapped_column(String(80))
    society_name: Mapped[str | None] = mapped_column(String(120))  # snapshot for the "my society" filter
    status: Mapped[MarketListingStatus] = mapped_column(
        pg_enum(MarketListingStatus, "market_listing_status"), default=MarketListingStatus.ACTIVE,
        server_default="ACTIVE",
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sold_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Seller's choice: show a "Chat on WhatsApp" button (opens their login number). Step 9b, owner decision.
    show_whatsapp: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Optional details (owner decision 2026-12-05): only title, price, photos and condition are required.
    brand: Mapped[str | None] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(60))
    purchase_year: Mapped[int | None] = mapped_column(SmallInteger)
    has_bill: Mapped[bool | None] = mapped_column(Boolean)
    has_warranty: Mapped[bool | None] = mapped_column(Boolean)
    price_negotiable: Mapped[bool | None] = mapped_column(Boolean)  # None = not said, False = fixed price
    # Category-specific extras, checked by market_service.clean_details (e.g. mobiles: storage_gb, ram_gb).
    details: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")


class MarketPhoto(Model):
    __tablename__ = "market_photos"
    __table_args__ = (
        CheckConstraint("position >= 0 AND position < 5", name="position_range"),
        Index("ix_market_photos_listing", "listing_id", "position"),
    )

    owner_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    purpose: Mapped[MarketPhotoPurpose] = mapped_column(pg_enum(MarketPhotoPurpose, "market_photo_purpose"))
    listing_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("market_listings.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    # Re-encoded JPEG without EXIF (SPEC 4.13); small enough to keep in Postgres.
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    size_bytes: Mapped[int] = mapped_column(Integer)
    attached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
