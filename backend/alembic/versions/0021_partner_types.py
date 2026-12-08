"""Partner types (owner decision 2026-12-08): Product, Services, Manufacturer, plus types a SUPER_ADMIN adds.

Revision ID: 0021
Revises: 0020
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "partner_types",
        sa.Column("id", UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(20)),
        sa.Column("name", sa.String(40), nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("sort_order", sa.Integer, nullable=False, server_default="100"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_partner_types")),
    )
    op.create_index("uq_partner_types_name_lower", "partner_types", [sa.text("lower(name)")], unique=True)
    op.execute("INSERT INTO partner_types (code, name, sort_order) VALUES "
               "('PRODUCT', 'Product', 1), ('SERVICES', 'Services', 2), ('MANUFACTURER', 'Manufacturer', 3)")
    # Existing shops stay "not chosen" (owner decision 2026-12-08); the Partner picks on the next visit.
    op.add_column("retailers", sa.Column("partner_type_id", UUID(as_uuid=True)))
    op.create_foreign_key(op.f("fk_retailers_partner_type_id_partner_types"), "retailers", "partner_types",
                          ["partner_type_id"], ["id"])
    op.create_index("ix_retailers_partner_type_id", "retailers", ["partner_type_id"])


def downgrade() -> None:
    op.drop_index("ix_retailers_partner_type_id", table_name="retailers")
    op.drop_constraint(op.f("fk_retailers_partner_type_id_partner_types"), "retailers", type_="foreignkey")
    op.drop_column("retailers", "partner_type_id")
    op.drop_index("uq_partner_types_name_lower", table_name="partner_types")
    op.drop_table("partner_types")
