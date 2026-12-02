"""Adaptive-care tests use a fresh in-memory database, never mindpath.db."""

from datetime import datetime, timedelta, timezone

import math
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.algorithms.adaptive_care_plan import (
    ADAPTIVE_CARE_PLAN_V1,
    historical_reward,
    normalize_mood_improvement,
    rank_exercises,
)
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app


def _headers(user):
    return {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}


@pytest.fixture
def care_env():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    testing_session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    Base.metadata.create_all(engine)
    db = testing_session()

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    therapist1 = models.Therapist(
        full_name="Dr. One", email="one@care.test", approaches="CBT,DBT",
        specialties="ANXIETY", max_caseload=20,
    )
    therapist2 = models.Therapist(
        full_name="Dr. Two", email="two@care.test", approaches="CBT",
        specialties="ANXIETY", max_caseload=20,
    )
    db.add_all([therapist1, therapist2]); db.flush()
    patient1 = models.Patient(
        full_name="Care Patient One", email="p1@care.test",
        primary_diagnosis=models.DiagnosisCategory.ANXIETY,
        severity=models.Severity.MODERATE,
        preferred_approach=models.TherapyApproach.CBT,
        therapist_id=therapist1.id, is_active=True,
    )
    patient2 = models.Patient(
        full_name="Care Patient Two", email="p2@care.test",
        primary_diagnosis=models.DiagnosisCategory.ANXIETY,
        severity=models.Severity.MODERATE,
        preferred_approach=models.TherapyApproach.CBT,
        therapist_id=therapist2.id, is_active=True,
    )
    db.add_all([patient1, patient2]); db.flush()
    users = {
        "admin": models.User(email="admin@care.test", hashed_password="x", role=models.UserRole.ADMIN, full_name="Admin"),
        "therapist1": models.User(email="t1@care.test", hashed_password="x", role=models.UserRole.THERAPIST, full_name="T1", therapist_id=therapist1.id),
        "therapist2": models.User(email="t2@care.test", hashed_password="x", role=models.UserRole.THERAPIST, full_name="T2", therapist_id=therapist2.id),
        "patient1": models.User(email="u1@care.test", hashed_password="x", role=models.UserRole.PATIENT, full_name="P1", patient_id=patient1.id),
        "patient2": models.User(email="u2@care.test", hashed_password="x", role=models.UserRole.PATIENT, full_name="P2", patient_id=patient2.id),
    }
    db.add_all(list(users.values()))
    db.add_all([
        models.ConsentRecord(patient_id=patient1.id, consent_type="adaptive_care_plan", granted=True),
        models.ConsentRecord(patient_id=patient2.id, consent_type="adaptive_care_plan", granted=True),
    ])
    db.commit()
    headers = {name: _headers(user) for name, user in users.items()}
    with TestClient(app) as client:
        yield {"db": db, "client": client, "headers": headers, "p1": patient1, "p2": patient2}
    app.dependency_overrides.pop(get_db, None)
    db.close(); Base.metadata.drop_all(engine)


def add_exercise(db, title="Candidate", **overrides):
    values = {
        "description": "A therapeutic exercise",
        "approach": models.TherapyApproach.CBT,
        "difficulty": 1,
        "is_active": True,
        "supported_diagnoses": "ANXIETY",
        "is_introductory": True,
    }
    values.update(overrides)
    exercise = models.Exercise(title=title, **values)
    db.add(exercise); db.commit(); db.refresh(exercise)
    return exercise


def add_assignment(db, patient, exercise, *, status=models.ExerciseAssignmentStatus.ASSIGNED,
                   days_ago=30, helpfulness=4, before=4, after=6, perceived=2):
    assigned_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days_ago)
    assignment = models.ExerciseAssignment(
        patient_id=patient.id, exercise_id=exercise.id, status=status,
        assigned_at=assigned_at, selection_reason="test",
    )
    db.add(assignment); db.flush()
    if status == models.ExerciseAssignmentStatus.COMPLETED:
        db.add(models.ExerciseCompletion(
            assignment_id=assignment.id, completed=True,
            helpfulness_rating=helpfulness, mood_before=before, mood_after=after,
            perceived_difficulty=perceived, completed_at=assigned_at + timedelta(days=1),
        ))
    if status == models.ExerciseAssignmentStatus.SKIPPED:
        assignment.skipped_at = assigned_at + timedelta(days=1)
        assignment.skip_reason = "not a fit"
    db.commit(); db.refresh(assignment)
    return assignment


