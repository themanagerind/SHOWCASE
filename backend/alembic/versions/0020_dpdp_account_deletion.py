"""DPDP account deletion (audit P6-01): customer self-delete with a 120-day restore window, retailer delete requests.

Revision ID: 0020
Revises: 0019
"""
import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Open bookings of a customer who deletes their account are cancelled with the points returned (frozen).
    op.execute("ALTER TYPE booking_status ADD VALUE IF NOT EXISTS 'CANCELLED_BY_CUSTOMER'")
    # After 120 days the frozen points of a deleted account are set to 0 by this ledger entry.
    op.execute("ALTER TYPE wallet_entry_type ADD VALUE IF NOT EXISTS 'ACCOUNT_DELETED'")
    # A retailer asks; a SUPER_ADMIN decides (owner decision 2026-12-06).
    op.add_column("retailers", sa.Column("deletion_requested_at", sa.DateTime(timezone=True)))
    # The daily purge looks for accounts deleted more than 120 days ago.
    op.create_index("ix_customers_deleted_at", "customers", ["deleted_at"],
                    postgresql_where=sa.text("deleted_at IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("ix_customers_deleted_at", table_name="customers")
    op.drop_column("retailers", "deletion_requested_at")
    # Postgres cannot drop enum values; the two new values stay unused.
