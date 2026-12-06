"""lead scoring stage 1

SPEC 4.10 step 11 (owner decisions 2026-12-05): rule-based leads over the last 30 days, hot at score >= 10,
for PRO and PREMIUM. Adds the score details and last activity to `leads`, and turns `ml_leads` on for PRO.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-05 16:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = '0015'
down_revision: str | None = '0014'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('leads', sa.Column('details', postgresql.JSONB(astext_type=sa.Text()), server_default='{}',
                                     nullable=False))
    op.add_column('leads', sa.Column('last_activity_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_leads_retailer_status', 'leads', ['retailer_id', 'status'], unique=False)
    op.execute("UPDATE plans SET features = jsonb_set(features, '{ml_leads}', 'true') WHERE code = 'PRO'")


def downgrade() -> None:
    op.execute("UPDATE plans SET features = jsonb_set(features, '{ml_leads}', 'false') WHERE code = 'PRO'")
    op.drop_index('ix_leads_retailer_status', table_name='leads')
    op.drop_column('leads', 'last_activity_at')
    op.drop_column('leads', 'details')