@pytest.mark.parametrize(
    "field,value",
    [("mood_before", 0), ("mood_after", 11), ("helpfulness_rating", 6), ("perceived_difficulty", 0)],
)
def test_feedback_bounds_are_enforced(care_env, field, value):
    db, client = care_env["db"], care_env["client"]
    assignment = add_assignment(db, care_env["p1"], add_exercise(db))
    payload = {"assignment_id": assignment.id, "status": "COMPLETED", "mood_before": 4,
               "mood_after": 6, "helpfulness_rating": 4, "perceived_difficulty": 2}
    payload[field] = value
    assert client.post("/exercises/completions", headers=care_env["headers"]["patient1"], json=payload).status_code == 422


def test_feedback_ownership_persistence_and_duplicate_safety(care_env):
    db, client, headers = care_env["db"], care_env["client"], care_env["headers"]
    exercise = add_exercise(db)
    own = add_assignment(db, care_env["p1"], exercise)
    other = add_assignment(db, care_env["p2"], exercise)
    payload = {"status": "COMPLETED", "mood_before": 4, "mood_after": 7,
               "helpfulness_rating": 5, "perceived_difficulty": 2, "feedback_note": "helped"}
    forbidden = client.post("/exercises/completions", headers=headers["patient1"], json={**payload, "assignment_id": other.id})
    assert forbidden.status_code == 404
    first = client.post("/exercises/completions", headers=headers["patient1"], json={**payload, "assignment_id": own.id})
    assert first.status_code == 201
    duplicate = client.post("/exercises/completions", headers=headers["patient1"], json={**payload, "assignment_id": own.id})
    assert duplicate.status_code == 409
    refreshed = client.get("/exercises/assignments", headers=headers["patient1"]).json()
    saved = next(row for row in refreshed if row["id"] == own.id)
    assert saved["status"] == "COMPLETED" and saved["feedback_note"] == "helped"
    assert db.query(models.ExerciseCompletion).filter_by(assignment_id=own.id).count() == 1


def test_started_and_skipped_lifecycle_persists(care_env):
    db, client, headers = care_env["db"], care_env["client"], care_env["headers"]
    assignment = add_assignment(db, care_env["p1"], add_exercise(db))
    assert client.post(f"/exercises/assignments/{assignment.id}/start", headers=headers["patient1"]).json()["status"] == "STARTED"
    response = client.post("/exercises/completions", headers=headers["patient1"], json={
        "assignment_id": assignment.id, "status": "SKIPPED", "skip_reason": "too much today"
    })
    assert response.status_code == 201
    db.refresh(assignment)
    assert assignment.status == models.ExerciseAssignmentStatus.SKIPPED
    assert assignment.skip_reason == "too much today"


@pytest.mark.parametrize(
    "mutation,expected",
    [
        ("inactive", "inactive"), ("active", "active assignment"),
        ("cooldown", "cooldown"), ("blocked", "blocked"),
        ("diagnosis", "diagnosis"), ("difficulty", "safe progression"),
        ("consent", "consent"),
    ],
)
def test_hard_eligibility_rules(care_env, mutation, expected):
    db, patient = care_env["db"], care_env["p1"]
    kwargs = {}
    if mutation == "inactive": kwargs["is_active"] = False
    if mutation == "diagnosis": kwargs["supported_diagnoses"] = "DEPRESSION"
    if mutation == "difficulty": kwargs["difficulty"] = 5
    exercise = add_exercise(db, **kwargs)
    if mutation == "active": add_assignment(db, patient, exercise)
    if mutation == "cooldown": add_assignment(db, patient, exercise, status=models.ExerciseAssignmentStatus.COMPLETED, days_ago=2)
    if mutation == "blocked": patient.blocked_exercise_ids = f"[{exercise.id}]"; db.commit()
    if mutation == "consent":
        db.query(models.ConsentRecord).filter_by(patient_id=patient.id).update({"granted": False}); db.commit()
    result = rank_exercises(db, patient)
    excluded = next(row for row in result["excluded"] if row["exercise_id"] == exercise.id)
    assert any(expected in reason.lower() for reason in excluded["reasons"])


