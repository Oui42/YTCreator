"""channel style guide and own video summaries (ChannelAnalyst)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("channel_profile") as batch:
        batch.add_column(sa.Column("style_guide", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("style_analyzed_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=True))
    with op.batch_alter_table("own_video") as batch:
        batch.add_column(sa.Column("summary", sa.Text(), nullable=True))
        batch.add_column(sa.Column("topics", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("own_video") as batch:
        batch.drop_column("topics")
        batch.drop_column("summary")
    with op.batch_alter_table("channel_profile") as batch:
        batch.drop_column("style_analyzed_at")
        batch.drop_column("style_guide")
