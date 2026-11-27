"""add product units

Revision ID: dfbfd9effbe3
Revises: ba1046a79d52
Create Date: 2026-11-28 04:36:09.077474

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'dfbfd9effbe3'
down_revision: Union[str, None] = 'ba1046a79d52'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Must come FIRST: the product_units foreign key below points at this constraint.
    op.create_unique_constraint('uq_products_tenant_id_id', 'products', ['tenant_id', 'id'])
    op.create_table('product_units',
    sa.Column('product_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=30), nullable=False),
    sa.Column('factor', sa.Numeric(precision=14, scale=3), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('tenant_id', sa.UUID(), nullable=False),
    sa.CheckConstraint('factor > 0', name=op.f('ck_product_units_factor_positive')),
    sa.ForeignKeyConstraint(['tenant_id', 'product_id'], ['products.tenant_id', 'products.id'], name='fk_product_units_tenant_id_product_id_products', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tenant_id'], ['tenants.id'], name=op.f('fk_product_units_tenant_id_tenants'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_product_units')),
    sa.UniqueConstraint('product_id', 'name', name='uq_product_units_product_id_name')
    )
    op.create_index(op.f('ix_product_units_tenant_id'), 'product_units', ['tenant_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_product_units_tenant_id'), table_name='product_units')
    op.drop_table('product_units')
    # Must come LAST: product_units' foreign key depends on it until that table is gone.
    op.drop_constraint('uq_products_tenant_id_id', 'products', type_='unique')