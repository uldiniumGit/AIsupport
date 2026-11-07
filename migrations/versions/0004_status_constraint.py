"""Constrain consultation status values.

Revision ID: 0004_status_constraint
Revises: 0003_app_fields
Create Date: 2026-11-05
"""
from typing import Sequence, Union

from alembic import op


revision: str = "0004_status_constraint"
down_revision: Union[str, None] = "0003_app_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_check_constraint(
        "ck_applications_consultation_status",
        "applications",
        "consultation_status IN ('pending', 'confirmed')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_applications_consultation_status", "applications", type_="check")
