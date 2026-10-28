"""Add durable AI analysis state to materials."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("materials") as batch_op:
        batch_op.add_column(
            sa.Column(
                "analysis_status",
                sa.String(length=20),
                server_default="not_requested",
                nullable=False,
            )
        )
        batch_op.add_column(sa.Column("ai_summary", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("ai_details", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("analysis_model", sa.String(length=100), nullable=True))
        batch_op.add_column(
            sa.Column("analysis_prompt_version", sa.String(length=64), nullable=True)
        )
        batch_op.add_column(
            sa.Column("analysis_attempts", sa.Integer(), server_default="0", nullable=False)
        )
        batch_op.add_column(
            sa.Column("analysis_error_code", sa.String(length=64), nullable=True)
        )
        batch_op.add_column(sa.Column("analysis_started_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("analysis_completed_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("analysis_next_retry_at", sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column("analysis_lease_token", sa.String(length=36), nullable=True)
        )
        batch_op.add_column(sa.Column("analysis_lease_expires_at", sa.DateTime(), nullable=True))
        batch_op.create_check_constraint(
            "ck_materials_analysis_status",
            "analysis_status IN ('not_requested', 'pending', 'processing', 'succeeded', 'failed')",
        )

    op.create_index(
        "ix_materials_analysis_queue",
        "materials",
        [
            "analysis_status",
            "analysis_next_retry_at",
            "analysis_lease_expires_at",
            "id",
        ],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_materials_analysis_queue", table_name="materials")
    with op.batch_alter_table("materials") as batch_op:
        batch_op.drop_constraint("ck_materials_analysis_status", type_="check")
        batch_op.drop_column("analysis_lease_expires_at")
        batch_op.drop_column("analysis_lease_token")
        batch_op.drop_column("analysis_next_retry_at")
        batch_op.drop_column("analysis_completed_at")
        batch_op.drop_column("analysis_started_at")
        batch_op.drop_column("analysis_error_code")
        batch_op.drop_column("analysis_attempts")
        batch_op.drop_column("analysis_prompt_version")
        batch_op.drop_column("analysis_model")
        batch_op.drop_column("ai_details")
        batch_op.drop_column("ai_summary")
        batch_op.drop_column("analysis_status")
