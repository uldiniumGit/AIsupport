from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql

from app.models import Application, Base


def test_application_model_declares_expected_columns() -> None:
    table = Base.metadata.tables["applications"]

    assert set(table.columns.keys()) == {
        "id",
        "name",
        "company",
        "contact",
        "description",
        "created_at",
    }
    assert isinstance(table.c.id.type, Integer)
    assert isinstance(table.c.name.type, String)
    assert table.c.name.type.length == 120
    assert table.c.name.nullable is False
    assert table.c.company.nullable is True
    assert table.c.contact.nullable is False
    assert isinstance(table.c.contact.type, String)
    assert table.c.contact.type.length == 320
    assert table.c.description.nullable is True
    assert isinstance(table.c.description.type, Text)
    assert isinstance(table.c.created_at.type, DateTime)
    assert table.c.created_at.server_default is not None

    create_sql = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert "CREATE TABLE applications" in create_sql


def test_application_model_can_be_constructed_without_persistence() -> None:
    application = Application(name="Alex", contact="alex@example.test")

    assert application.name == "Alex"
    assert application.company is None
    assert application.description is None
