from sqlalchemy import create_engine, inspect

import pytest

from app.migrations import run_safe_migrations
from app.utils.availability import parse_availability, serialize_availability


def test_availability_normalizes_deduplicates_and_sorts():
    stored = serialize_availability([" wed_18:00 ", "MON_09:00", "mon_09:00"])
    assert stored == '["MON_09:00","WED_18:00"]'
    assert parse_availability(stored) == {"MON_09:00", "WED_18:00"}


@pytest.mark.parametrize("value", ['["FUNDAY_10:00"]', '["MON_25:00"]', "MON_10:00"])
def test_availability_rejects_malformed_values(value):
    with pytest.raises(ValueError):
        parse_availability(value)


def test_sqlite_migration_adds_safe_patient_defaults_without_recreating_table(tmp_path):
    database_path = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{database_path}")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE patients (id INTEGER PRIMARY KEY, full_name VARCHAR)")
        connection.exec_driver_sql("INSERT INTO patients (id, full_name) VALUES (1, 'Legacy Patient')")
    run_safe_migrations(engine)
    columns = {column["name"] for column in inspect(engine).get_columns("patients")}
    assert {"group_therapy_opt_in", "group_therapy_suitable", "is_active"} <= columns
    with engine.connect() as connection:
        row = connection.exec_driver_sql(
            "SELECT full_name, group_therapy_opt_in, group_therapy_suitable, is_active FROM patients WHERE id = 1"
        ).one()
    assert tuple(row) == ("Legacy Patient", 0, 0, 1)
