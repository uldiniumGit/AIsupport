"""Replace legacy application data with consultation fields.

Revision ID: 0003_app_fields
Revises: 0002_consultation_fields
Create Date: 2026-11-05
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0003_app_fields"
down_revision: Union[str, None] = "0002_consultation_fields"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("applications", sa.Column("industry", sa.String(length=500), nullable=True))
    op.add_column("applications", sa.Column("problem", sa.Text(), nullable=True))
    op.add_column("applications", sa.Column("telegram_contact", sa.String(length=200), nullable=True))
    op.add_column("applications", sa.Column("consultation_status_new", sa.String(length=20), nullable=True))

    op.execute(
        """
        UPDATE applications
        SET industry = COALESCE(consultation_details->>'industry', company, 'Не указано'),
            problem = COALESCE(consultation_details->>'problem', description, 'Не указано'),
            telegram_contact = CASE
                WHEN consultation_details->>'telegram_contact' ~ '^(@[A-Za-z0-9_]{5,32}|https://t[.]me/[A-Za-z0-9_]{5,32}/?)$'
                THEN consultation_details->>'telegram_contact'
        WHEN contact ~ '^(@[A-Za-z0-9_]{5,32}|https://t[.]me/[A-Za-z0-9_]{5,32}/?)$'
                THEN contact
                ELSE NULL
            END,
            consultation_status_new = CASE
                WHEN consultation_status = 'confirmed' THEN 'confirmed'
                ELSE 'pending'
            END
        """
    )
    op.alter_column("applications", "industry", nullable=False)
    op.alter_column("applications", "problem", nullable=False)
    op.alter_column("applications", "consultation_status_new", nullable=False)
    op.alter_column(
        "applications",
        "consultation_status_new",
        server_default="pending",
    )
    op.create_check_constraint(
        "ck_applications_consultation_status",
        "applications",
        "consultation_status_new IN ('pending', 'confirmed')",
    )

    op.drop_index("uq_applications_consultation_slot", table_name="applications")
    indexes = sa.inspect(op.get_bind()).get_indexes("applications")
    if any(index["name"] == "ix_applications_consultation_at" for index in indexes):
        op.drop_index("ix_applications_consultation_at", table_name="applications")
    op.create_index(
        "uq_applications_consultation_slot",
        "applications",
        ["consultation_at"],
        unique=True,
        postgresql_where=sa.text("consultation_at IS NOT NULL"),
    )
    op.drop_column("applications", "company")
    op.drop_column("applications", "contact")
    op.drop_column("applications", "description")
    op.drop_column("applications", "consultation_details")
    op.drop_column("applications", "consultation_status")
    op.alter_column("applications", "consultation_status_new", new_column_name="consultation_status")


def downgrade() -> None:
    op.add_column("applications", sa.Column("consultation_at_old", sa.DateTime(timezone=True), nullable=True))
    op.add_column("applications", sa.Column("company", sa.String(length=160), nullable=True))
    op.add_column("applications", sa.Column("contact", sa.String(length=320), nullable=True))
    op.add_column("applications", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("applications", sa.Column("consultation_details", sa.JSON(), nullable=True))
    op.add_column("applications", sa.Column("consultation_status_old", sa.String(length=20), nullable=True))
    op.execute(
        """
        UPDATE applications
        SET company = industry,
            contact = COALESCE(telegram_contact, 'unknown'),
            description = problem,
            consultation_details = json_build_object('industry', industry, 'problem', problem),
            consultation_status_old = consultation_status,
            consultation_at_old = consultation_at
        """
    )
    op.alter_column("applications", "contact", nullable=False)
    op.drop_index("uq_applications_consultation_slot", table_name="applications")
    op.create_index(
        "uq_applications_consultation_slot",
        "applications",
        ["consultation_at_old"],
        unique=True,
        postgresql_where=sa.text("consultation_at_old IS NOT NULL"),
    )
    op.alter_column("applications", "consultation_at_old", new_column_name="consultation_at")
    op.alter_column("applications", "consultation_status_old", new_column_name="consultation_status")
    op.drop_constraint("ck_applications_consultation_status", "applications", type_="check")
    op.drop_column("applications", "telegram_contact")
    op.drop_column("applications", "problem")
    op.drop_column("applications", "industry")
