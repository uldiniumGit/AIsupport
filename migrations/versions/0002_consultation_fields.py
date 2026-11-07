"""Add consultation fields to applications.

Revision ID: 0002_consultation_fields
Revises: 0001_create_applications
Create Date: 2026-11-04
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0002_consultation_fields"
down_revision: Union[str, None] = "0001_create_applications"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("applications", sa.Column("consultation_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("applications", sa.Column("consultation_details", sa.JSON(), nullable=True))
    op.add_column("applications", sa.Column("consultation_status", sa.String(length=20), nullable=True))
    op.create_index(
        "uq_applications_consultation_slot",
        "applications",
        ["consultation_at"],
        unique=True,
        postgresql_where=sa.text("consultation_at IS NOT NULL AND consultation_status IN ('pending', 'confirmed')"),
    )
    op.create_index("ix_applications_consultation_at", "applications", ["consultation_at"])


def downgrade() -> None:
    op.drop_index("ix_applications_consultation_at", table_name="applications")
    op.drop_index("uq_applications_consultation_slot", table_name="applications")
    op.drop_column("applications", "consultation_status")
    op.drop_column("applications", "consultation_details")
    op.drop_column("applications", "consultation_at")
