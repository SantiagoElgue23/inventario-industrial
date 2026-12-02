"""Propuestas de cambios del asistente CIRA.

Cada propuesta guarda las operaciones que CIRA sugiere (ingresos, retiros,
ajustes y traslados) y su estado; se aplican solo cuando la persona confirma.

Revision ID: e8c3f5a7d2b9
Revises: d7b2e4a6c1f8
"""
from alembic import op
import sqlalchemy as sa

revision = "e8c3f5a7d2b9"
down_revision = "d7b2e4a6c1f8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "assistant_proposals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "conversation_id", sa.Integer(),
            sa.ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("app_users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tool_use_id", sa.String(64), nullable=False),
        sa.Column("operations", sa.JSON(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'applied', 'cancelled', 'replaced')",
            name="ck_assistant_proposals_status",
        ),
    )
    op.create_index("ix_assistant_proposals_conversation_id", "assistant_proposals", ["conversation_id"])


def downgrade():
    op.drop_index("ix_assistant_proposals_conversation_id", table_name="assistant_proposals")
    op.drop_table("assistant_proposals")
