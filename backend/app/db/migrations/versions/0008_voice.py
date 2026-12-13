"""voice and voice-over (stage 7): the creator's voice (consent, reference sample) and generated voice-overs

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("channel_profile") as batch:
        batch.add_column(sa.Column("voice", sa.JSON(), nullable=True))
    op.create_table(
        "voiceover",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "profile_id", sa.Integer(), sa.ForeignKey("channel_profile.id"), nullable=False, index=True
        ),
        sa.Column("script_id", sa.Integer(), sa.ForeignKey("script.id"), nullable=False, index=True),
        sa.Column("status", sa.String(), nullable=False, server_default="processing"),
        sa.Column("settings", sa.JSON(), nullable=True),
        sa.Column("chunks", sa.JSON(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("audio_path", sa.String(), nullable=False, server_default=""),
        sa.Column("avatar", sa.JSON(), nullable=True),
        sa.Column("rough_cut_id", sa.Integer(), sa.ForeignKey("rough_cut.id"), nullable=True),
        sa.Column("error", sa.String(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("voiceover")
    with op.batch_alter_table("channel_profile") as batch:
        batch.drop_column("voice")