def test_reward_formula_uses_helpfulness_mood_and_difficulty(care_env):
    db, patient = care_env["db"], care_env["p1"]
    exercise = add_exercise(db, difficulty=2)
    positive = add_assignment(db, patient, exercise, status=models.ExerciseAssignmentStatus.COMPLETED,
                              days_ago=60, helpfulness=5, before=3, after=7, perceived=2)
    negative_exercise = add_exercise(db, "Negative", difficulty=2)
    negative = add_assignment(db, patient, negative_exercise, status=models.ExerciseAssignmentStatus.COMPLETED,
                              days_ago=60, helpfulness=1, before=8, after=4, perceived=5)
    assert historical_reward(positive)["reward"] > historical_reward(negative)["reward"]
    assert normalize_mood_improvement(4) == 1 and normalize_mood_improvement(-4) == 0
    assert historical_reward(positive)["components"]["difficulty_fit"] > historical_reward(negative)["components"]["difficulty_fit"]


def test_approach_completion_and_difficulty_affect_ranking(care_env):
    db, patient = care_env["db"], care_env["p1"]
    patient.target_approaches = "DBT"; db.commit()
    cbt_history = add_exercise(db, "CBT history", difficulty=1)
    dbt_history = add_exercise(db, "DBT history", approach=models.TherapyApproach.DBT, difficulty=1)
    add_assignment(db, patient, cbt_history, status=models.ExerciseAssignmentStatus.COMPLETED, days_ago=60, helpfulness=5)
    add_assignment(db, patient, dbt_history, status=models.ExerciseAssignmentStatus.SKIPPED, days_ago=60)
    exact = add_exercise(db, "Exact candidate", difficulty=2)
    secondary = add_exercise(db, "Secondary candidate", approach=models.TherapyApproach.DBT, difficulty=2)
    ranked = rank_exercises(db, patient)["recommendations"]
    scores = {row["exercise_title"]: row["final_score"] for row in ranked}
    assert scores[exact.title] > scores[secondary.title]


def test_determinism_score_bounds_and_weight_invariants(care_env):
    db, patient = care_env["db"], care_env["p1"]
    add_exercise(db, "One"); add_exercise(db, "Two", difficulty=2)
    now = datetime(2026, 1, 15)
    first = rank_exercises(db, patient, now=now)
    second = rank_exercises(db, patient, now=now)
    assert first == second
    assert all(0 <= row["final_score"] <= 1 and all(0 <= value <= 1 for value in row["components"].values()) for row in first["recommendations"])
    assert math.isclose(sum(ADAPTIVE_CARE_PLAN_V1["weights"].values()), 1.0)
    assert math.isclose(sum(ADAPTIVE_CARE_PLAN_V1["reward_weights"].values()), 1.0)


def test_exploration_decreases_with_trials_and_never_rescues_ineligible(care_env):
    db, patient = care_env["db"], care_env["p1"]
    exercise = add_exercise(db, minimum_days_before_repeat=0)
    untouched = rank_exercises(db, patient)["recommendations"][0]
    assert untouched["components"]["exploration_bonus"] > 0
    add_assignment(db, patient, exercise, status=models.ExerciseAssignmentStatus.COMPLETED, days_ago=60)
    tried = next(row for row in rank_exercises(db, patient)["recommendations"] if row["exercise_id"] == exercise.id)
    assert tried["components"]["exploration_bonus"] < untouched["components"]["exploration_bonus"]
    exercise.is_active = False; db.commit()
    assert exercise.id not in {row["exercise_id"] for row in rank_exercises(db, patient)["recommendations"]}


def test_cold_start_is_useful_truthful_and_low_confidence(care_env):
    db, patient = care_env["db"], care_env["p1"]
    introductory = add_exercise(db, "Intro", difficulty=1, is_introductory=True)
    add_exercise(db, "Too advanced", difficulty=5, is_introductory=False)
    result = rank_exercises(db, patient)
    assert result["recommendations"]
    top = result["recommendations"][0]
    assert top["exercise_id"] == introductory.id
    assert top["confidence"] == "LOW" and top["evidence"]["cold_start"] is True
    assert "initial care profile" in top["reason"].lower()


