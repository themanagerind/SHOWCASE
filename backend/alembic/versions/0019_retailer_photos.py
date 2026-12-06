"""retailer photo upload, photo limit per plan

Owner decision 2026-12-06: retailers upload shop and product photos from the phone (compressed, EXIF removed).
The number of photos per product and for the shop depends on the plan (`max_photos`: BASIC 2, PRO 4, PREMIUM 8);
the SUPER_ADMIN can change it on the Plans page.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-06 23:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0019'
down_revision: str | None = '0018'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULTS = {"BASIC": 2, "PRO": 4, "PREMIUM": 8}


def upgrade() -> None:
    op.create_table(
        'shop_photos',
        sa.Column('retailer_id', postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column('data', sa.LargeBinary(), nullable=False),
        sa.Column('width', sa.Integer(), nullable=False),
        sa.Column('height', sa.Integer(), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('id', postgresql.UUID(as_uuid=True), server_default=sa.text('gen_random_uuid()'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['retailer_id'], ['retailers.id'], name=op.f('fk_shop_photos_retailer_id_retailers'),
                                ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_shop_photos')),
    )
    op.create_index(op.f('ix_shop_photos_retailer_id'), 'shop_photos', ['retailer_id'], unique=False)
    for code, n in DEFAULTS.items():
        op.execute(sa.text("UPDATE plans SET features = features || jsonb_build_object('max_photos', :n) "
                           "WHERE code = :code AND NOT features ? 'max_photos'").bindparams(n=n, code=code))


def downgrade() -> None:
    op.execute("UPDATE plans SET features = features - 'max_photos'")
    op.drop_index(op.f('ix_shop_photos_retailer_id'), table_name='shop_photos')
    op.drop_table('shop_photos')
