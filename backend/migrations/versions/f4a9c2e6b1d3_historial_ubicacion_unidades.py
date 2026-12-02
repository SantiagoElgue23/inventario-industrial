"""Historial de ubicación de las unidades individuales.

Registra cada cambio de ubicación de una unidad (alta, traslado, salida a un
trabajo y devolución) con la cuenta que lo hizo.

Revision ID: f4a9c2e6b1d3
Revises: e8c3f5a7d2b9
"""
from alembic import op
import sqlalchemy as sa

revision = "f4a9c2e6b1d3"
down_revision = "e8c3f5a7d2b9"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "asset_location_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("asset_id", sa.Integer(), sa.ForeignKey("assets.id"), nullable=False),
        sa.Column("from_location_id", sa.Integer(), sa.ForeignKey("locations.id"), nullable=True),
        sa.Column("to_location_id", sa.Integer(), sa.ForeignKey("locations.id"), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("app_users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_index("ix_asset_location_changes_asset_id", "asset_location_changes", ["asset_id"])
    op.create_index("ix_asset_location_changes_created_by_id", "asset_location_changes", ["created_by_id"])


def downgrade():
    op.drop_index("ix_asset_location_changes_created_by_id", table_name="asset_location_changes")
    op.drop_index("ix_asset_location_changes_asset_id", table_name="asset_location_changes")
    op.drop_table("asset_location_changes")
