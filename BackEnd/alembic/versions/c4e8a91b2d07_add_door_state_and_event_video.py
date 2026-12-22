"""add door state and event video

Revision ID: c4e8a91b2d07
Revises: bf5f05dc1003
Create Date: 2026-12-22 16:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c4e8a91b2d07"
down_revision: Union[str, Sequence[str], None] = "bf5f05dc1003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_column(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(c["name"] == column for c in inspector.get_columns(table))


def upgrade() -> None:
    if not _has_column("device_state", "door_open"):
        op.add_column("device_state", sa.Column("door_open", sa.Boolean(), nullable=True))
    if not _has_column("device_state", "door_updated_at"):
        op.add_column("device_state", sa.Column("door_updated_at", sa.String(), nullable=True))
    if not _has_column("broadcasts_events", "video_url"):
        op.add_column("broadcasts_events", sa.Column("video_url", sa.String(), nullable=True))
    if not _has_column("devices", "face_label"):
        op.add_column("devices", sa.Column("face_label", sa.String(), nullable=True))
    if not _has_column("devices", "face_profiles"):
        op.add_column("devices", sa.Column("face_profiles", sa.Text(), nullable=True))
    if not _has_column("devices", "face_delete_target"):
        op.add_column("devices", sa.Column("face_delete_target", sa.String(), nullable=True))


def downgrade() -> None:
    if _has_column("devices", "face_delete_target"):
        op.drop_column("devices", "face_delete_target")
    if _has_column("devices", "face_profiles"):
        op.drop_column("devices", "face_profiles")
    if _has_column("devices", "face_label"):
        op.drop_column("devices", "face_label")
    if _has_column("broadcasts_events", "video_url"):
        op.drop_column("broadcasts_events", "video_url")
    if _has_column("device_state", "door_updated_at"):
        op.drop_column("device_state", "door_updated_at")
    if _has_column("device_state", "door_open"):
        op.drop_column("device_state", "door_open")
