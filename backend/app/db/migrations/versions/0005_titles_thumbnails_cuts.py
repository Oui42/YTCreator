"""titles, thumbnails, rough cuts (stage 5)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("script") as batch:
        batch.add_column(sa.Column("extras", sa.JSON(), nullable=True))
    op.create_table(
        "thumbnail",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("channel_profile.id"), nullable=False),
        sa.Column("script_id", sa.Integer(), sa.ForeignKey("script.id"), nullable=False),
        sa.Column("batch", sa.Integer(), nullable=False),
        sa.Column("n", sa.Integer(), nullable=False),
        sa.Column("concept", sa.JSON(), nullable=True),
        sa.Column("background", sa.JSON(), nullable=True),
        sa.Column("image_path", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("created_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
    )
    op.create_index("ix_thumbnail_profile_id", "thumbnail", ["profile_id"])
    op.create_index("ix_thumbnail_script_id", "thumbnail", ["script_id"])
    op.create_table(
        "rough_cut",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("profile_id", sa.Integer(), sa.ForeignKey("channel_profile.id"), nullable=False),
        sa.Column("script_id", sa.Integer(), sa.ForeignKey("script.id"), nullable=True),
        sa.Column("source_path", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("status", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=True),
        sa.Column("media", sa.JSON(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("xml_path", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("created_at", sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
    )
    op.create_index("ix_rough_cut_profile_id", "rough_cut", ["profile_id"])
    op.create_index("ix_rough_cut_script_id", "rough_cut", ["script_id"])


def downgrade() -> None:
    op.drop_index("ix_rough_cut_script_id", table_name="rough_cut")
    op.drop_index("ix_rough_cut_profile_id", table_name="rough_cut")
    op.drop_table("rough_cut")
    op.drop_index("ix_thumbnail_script_id", table_name="thumbnail")
    op.drop_index("ix_thumbnail_profile_id", table_name="thumbnail")
    op.drop_table("thumbnail")
    with op.batch_alter_table("script") as batch:
        batch.drop_column("extras")
