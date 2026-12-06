"""retailers are made by the SUPER_ADMIN

Owner decision 2026-12-06: everyone signs up as a normal user. A SUPER_ADMIN upgrades a user to retailer; from then
on that phone logs in straight to the retailer dashboard (the customer account is no longer opened). The admin can
take the role back: the shop is then SUSPENDED (hidden, nothing deleted).
- `users.retailer_granted_at`: set while the person is a retailer. Shop accounts that exist today keep working.
- `shop_approval` gets SUSPENDED.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-06 21:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0018'
down_revision: str | None = '0017'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE shop_approval ADD VALUE IF NOT EXISTS 'SUSPENDED'")
    op.add_column('users', sa.Column('retailer_granted_at', sa.DateTime(timezone=True), nullable=True))
    op.execute("""
        UPDATE users u SET retailer_granted_at = r.created_at FROM retailers r
        WHERE r.user_id = u.id AND u.account_type = 'RETAILER' AND r.deleted_at IS NULL
    """)


def downgrade() -> None:
    op.drop_column('users', 'retailer_granted_at')
    # Postgres cannot drop an enum value; SUSPENDED shops go back to REJECTED.
    op.execute("UPDATE retailers SET approval_status = 'REJECTED' WHERE approval_status = 'SUSPENDED'")
