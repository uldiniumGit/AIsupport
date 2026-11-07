from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql

from app.models import Application, Base


def test_application_model_declares_expected_columns() -> None:
    table = Base.metadata.tables["applications"]

    assert set(table.columns.keys()) == {
        "id",
        "name",
        "industry",
        "problem",
        "consultation_at",
        "telegram_contact",
        "consultation_status",
        "created_at",
    }
    assert isinstance(table.c.id.type, Integer)
    assert isinstance(table.c.name.type, String)
    assert table.c.name.type.length == 120
    assert table.c.name.nullable is False
    assert table.c.industry.nullable is False
    assert table.c.industry.type.length == 500
    assert table.c.problem.nullable is False
    assert isinstance(table.c.problem.type, Text)
    assert isinstance(table.c.created_at.type, DateTime)
    assert table.c.created_at.server_default is not None
    assert table.c.consultation_at.nullable is True
    assert table.c.telegram_contact.nullable is True
    assert table.c.consultation_status.nullable is False
    slot_index = next(index for index in table.indexes if index.name == "uq_applications_consultation_slot")
    assert slot_index.unique is True

    create_sql = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert "CREATE TABLE applications" in create_sql


def test_application_model_can_be_constructed_without_persistence() -> None:
    application = Application(
        name="Alex",
        industry="Retail",
        problem="Support automation",
        consultation_at=None,
        consultation_status="pending",
    )

    assert application.name == "Alex"
    assert application.industry == "Retail"
    assert application.problem == "Support automation"
    assert application.consultation_status == "pending"
