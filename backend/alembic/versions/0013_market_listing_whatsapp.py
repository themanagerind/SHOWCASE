"""market listing whatsapp button

SPEC 4.13 step 9b (owner decision 2026-12-05): no in-app chat; the seller chooses per listing whether buyers
see a "Chat on WhatsApp" button that opens their login number (default on).

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-05 13:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0013'
down_revision: str | None = '0012'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('market_listings', sa.Column('show_whatsapp', sa.Boolean(), server_default='true', nullable=False))


def downgrade() -> None:
    op.drop_column('market_listings', 'show_whatsapp')