def test_preview_generate_approval_assignment_and_audit_cycle(care_env):
    db, client, headers, patient = care_env["db"], care_env["client"], care_env["headers"], care_env["p1"]
    add_exercise(db)
    url = f"/care-plan/patients/{patient.id}/recommendations"
    before_assignments = db.query(models.ExerciseAssignment).count()
    preview = client.post(f"{url}/preview", headers=headers["therapist1"], json={"top_n": 3})
    assert preview.status_code == 200 and preview.json()["run_id"] is None
    assert db.query(models.ExerciseAssignment).count() == before_assignments
    assert db.query(models.CarePlanRecommendation).count() == 0
    generated = client.post(f"{url}/generate", headers=headers["therapist1"], json={"top_n": 3})
    assert generated.status_code == 201
    recommendation_id = generated.json()["recommendations"][0]["recommendation_id"]
    assert db.query(models.CarePlanRecommendationRun).count() == 1
    assert db.query(models.CarePlanRecommendationEvidence).count() == 1
    assert client.post(f"/care-plan/recommendations/{recommendation_id}/assign", headers=headers["therapist1"]).status_code == 409
    assert client.post(f"/care-plan/recommendations/{recommendation_id}/approve", headers=headers["therapist1"]).status_code == 200
    assigned = client.post(f"/care-plan/recommendations/{recommendation_id}/assign", headers=headers["therapist1"])
    assert assigned.status_code == 201
    assignment_id = assigned.json()["id"]
    assert assigned.json()["recommendation_id"] == recommendation_id
    repeated = client.post(f"/care-plan/recommendations/{recommendation_id}/assign", headers=headers["therapist1"])
    assert repeated.status_code == 201 and repeated.json()["id"] == assignment_id
    assert db.query(models.ExerciseAssignment).count() == before_assignments + 1
    history = client.get(url, headers=headers["admin"])
    assert history.status_code == 200 and history.json()[0]["linked_assignment_id"] == assignment_id


def test_rejection_is_audited_and_cannot_be_assigned(care_env):
    db, client, headers, patient = care_env["db"], care_env["client"], care_env["headers"], care_env["p1"]
    add_exercise(db)
    generated = client.post(f"/care-plan/patients/{patient.id}/recommendations/generate", headers=headers["admin"], json={"top_n": 1}).json()
    recommendation_id = generated["recommendations"][0]["recommendation_id"]
    rejected = client.post(f"/care-plan/recommendations/{recommendation_id}/reject", headers=headers["therapist1"], json={"reason": "Not appropriate this week"})
    assert rejected.status_code == 200 and rejected.json()["status"] == "REJECTED"
    assert client.post(f"/care-plan/recommendations/{recommendation_id}/assign", headers=headers["admin"]).status_code == 409
    rerun = client.post(f"/care-plan/patients/{patient.id}/recommendations/preview", headers=headers["admin"], json={"top_n": 5}).json()
    assert rerun["recommendations"] == []
    assert "recently rejected" in rerun["excluded"][0]["reasons"][0].lower()


def test_care_plan_rbac_and_safe_ownership(care_env):
    db, client, headers, patient = care_env["db"], care_env["client"], care_env["headers"], care_env["p1"]
    add_exercise(db)
    path = f"/care-plan/patients/{patient.id}/recommendations/preview"
    assert client.post(path, json={"top_n": 1}).status_code == 401
    assert client.post(path, headers=headers["therapist2"], json={"top_n": 1}).status_code == 404
    assert client.post(path, headers=headers["patient1"], json={"top_n": 1}).status_code == 403
    assert client.post(path, headers=headers["admin"], json={"top_n": 1}).status_code == 200
    generated = client.post(path.replace("preview", "generate"), headers=headers["admin"], json={"top_n": 1}).json()
    rec_id = generated["recommendations"][0]["recommendation_id"]
    assert client.get(f"/care-plan/recommendations/{rec_id}", headers=headers["patient1"]).status_code == 403
    assert client.post(f"/care-plan/recommendations/{rec_id}/approve", headers=headers["therapist2"]).status_code == 404


