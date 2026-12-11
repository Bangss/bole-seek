"""Initialize an empty database. Author: Shanzp."""

from pathlib import Path

from sqlalchemy import inspect

from .db import engine
from .models import Base


def main() -> None:
    expected = set(Base.metadata.tables)
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(724063492)")
        existing = set(inspect(connection).get_table_names()) & expected
        if existing == expected:
            print("Database tables already exist. Review and apply table updates separately.")
            return
        if existing:
            raise RuntimeError("Some project tables already exist. Review the database before initialization.")
        if connection.dialect.name == "postgresql":
            ddl = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
            connection.exec_driver_sql(ddl)
        elif connection.dialect.name == "sqlite":
            Base.metadata.create_all(connection)
        else:
            raise RuntimeError("Database initialization supports PostgreSQL and SQLite.")
    print("Database initialized.")


if __name__ == "__main__":
    main()
