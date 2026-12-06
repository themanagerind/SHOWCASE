"""separate retailer accounts and shop approval

Owner decisions 2026-12-06:
- One phone may have two separate accounts: CUSTOMER (shopping, wallet, bookings, marketplace) and RETAILER (the
  shop). Their data never mix. `users.phone` is unique per account type.
- Every existing shop moves to a new RETAILER account with the same phone (name and language copied); the old
  account keeps all customer data. The shop's swap history moves with it. Old sessions stay on the customer
  account, so a shop owner logs in once more through the shop-owner login.
- A new shop is PENDING until the platform owner approves it. Shops that exist today are APPROVED.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-06 18:00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = '0017'
down_revision: str | None = '0016'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

account_type = postgresql.ENUM('CUSTOMER', 'RETAILER', name='account_type', create_type=False)
shop_approval = postgresql.ENUM('PENDING', 'APPROVED', 'REJECTED', name='shop_approval', create_type=False)


def upgrade() -> None:
    account_type.create(op.get_bind(), checkfirst=True)
    shop_approval.create(op.get_bind(), checkfirst=True)

    op.add_column('users', sa.Column('account_type', account_type, server_default='CUSTOMER', nullable=False))
    op.drop_constraint('uq_users_phone', 'users', type_='unique')
    op.create_unique_constraint('uq_users_phone_account_type', 'users', ['phone', 'account_type'])

    op.execute("""
        CREATE TEMP TABLE shop_split ON COMMIT DROP AS
        SELECT r.id AS retailer_id, r.user_id AS old_user_id, gen_random_uuid() AS new_user_id FROM retailers r
    """)
    op.execute("""
        INSERT INTO users (id, phone, name, preferred_language, is_active, last_login_at, account_type, created_at)
        SELECT s.new_user_id, u.phone, u.name, u.preferred_language, u.is_active, NULL, 'RETAILER', now()
        FROM shop_split s JOIN users u ON u.id = s.old_user_id
    """)
    op.execute("UPDATE retailers r SET user_id = s.new_user_id FROM shop_split s WHERE r.id = s.retailer_id")
    op.execute("""
        UPDATE product_swaps p SET performed_by_user_id = s.new_user_id FROM shop_split s
        WHERE p.retailer_id = s.retailer_id AND p.performed_by_user_id = s.old_user_id
    """)

    op.add_column('retailers', sa.Column('approval_status', shop_approval, server_default='APPROVED', nullable=False))
    op.alter_column('retailers', 'approval_status', server_default='PENDING')
    op.add_column('retailers', sa.Column('rejection_reason', sa.String(length=300), nullable=True))
    op.add_column('retailers', sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('retailers', sa.Column('reviewed_by_admin_id', sa.Uuid(), nullable=True))
    op.create_foreign_key(op.f('fk_retailers_reviewed_by_admin_id_admin_users'), 'retailers', 'admin_users',
                          ['reviewed_by_admin_id'], ['id'])


def downgrade() -> None:
    """Merge each retailer account back into the customer account with the same phone (creating one if needed).
    Shops that were never approved are kept (they become visible once they have a live plan)."""
    op.drop_constraint(op.f('fk_retailers_reviewed_by_admin_id_admin_users'), 'retailers', type_='foreignkey')
    op.drop_column('retailers', 'reviewed_by_admin_id')
    op.drop_column('retailers', 'reviewed_at')
    op.drop_column('retailers', 'rejection_reason')
    op.drop_column('retailers', 'approval_status')

    # A retailer account with no customer twin simply becomes the customer account.
    op.execute("""
        UPDATE users r SET account_type = 'CUSTOMER'
        WHERE r.account_type = 'RETAILER' AND NOT EXISTS (
            SELECT 1 FROM users c WHERE c.phone = r.phone AND c.account_type = 'CUSTOMER')
    """)
    op.execute("""
        INSERT INTO customers (id, user_id, created_at)
        SELECT gen_random_uuid(), u.id, now() FROM users u
        WHERE u.account_type = 'CUSTOMER' AND NOT EXISTS (SELECT 1 FROM customers c WHERE c.user_id = u.id)
          AND EXISTS (SELECT 1 FROM retailers r WHERE r.user_id = u.id)
    """)
    op.execute("""
        CREATE TEMP TABLE shop_merge ON COMMIT DROP AS
        SELECT r.id AS retailer_id, r.user_id AS old_user_id, c.id AS new_user_id
        FROM retailers r JOIN users ru ON ru.id = r.user_id AND ru.account_type = 'RETAILER'
        JOIN users c ON c.phone = ru.phone AND c.account_type = 'CUSTOMER'
    """)
    op.execute("UPDATE retailers r SET user_id = m.new_user_id FROM shop_merge m WHERE r.id = m.retailer_id")
    op.execute("""
        UPDATE product_swaps p SET performed_by_user_id = m.new_user_id FROM shop_merge m
        WHERE p.performed_by_user_id = m.old_user_id
    """)
    op.execute("""
        UPDATE notifications n SET user_id = m.new_user_id FROM shop_merge m WHERE n.user_id = m.old_user_id
    """)
    op.execute("DELETE FROM refresh_tokens WHERE user_id IN (SELECT id FROM users WHERE account_type = 'RETAILER')")
    op.execute("DELETE FROM users WHERE account_type = 'RETAILER'")

    op.drop_constraint('uq_users_phone_account_type', 'users', type_='unique')
    op.create_unique_constraint('uq_users_phone', 'users', ['phone'])
    op.drop_column('users', 'account_type')
    account_type.drop(op.get_bind(), checkfirst=True)
    shop_approval.drop(op.get_bind(), checkfirst=True)
