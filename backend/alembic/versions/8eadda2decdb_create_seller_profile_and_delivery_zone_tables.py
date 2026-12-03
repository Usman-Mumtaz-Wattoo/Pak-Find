"""create_seller_profile_and_delivery_zone_tables

Revision ID: 8eadda2decdb
Revises: 7b0967bbe6bc
Create Date: 2026-11-07 22:28:50.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8eadda2decdb'
down_revision: Union[str, Sequence[str], None] = '7b0967bbe6bc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create seller_profiles and seller_delivery_zones tables."""

    # Create seller_profiles table
    op.create_table(
        'seller_profiles',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('business_name', sa.String(length=150), nullable=False),
        sa.Column('slug', sa.String(length=150), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('city', sa.String(length=100), nullable=False),
        sa.Column('primary_area', sa.String(length=100), nullable=False),
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('business_phone', sa.String(length=20), nullable=True),
        sa.Column('verification_status', sa.String(length=20), server_default='draft', nullable=False),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('slug'),
        sa.UniqueConstraint('user_id'),
    )
    op.create_index(op.f('ix_seller_profiles_city'), 'seller_profiles', ['city'], unique=False)
    op.create_index(op.f('ix_seller_profiles_primary_area'), 'seller_profiles', ['primary_area'], unique=False)
    op.create_index(op.f('ix_seller_profiles_slug'), 'seller_profiles', ['slug'], unique=True)
    op.create_index(op.f('ix_seller_profiles_user_id'), 'seller_profiles', ['user_id'], unique=True)

    # Create seller_delivery_zones table
    op.create_table(
        'seller_delivery_zones',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('seller_id', sa.UUID(), nullable=False),
        sa.Column('city', sa.String(length=100), nullable=False),
        sa.Column('area_name', sa.String(length=100), nullable=False),
        sa.Column('delivery_fee_paisa', sa.BigInteger(), server_default='0', nullable=False),
        sa.Column('estimated_delivery_days', sa.Integer(), server_default='1', nullable=False),
        sa.Column('is_pickup_available', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('created_at', sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['seller_id'], ['seller_profiles.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_seller_delivery_zones_seller_id'), 'seller_delivery_zones', ['seller_id'], unique=False)


def downgrade() -> None:
    """Drop seller_delivery_zones and seller_profiles tables."""
    op.drop_index(op.f('ix_seller_delivery_zones_seller_id'), table_name='seller_delivery_zones')
    op.drop_table('seller_delivery_zones')

    op.drop_index(op.f('ix_seller_profiles_user_id'), table_name='seller_profiles')
    op.drop_index(op.f('ix_seller_profiles_slug'), table_name='seller_profiles')
    op.drop_index(op.f('ix_seller_profiles_primary_area'), table_name='seller_profiles')
    op.drop_index(op.f('ix_seller_profiles_city'), table_name='seller_profiles')
    op.drop_table('seller_profiles')
