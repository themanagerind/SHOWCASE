"""market listing details

SPEC 4.13 (owner decision 2026-12-05): optional brand, model, purchase year, bill, warranty, price negotiable,
and category-specific details (checked by the app). Only title, price, photos and condition are required.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-05 14:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = '0014'
down_revision: str | None = '0013'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('market_listings', sa.Column('brand', sa.String(length=40), nullable=True))
    op.add_column('market_listings', sa.Column('model', sa.String(length=60), nullable=True))
    op.add_column('market_listings', sa.Column('purchase_year', sa.SmallInteger(), nullable=True))
    op.add_column('market_listings', sa.Column('has_bill', sa.Boolean(), nullable=True))
    op.add_column('market_listings', sa.Column('has_warranty', sa.Boolean(), nullable=True))
    op.add_column('market_listings', sa.Column('price_negotiable', sa.Boolean(), nullable=True))
    op.add_column('market_listings', sa.Column('details', postgresql.JSONB(astext_type=sa.Text()),
                                               server_default='{}', nullable=False))
    op.create_check_constraint(op.f('ck_market_listings_purchase_year_range'), 'market_listings',
                               'purchase_year IS NULL OR purchase_year BETWEEN 1950 AND 2100')
    op.create_check_constraint(op.f('ck_market_listings_details_object'), 'market_listings',
                               "jsonb_typeof(details) = 'object'")


def downgrade() -> None:
    op.drop_constraint(op.f('ck_market_listings_details_object'), 'market_listings', type_='check')
    op.drop_constraint(op.f('ck_market_listings_purchase_year_range'), 'market_listings', type_='check')
    for col in ('details', 'price_negotiable', 'has_warranty', 'has_bill', 'purchase_year', 'model', 'brand'):
        op.drop_column('market_listings', col)
