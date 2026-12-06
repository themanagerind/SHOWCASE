"""marketplace: one photo per item, no shop owners, closed items leave with their photo

SPEC 4.13 (owner decisions 2026-12-06). Data clean-up only, no schema change:
- shop owners cannot sell here: their unsold items are deleted (photos go by ON DELETE CASCADE);
- one photo per item: a live item keeps only its first (cover) photo;
- removed and expired items are deleted with their photo (no renewal any more);
- a sold item keeps a bare record for the profile's "items sold" count, without its photo.

The downgrade cannot bring deleted photos or items back; it changes nothing.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-06 12:00:00
"""
from collections.abc import Sequence

from alembic import op


revision: str = '0016'
down_revision: str | None = '0015'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        DELETE FROM market_listings l USING customers c, retailers r
        WHERE l.seller_customer_id = c.id AND r.user_id = c.user_id AND r.deleted_at IS NULL
          AND l.status <> 'SOLD'
    """)
    op.execute("""
        DELETE FROM market_photos p USING market_listings l, customers c, retailers r
        WHERE p.listing_id = l.id AND l.seller_customer_id = c.id AND r.user_id = c.user_id
          AND r.deleted_at IS NULL
    """)
    op.execute("DELETE FROM market_listings WHERE status = 'REMOVED' OR (status = 'ACTIVE' AND expires_at <= now())")
    op.execute("""
        DELETE FROM market_photos p USING market_listings l
        WHERE p.listing_id = l.id AND l.status = 'SOLD'
    """)
    op.execute("""
        DELETE FROM market_photos p
        WHERE p.listing_id IS NOT NULL AND p.id <> (
            SELECT p2.id FROM market_photos p2 WHERE p2.listing_id = p.listing_id
            ORDER BY p2.position, p2.id LIMIT 1)
    """)
    op.execute("UPDATE market_photos SET position = 0 WHERE listing_id IS NOT NULL")


def downgrade() -> None:
    pass  # deleted items and photos cannot be restored