def test_manual_assignment_remains_available(care_env):
    db, client, headers, patient = care_env["db"], care_env["client"], care_env["headers"], care_env["p1"]
    exercise = add_exercise(db)
    response = client.post("/exercises/assignments", headers=headers["therapist1"], json={
        "patient_id": patient.id, "exercise_id": exercise.id, "selection_reason": "Manual clinical choice"
    })
    assert response.status_code == 201
    assert response.json()["recommendation_id"] is None


def test_adaptive_consent_latest_state_and_patient_only_mutation(care_env):
    db, client, headers, patient = (
        care_env["db"], care_env["client"], care_env["headers"], care_env["p1"]
    )
    exercise = add_exercise(db, "Consent candidate")
    current = (
        db.query(models.ConsentRecord)
        .filter_by(patient_id=patient.id, consent_type="adaptive_care_plan")
        .first()
    )
    current.granted = False
    db.commit()
    excluded = rank_exercises(db, patient)["excluded"]
    candidate = next(row for row in excluded if row["exercise_id"] == exercise.id)
    assert any("consent" in reason.lower() for reason in candidate["reasons"])

    forbidden = client.post(
        "/consent/",
        headers=headers["therapist1"],
        json={"patient_id": patient.id, "consent_type": "adaptive_care_plan", "granted": True},
    )
    assert forbidden.status_code == 403
    other_patient = client.post(
        "/consent/",
        headers=headers["patient2"],
        json={"patient_id": patient.id, "consent_type": "adaptive_care_plan", "granted": True},
    )
    assert other_patient.status_code == 403

    granted = client.post(
        "/consent/",
        headers=headers["patient1"],
        json={"patient_id": patient.id, "consent_type": "adaptive_care_plan", "granted": True},
    )
    assert granted.status_code == 201
    assert exercise.id in {
        row["exercise_id"] for row in rank_exercises(db, patient)["recommendations"]
    }
    withdrawn = client.post(
        "/consent/",
        headers=headers["patient1"],
        json={"patient_id": patient.id, "consent_type": "adaptive_care_plan", "granted": False},
    )
    assert withdrawn.status_code == 201
    latest = client.get("/consent/", headers=headers["patient1"]).json()[0]
    assert latest["id"] == withdrawn.json()["id"] and latest["granted"] is False
    assert exercise.id in {
        row["exercise_id"] for row in rank_exercises(db, patient)["excluded"]
    }


def test_target_approaches_use_assigned_therapist_context(care_env):
    client, headers, patient = care_env["client"], care_env["headers"], care_env["p1"]
    path = f"/patients/{patient.id}"
    options = client.get(
        f"/care-plan/patients/{patient.id}/approach-options",
        headers=headers["therapist1"],
    )
    assert options.status_code == 200
    assert options.json()["available_approaches"] == ["CBT", "DBT"]
    assert options.json()["preferred_approach"] == "CBT"

    saved = client.patch(
        path, headers=headers["therapist1"], json={"target_approaches": "DBT"}
    )
    assert saved.status_code == 200 and saved.json()["target_approaches"] == "DBT"
    unsupported = client.patch(
        path, headers=headers["therapist1"], json={"target_approaches": "ACT"}
    )
    assert unsupported.status_code == 422
    assert "does not provide" in unsupported.json()["detail"]
    assert client.patch(
        path, headers=headers["therapist1"], json={"severity": "SEVERE"}
    ).status_code == 403
    assert client.patch(
        f"/patients/{care_env['p2'].id}",
        headers=headers["therapist1"],
        json={"target_approaches": "CBT"},
    ).status_code == 404


def test_secondary_target_can_make_valid_approach_eligible(care_env):
    db, patient = care_env["db"], care_env["p1"]
    dbt = add_exercise(
        db, "DBT secondary candidate", approach=models.TherapyApproach.DBT
    )
    before = rank_exercises(db, patient)
    excluded = next(row for row in before["excluded"] if row["exercise_id"] == dbt.id)
    assert any("care-plan approaches" in reason.lower() for reason in excluded["reasons"])
    patient.target_approaches = "DBT"
    db.commit()
    assert dbt.id in {
        row["exercise_id"] for row in rank_exercises(db, patient)["recommendations"]
    }
