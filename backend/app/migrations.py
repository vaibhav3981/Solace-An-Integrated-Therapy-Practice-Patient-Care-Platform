"""Small additive migrations for the project's local SQLite database."""

from sqlalchemy import inspect
from sqlalchemy.engine import Engine


PATIENT_COLUMNS = {
    "group_therapy_opt_in": "BOOLEAN NOT NULL DEFAULT 0",
    "group_therapy_suitable": "BOOLEAN NOT NULL DEFAULT 0",
    "is_active": "BOOLEAN NOT NULL DEFAULT 1",
    "blocked_exercise_ids": "TEXT",
    "care_plan_notes": "TEXT",
    "target_approaches": "VARCHAR",
}

EXERCISE_COLUMNS = {
    "is_active": "BOOLEAN NOT NULL DEFAULT 1",
    "supported_diagnoses": "VARCHAR",
    "minimum_severity": "VARCHAR",
    "maximum_severity": "VARCHAR",
    "contraindication_tags": "VARCHAR",
    "minimum_days_before_repeat": "INTEGER",
    "is_introductory": "BOOLEAN NOT NULL DEFAULT 0",
}

ASSIGNMENT_COLUMNS = {
    "status": "VARCHAR NOT NULL DEFAULT 'ASSIGNED'",
    "started_at": "DATETIME",
    "skipped_at": "DATETIME",
    "skip_reason": "TEXT",
    "recommendation_id": "INTEGER REFERENCES care_plan_recommendations(id)",
}

COMPLETION_COLUMNS = {
    "perceived_difficulty": "INTEGER",
    "feedback_note": "TEXT",
}

RISK_SCORE_COLUMNS = {
    "risk_level": "VARCHAR",
    "confidence": "VARCHAR",
    "algorithm_version": "VARCHAR",
    "baseline_start": "DATETIME",
    "baseline_end": "DATETIME",
    "recent_start": "DATETIME",
    "recent_end": "DATETIME",
    "summary": "TEXT",
    "generated_by_user_id": "INTEGER REFERENCES users(id)",
    "generation_source": "VARCHAR",
}

COHORT_PROPOSAL_COLUMNS = {
    "target_group_id": "INTEGER REFERENCES therapy_groups(id)",
}


def run_safe_migrations(engine: Engine) -> None:
    """Add new nullable/defaulted columns without deleting existing data."""
    if engine.dialect.name != "sqlite":
        return
    inspector = inspect(engine)
    if "patients" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("patients")}
    with engine.begin() as connection:
        for name, definition in PATIENT_COLUMNS.items():
            if name not in existing:
                connection.exec_driver_sql(
                    f"ALTER TABLE patients ADD COLUMN {name} {definition}"
                )
        if "cohort_proposals" in inspector.get_table_names():
            proposal_columns = {
                column["name"] for column in inspector.get_columns("cohort_proposals")
            }
            for name, definition in COHORT_PROPOSAL_COLUMNS.items():
                if name not in proposal_columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE cohort_proposals ADD COLUMN {name} {definition}"
                    )
        for table_name, definitions in (
            ("exercises", EXERCISE_COLUMNS),
            ("exercise_assignments", ASSIGNMENT_COLUMNS),
            ("exercise_completions", COMPLETION_COLUMNS),
            ("risk_scores", RISK_SCORE_COLUMNS),
        ):
            if table_name not in inspector.get_table_names():
                continue
            columns = {column["name"] for column in inspector.get_columns(table_name)}
            for name, definition in definitions.items():
                if name not in columns:
                    connection.exec_driver_sql(
                        f"ALTER TABLE {table_name} ADD COLUMN {name} {definition}"
                    )
        if "exercise_assignments" in inspector.get_table_names():
            connection.exec_driver_sql(
                "UPDATE exercise_assignments SET status = 'COMPLETED' "
                "WHERE status = 'ASSIGNED' AND EXISTS ("
                "SELECT 1 FROM exercise_completions c "
                "WHERE c.assignment_id = exercise_assignments.id AND c.completed = 1)"
            )
            connection.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "ux_exercise_assignments_recommendation_id "
                "ON exercise_assignments (recommendation_id) "
                "WHERE recommendation_id IS NOT NULL"
            )
            connection.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "ux_exercise_assignments_active_patient_exercise "
                "ON exercise_assignments (patient_id, exercise_id) "
                "WHERE status IN ('ASSIGNED', 'STARTED')"
            )
