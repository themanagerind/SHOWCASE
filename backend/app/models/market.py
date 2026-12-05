"""Community Marketplace: used items between people (SPEC 4.13)."""
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Model
from app.models.enums import (
    MARKET_CATEGORIES,
    MarketCondition,
    MarketListingStatus,
    MarketMessageKind,
    MarketPhotoPurpose,
    NumberRequestStatus,
)
from app.models.types import geo_point, pg_enum

MAX_PRICE_PAISE = 10**10  # ₹10 crore: far above any used item, stops typos/overflow


class MarketListing(Model):
    __tablename__ = "market_listings"
    __table_args__ = (
        CheckConstraint(f"price_paise >= 0 AND price_paise <= {MAX_PRICE_PAISE}", name="price_range"),
        CheckConstraint("category IN (" + ", ".join(f"'{c}'" for c in MARKET_CATEGORIES) + ")", name="category_known"),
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


# ---------- step 9b: chat, number sharing, block (SPEC 4.13) ----------

class MarketChat(Model):
    """One conversation per buyer per listing. Only the buyer and the seller can open it."""
    __tablename__ = "market_chats"
    __table_args__ = (
        UniqueConstraint("listing_id", "buyer_customer_id"),
        CheckConstraint("buyer_customer_id <> seller_customer_id", name="not_own_listing"),
        Index("ix_market_chats_buyer_last", "buyer_customer_id", "last_message_at"),
        Index("ix_market_chats_seller_last", "seller_customer_id", "last_message_at"),
        Index("ix_market_chats_last_message", "last_message_at"),
    )

    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("market_listings.id", ondelete="CASCADE"))
    buyer_customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    seller_customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    buyer_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seller_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MarketMessage(Model):
    """Never edited (DB trigger); deleted only with its chat by the 90-day cleanup."""
    __tablename__ = "market_messages"
    __table_args__ = (
        CheckConstraint("char_length(body) <= 1000", name="body_length"),
        Index("ix_market_messages_chat_created", "chat_id", "created_at"),
    )

    chat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("market_chats.id", ondelete="CASCADE"))
    sender_customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    kind: Mapped[MarketMessageKind] = mapped_column(pg_enum(MarketMessageKind, "market_message_kind"))
    body: Mapped[str | None] = mapped_column(String(1000))


class MarketNumberShare(Model):
    """Whose number the other person in this chat may see. The number itself is read from users.phone."""
    __tablename__ = "market_number_shares"
    __table_args__ = (UniqueConstraint("chat_id", "owner_customer_id"),)

    chat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("market_chats.id", ondelete="CASCADE"))
    owner_customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))


class MarketNumberRequest(Model):
    __tablename__ = "market_number_requests"
    __table_args__ = (
        Index("uq_market_number_requests_one_pending", "chat_id", "requester_customer_id", unique=True,
              postgresql_where="status = 'PENDING'"),
        Index("ix_market_number_requests_chat", "chat_id", "created_at"),
    )

    chat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("market_chats.id", ondelete="CASCADE"))
    requester_customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    status: Mapped[NumberRequestStatus] = mapped_column(
        pg_enum(NumberRequestStatus, "market_number_request_status"), default=NumberRequestStatus.PENDING,
        server_default="PENDING")
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MarketBlock(Model):
    """Per person: blocks chats, messages and number requests between the two, both directions."""
    __tablename__ = "market_blocks"
    __table_args__ = (
        UniqueConstraint("blocker_customer_id", "blocked_customer_id"),
        CheckConstraint("blocker_customer_id <> blocked_customer_id", name="not_self"),
        Index("ix_market_blocks_blocked", "blocked_customer_id"),
    )

    blocker_customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
    blocked_customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("customers.id"))
