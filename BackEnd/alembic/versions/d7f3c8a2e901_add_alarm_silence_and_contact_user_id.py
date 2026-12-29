"""add alarm silence state and per-user contacts

Revision ID: d7f3c8a2e901
Revises: c4e8a91b2d07
Create Date: 2026-12-29 12:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7f3c8a2e901"
down_revision: Union[str, Sequence[str], None] = "c4e8a91b2d07"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_column(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return any(c["name"] == column for c in inspector.get_columns(table))


def upgrade() -> None:
    if not _has_column("device_state", "alarm_active"):
        op.add_column("device_state", sa.Column("alarm_active", sa.Boolean(), nullable=True))
    if not _has_column("device_state", "silence_requested_at"):
        op.add_column("device_state", sa.Column("silence_requested_at", sa.String(), nullable=True))
    if not _has_column("contacts", "user_id"):
        op.add_column("contacts", sa.Column("user_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    for table, col in (
        ("contacts", "user_id"),
        ("device_state", "silence_requested_at"),
        ("device_state", "alarm_active"),
    ):
        if _has_column(table, col):
            op.drop_column(table, col)
