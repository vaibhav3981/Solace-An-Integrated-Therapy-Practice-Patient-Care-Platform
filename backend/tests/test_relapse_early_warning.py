"""Personalized risk tests use isolated data and never touch mindpath.db."""

from datetime import datetime, timedelta, timezone

import json
import math
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.algorithms.relapse_early_warning import RELAPSE_WARNING_V1, calculate_risk
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app
from app.services import risk_monitoring_service as service


NOW = datetime(2026, 7, 15, 12, tzinfo=timezone.utc)


def mood_rows(baseline=(7, 7, 8, 7), recent=(7, 7), now=NOW):
    rows = [SimpleNamespace(mood_score=value, logged_at=now - timedelta(days=20 + index * 8)) for index, value in enumerate(baseline)]
    rows += [SimpleNamespace(mood_score=value, logged_at=now - timedelta(days=2 + index * 5)) for index, value in enumerate(recent)]
    return rows


def note_rows(baseline=(0.3, 0.3, 0.4), recent=(0.3,), now=NOW):
    rows = [SimpleNamespace(sentiment_score=value, created_at=now - timedelta(days=20 + index * 10), raw_text="PRIVATE") for index, value in enumerate(baseline)]
    rows += [SimpleNamespace(sentiment_score=value, created_at=now - timedelta(days=3 + index * 5), raw_text="PRIVATE") for index, value in enumerate(recent)]
    return rows


def appointment_rows(baseline=("COMPLETED", "COMPLETED", "COMPLETED"), recent=("COMPLETED",), now=NOW):
    rows = [SimpleNamespace(status=value, scheduled_at=now - timedelta(days=20 + index * 10)) for index, value in enumerate(baseline)]
    rows += [SimpleNamespace(status=value, scheduled_at=now - timedelta(days=3 + index * 5)) for index, value in enumerate(recent)]
    return rows


def calculate(moods=None, notes=None, appointments=None, now=NOW):
    return calculate_risk(1, moods if moods is not None else mood_rows(), notes if notes is not None else note_rows(), appointments if appointments is not None else appointment_rows(), now=now)


def test_stable_and_improving_mood_are_low_or_zero():
    stable = calculate()["signals"]["mood"]
    improved = calculate(moods=mood_rows(recent=(9, 9)))["signals"]["mood"]
    assert stable["normalized_signal"] < 0.1
    assert improved["normalized_signal"] == 0


def test_evidence_requirements_are_derived_from_algorithm_configuration():
    result = calculate()
    assert result["requirements"] == {
        "windows": {"baseline_days": 60, "recent_days": 14},
        "signals": {
            "mood": {"baseline_minimum": 4, "recent_minimum": 2},
            "sentiment": {"baseline_minimum": 3, "recent_minimum": 1},
            "attendance": {"baseline_minimum": 3, "recent_minimum": 1},
        },
    }


def test_personalized_decline_is_stronger_and_zero_deviation_is_safe():
    declined = calculate(moods=mood_rows(baseline=(8, 8, 8, 8), recent=(5, 5)))["signals"]["mood"]
    stable = calculate(moods=mood_rows(baseline=(5, 5, 5, 5), recent=(5, 5)))["signals"]["mood"]
    assert declined["normalized_signal"] == 1
    assert stable["normalized_signal"] == 0
    assert declined["baseline_deviation"] == 0


def test_invalid_duplicate_and_future_mood_records_are_ignored():
    rows = mood_rows()
    rows += [SimpleNamespace(mood_score=99, logged_at=NOW - timedelta(days=3)),
             SimpleNamespace(mood_score=1, logged_at=NOW + timedelta(days=1)),
             SimpleNamespace(mood_score=rows[0].mood_score, logged_at=rows[0].logged_at)]
    signal = calculate(moods=rows)["signals"]["mood"]
    assert signal["invalid_value_count"] == 1
    assert signal["record_count_baseline"] == 4
    assert 0 <= signal["normalized_signal"] <= 1


def test_sentiment_decline_missing_values_and_privacy():
    declining = calculate(notes=note_rows(recent=(-0.5,)))["signals"]["sentiment"]
    stable = calculate()["signals"]["sentiment"]
    missing = note_rows() + [SimpleNamespace(sentiment_score=None, created_at=NOW - timedelta(days=4), raw_text="VERY PRIVATE NOTE")]
    output = calculate(notes=missing)
    assert declining["normalized_signal"] > stable["normalized_signal"]
    assert output["signals"]["sentiment"]["missing_value_count"] == 1
    assert "PRIVATE" not in json.dumps(output, default=str)


def test_insufficient_sentiment_is_unavailable_not_neutral():
    result = calculate(notes=note_rows(baseline=(0.2,), recent=(0.1,)))
    signal = result["signals"]["sentiment"]
    assert signal["available"] is False and signal["normalized_signal"] is None
    assert "Insufficient" in signal["reason"]


def test_attendance_events_future_and_data_quality():
    completed = calculate()["signals"]["attendance"]
    cancelled = calculate(appointments=appointment_rows(recent=("CANCELLED",)))["signals"]["attendance"]
    no_show = calculate(appointments=appointment_rows(recent=("NO_SHOW",)))["signals"]["attendance"]
    extras = appointment_rows() + [
        SimpleNamespace(status="SCHEDULED", scheduled_at=NOW + timedelta(days=2)),
        SimpleNamespace(status="NO_SHOW", scheduled_at=NOW + timedelta(days=2)),
        SimpleNamespace(status="SCHEDULED", scheduled_at=NOW - timedelta(days=2)),
    ]
    quality = calculate(appointments=extras)["signals"]["attendance"]
    assert completed["normalized_signal"] == 0
    assert 0 < cancelled["normalized_signal"] < no_show["normalized_signal"] == 1
    assert quality["past_scheduled_count"] == 1
    assert 0 <= quality["normalized_signal"] <= 1


def test_missing_signal_weights_are_renormalized_not_zeroed():
    declined_mood = mood_rows(baseline=(8, 8, 8, 8), recent=(5, 5))
    only_mood = calculate(moods=declined_mood, notes=[], appointments=[])
    all_signals = calculate(moods=declined_mood)
    assert only_mood["effective_weights"] == {"mood": 1.0}
    assert only_mood["risk_score"] == only_mood["signals"]["mood"]["normalized_signal"]
    assert only_mood["risk_score"] > all_signals["risk_score"]


def test_all_missing_is_explicit_and_deterministic():
    first = calculate(moods=[], notes=[], appointments=[])
    second = calculate(moods=[], notes=[], appointments=[])
    assert first == second
    assert first["risk_score"] is None
    assert first["risk_level"] == "INSUFFICIENT_DATA"
    assert first["confidence"] == "LOW"


def test_combined_score_weights_bounds_levels_and_confidence():
    strong = calculate(
        moods=mood_rows(baseline=(8,) * 8, recent=(3, 3, 3)),
        notes=note_rows(baseline=(0.5,) * 5, recent=(-0.5, -0.5)),
        appointments=appointment_rows(baseline=("COMPLETED",) * 5, recent=("NO_SHOW", "NO_SHOW")),
    )
    assert math.isclose(sum(RELAPSE_WARNING_V1["weights"].values()), 1.0)
    assert 0 <= strong["risk_score"] <= 1
    assert strong["risk_level"] == "HIGH" and strong["confidence"] == "HIGH"
    minimal_high = calculate(moods=mood_rows(baseline=(8,) * 4, recent=(3, 3)), notes=[], appointments=[])
    assert minimal_high["risk_level"] == "HIGH" and minimal_high["confidence"] == "LOW"


@pytest.fixture
def risk_env():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    testing_session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    Base.metadata.create_all(engine)
    db = testing_session()
    def override_db(): yield db
    app.dependency_overrides[get_db] = override_db
    t1 = models.Therapist(full_name="Risk T1", email="rt1@test", approaches="CBT", specialties="ANXIETY", max_caseload=20)
    t2 = models.Therapist(full_name="Risk T2", email="rt2@test", approaches="CBT", specialties="ANXIETY", max_caseload=20)
    db.add_all([t1, t2]); db.flush()
    p1 = models.Patient(full_name="Risk P1", email="rp1@test", primary_diagnosis=models.DiagnosisCategory.ANXIETY, severity=models.Severity.MODERATE, preferred_approach=models.TherapyApproach.CBT, therapist_id=t1.id, is_active=True)
    p2 = models.Patient(full_name="Risk P2", email="rp2@test", primary_diagnosis=models.DiagnosisCategory.ANXIETY, severity=models.Severity.MODERATE, preferred_approach=models.TherapyApproach.CBT, therapist_id=t2.id, is_active=True)
    db.add_all([p1, p2]); db.flush()
    users = {
        "admin": models.User(email="ra@test", hashed_password="x", role=models.UserRole.ADMIN, full_name="Admin"),
        "t1": models.User(email="ru1@test", hashed_password="x", role=models.UserRole.THERAPIST, full_name="T1", therapist_id=t1.id),
        "t2": models.User(email="ru2@test", hashed_password="x", role=models.UserRole.THERAPIST, full_name="T2", therapist_id=t2.id),
        "patient": models.User(email="rpu@test", hashed_password="x", role=models.UserRole.PATIENT, full_name="P1", patient_id=p1.id),
    }
    db.add_all(list(users.values())); db.commit()
    headers = {key: {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"} for key, user in users.items()}
    with TestClient(app) as client: yield {"db": db, "client": client, "headers": headers, "p1": p1, "p2": p2, "t1": t1}
    app.dependency_overrides.pop(get_db, None); db.close(); Base.metadata.drop_all(engine)


def add_orm_history(db, patient, *, mood_recent=(7, 7), sentiment_recent=(0.3, 0.3), attendance_recent=(models.AppointmentStatus.COMPLETED, models.AppointmentStatus.COMPLETED), baseline_mood=7):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for index, days in enumerate((20, 28, 36, 44, 52, 60)):
        db.add(models.MoodLog(patient_id=patient.id, mood_score=baseline_mood, logged_at=now-timedelta(days=days)))
    for index, value in enumerate(mood_recent): db.add(models.MoodLog(patient_id=patient.id, mood_score=value, logged_at=now-timedelta(days=3+index*5)))
    for days in (20, 30, 40, 50, 60): db.add(models.SessionNote(patient_id=patient.id, raw_text="private fixture", sentiment_score=0.3, created_at=now-timedelta(days=days)))
    for index, value in enumerate(sentiment_recent): db.add(models.SessionNote(patient_id=patient.id, raw_text="private recent fixture", sentiment_score=value, created_at=now-timedelta(days=3+index*5)))
    therapist_id = patient.therapist_id
    for days in (20, 30, 40, 50, 60): db.add(models.Appointment(patient_id=patient.id, therapist_id=therapist_id, scheduled_at=now-timedelta(days=days), status=models.AppointmentStatus.COMPLETED))
    for index, status in enumerate(attendance_recent): db.add(models.Appointment(patient_id=patient.id, therapist_id=therapist_id, scheduled_at=now-timedelta(days=3+index*5), status=status))
    db.commit()


def test_preview_persistence_history_version_and_explanation(risk_env):
    db, client, headers, patient = risk_env["db"], risk_env["client"], risk_env["headers"], risk_env["p1"]
    add_orm_history(db, patient, mood_recent=(4, 4), baseline_mood=8)
    path = f"/risk-monitoring/patients/{patient.id}"
    preview = client.post(f"{path}/preview", headers=headers["t1"])
    assert preview.status_code == 200 and db.query(models.RiskScore).count() == 0 and db.query(models.RiskAlert).count() == 0
    computed = client.post(f"{path}/compute", headers=headers["t1"])
    assert computed.status_code == 201, computed.text
    body = computed.json()["risk"]
    assert body["algorithm_version"] == "relapse-early-warning-v1"
    row = db.get(models.RiskScore, body["risk_score_id"])
    assert json.loads(row.contributing_factors)["signals"] == preview.json()["signals"]
    history = client.get(f"{path}/history", headers=headers["t1"]).json()
    assert [item["computed_at"] for item in history] == sorted(item["computed_at"] for item in history)


def test_rbac_and_scoped_alert_list(risk_env):
    db, client, headers = risk_env["db"], risk_env["client"], risk_env["headers"]
    add_orm_history(db, risk_env["p1"]); add_orm_history(db, risk_env["p2"])
    p1_path = f"/risk-monitoring/patients/{risk_env['p1'].id}/preview"
    p2_path = f"/risk-monitoring/patients/{risk_env['p2'].id}/preview"
    assert client.post(p1_path).status_code == 401
    assert client.post(p1_path, headers=headers["patient"]).status_code == 403
    assert client.post(p1_path, headers=headers["t1"]).status_code == 200
    assert client.post(p2_path, headers=headers["t1"]).status_code == 404
    assert client.post(p2_path, headers=headers["admin"]).status_code == 200
    score = models.RiskScore(patient_id=risk_env["p2"].id, score=.7, risk_level=models.RiskLevel.HIGH, confidence=models.RiskConfidence.LOW, algorithm_version="test", contributing_factors="{}")
    db.add(score); db.flush(); db.add(models.RiskAlert(patient_id=risk_env["p2"].id, risk_score_id=score.id, alert_level=models.RiskLevel.HIGH, trigger_reason="test")); db.commit()
    assert client.get("/risk-monitoring/alerts", headers=headers["t1"]).json() == []
    assert len(client.get("/risk-monitoring/alerts", headers=headers["admin"]).json()) == 1


def test_alert_transition_dedup_acknowledge_resolve_and_history(risk_env):
    db, client, headers, patient = risk_env["db"], risk_env["client"], risk_env["headers"], risk_env["p1"]
    add_orm_history(db, patient, mood_recent=(7, 7), baseline_mood=8)
    first = service.compute_and_persist(db, patient, source=models.RiskGenerationSource.MANUAL)
    assert first["risk"]["risk_level"] == "LOW" and first["alert"] is None
    for row in db.query(models.MoodLog).filter(models.MoodLog.patient_id == patient.id).order_by(models.MoodLog.logged_at.desc()).limit(2): row.mood_score = 3
    db.commit()
    elevated = service.compute_and_persist(db, patient, source=models.RiskGenerationSource.MANUAL)
    assert elevated["risk"]["risk_level"] == "ELEVATED" and elevated["alert_created"]
    repeated = service.compute_and_persist(db, patient, source=models.RiskGenerationSource.MANUAL)
    assert repeated["alert_created"] is False and db.query(models.RiskAlert).count() == 1
    alert_id = elevated["alert"].id
    acknowledged = client.post(f"/risk-monitoring/alerts/{alert_id}/acknowledge", headers=headers["t1"], json={"note": "Reviewing"})
    assert acknowledged.json()["status"] == "ACKNOWLEDGED" and acknowledged.json()["acknowledged_by_user_id"]
    assert client.post(f"/risk-monitoring/alerts/{alert_id}/resolve", headers=headers["t1"], json={"note": ""}).status_code == 422
    resolved = client.post(f"/risk-monitoring/alerts/{alert_id}/resolve", headers=headers["t1"], json={"note": "Follow-up completed"})
    assert resolved.json()["status"] == "RESOLVED"
    assert db.query(models.RiskAlert).count() == 1

    dismiss_score = models.RiskScore(
        patient_id=patient.id, score=.7, risk_level=models.RiskLevel.HIGH,
        confidence=models.RiskConfidence.MODERATE, algorithm_version="test",
        contributing_factors="{}",
    )
    db.add(dismiss_score); db.flush()
    dismiss_alert = models.RiskAlert(
        patient_id=patient.id, risk_score_id=dismiss_score.id,
        alert_level=models.RiskLevel.HIGH, trigger_reason="Data-quality review",
    )
    db.add(dismiss_alert); db.commit()
    assert client.post(
        f"/risk-monitoring/alerts/{dismiss_alert.id}/dismiss",
        headers=headers["t1"], json={"note": "Data issue"},
    ).status_code == 403
    dismissed = client.post(
        f"/risk-monitoring/alerts/{dismiss_alert.id}/dismiss",
        headers=headers["admin"], json={"note": "Duplicate source data"},
    )
    assert dismissed.status_code == 200
    assert dismissed.json()["status"] == "DISMISSED"
    assert dismissed.json()["resolution_note"] == "Duplicate source data"


def test_crossing_high_creates_stronger_alert_and_cooldown_blocks_same_condition(risk_env):
    db, patient = risk_env["db"], risk_env["p1"]
    add_orm_history(db, patient, mood_recent=(3, 3), sentiment_recent=(0.3, 0.3))
    elevated = service.compute_and_persist(db, patient)
    assert elevated["risk"]["risk_level"] == "ELEVATED"
    for row in db.query(models.SessionNote).filter(models.SessionNote.patient_id == patient.id).order_by(models.SessionNote.created_at.desc()).limit(2): row.sentiment_score = -.8
    for row in db.query(models.Appointment).filter(models.Appointment.patient_id == patient.id).order_by(models.Appointment.scheduled_at.desc()).limit(2): row.status = models.AppointmentStatus.NO_SHOW
    db.commit()
    high = service.compute_and_persist(db, patient)
    assert high["risk"]["risk_level"] == "HIGH" and high["alert_created"]
    assert service.compute_and_persist(db, patient)["alert_created"] is False


def test_high_increase_alert_respects_closed_alert_cooldown(risk_env):
    db, patient = risk_env["db"], risk_env["p1"]
    add_orm_history(
        db,
        patient,
        mood_recent=(3, 3),
        sentiment_recent=(-.8, -.8),
        attendance_recent=(models.AppointmentStatus.NO_SHOW, models.AppointmentStatus.NO_SHOW),
        baseline_mood=8,
    )
    prior = models.RiskScore(
        patient_id=patient.id,
        score=.65,
        risk_level=models.RiskLevel.HIGH,
        confidence=models.RiskConfidence.HIGH,
        algorithm_version="relapse-early-warning-v1",
        contributing_factors="{}",
        computed_at=service.utc_now() - timedelta(minutes=2),
    )
    db.add(prior); db.flush()
    recent_closed = models.RiskAlert(
        patient_id=patient.id,
        risk_score_id=prior.id,
        alert_level=models.RiskLevel.HIGH,
        status=models.RiskAlertStatus.RESOLVED,
        trigger_reason="Earlier high condition",
        created_at=service.utc_now(),
    )
    db.add(recent_closed); db.commit()

    blocked = service.compute_and_persist(db, patient)
    assert blocked["risk"]["risk_score"] >= .80
    assert blocked["alert_created"] is False

    newest = db.get(models.RiskScore, blocked["risk"]["risk_score_id"])
    newest.score = .65
    recent_closed.created_at = service.utc_now() - timedelta(hours=25)
    db.commit()
    created = service.compute_and_persist(db, patient)
    assert created["alert_created"] is True
    assert "increased meaningfully" in created["alert"].trigger_reason


def test_event_trigger_failure_is_sanitized_and_does_not_raise(risk_env, monkeypatch):
    def fail(*_args, **_kwargs): raise RuntimeError("private clinical detail")
    monkeypatch.setattr(service, "compute_and_persist", fail)
    service.trigger_event_recomputation(risk_env["p1"].id)


def test_scheduler_disable_batch_continuation_and_no_duplicate_alerts(risk_env, monkeypatch):
    monkeypatch.setenv("MINDPATH_RISK_SCHEDULER_ENABLED", "false")
    assert service.scheduler_enabled() is False
    add_orm_history(risk_env["db"], risk_env["p1"]); add_orm_history(risk_env["db"], risk_env["p2"])
    original = service.compute_and_persist
    calls = []
    def selective(db, patient, **kwargs):
        calls.append(patient.id)
        if patient.id == risk_env["p1"].id: raise RuntimeError("one failure")
        return original(db, patient, **kwargs)
    monkeypatch.setattr(service, "compute_and_persist", selective)
    result = service.recompute_active_patients(risk_env["db"], batch_size=1)
    assert result["processed"] == 2 and result["succeeded"] == 1 and result["failed"] == 1
    assert calls == sorted(calls)


def test_source_routes_schedule_post_commit_recomputation(risk_env, monkeypatch):
    calls = []
    monkeypatch.setattr("app.routers.mood.trigger_event_recomputation", lambda patient_id: calls.append(("mood", patient_id)))
    monkeypatch.setattr("app.routers.sessions.trigger_event_recomputation", lambda patient_id: calls.append(("note", patient_id)))
    monkeypatch.setattr("app.routers.appointments.trigger_event_recomputation", lambda patient_id: calls.append(("appointment", patient_id)))
    client, headers, patient = risk_env["client"], risk_env["headers"], risk_env["p1"]
    assert client.post("/mood-logs/", headers=headers["patient"], json={"mood_score": 5}).status_code == 201
    assert client.post("/session-notes/", headers=headers["t1"], json={"patient_id": patient.id, "raw_text": "Clinical fixture"}).status_code == 201
    appointment = models.Appointment(patient_id=patient.id, therapist_id=risk_env["t1"].id, scheduled_at=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(days=1), status=models.AppointmentStatus.SCHEDULED)
    risk_env["db"].add(appointment); risk_env["db"].commit()
    assert client.patch(f"/appointments/{appointment.id}", headers=headers["t1"], json={"status": "NO_SHOW"}).status_code == 200
    assert {kind for kind, _ in calls} == {"mood", "note", "appointment"}


def test_mood_daily_limit_is_per_patient_and_resets_at_utc_midnight(risk_env, monkeypatch):
    db, client, headers = risk_env["db"], risk_env["client"], risk_env["headers"]
    patient_one, patient_two = risk_env["p1"], risk_env["p2"]
    second_patient_user = models.User(
        email="second-mood-patient@test",
        hashed_password="x",
        role=models.UserRole.PATIENT,
        full_name="Second Mood Patient",
        patient_id=patient_two.id,
    )
    db.add(second_patient_user)
    # Historical over-limit data remains valid and must not block a new UTC day.
    db.add_all(
        [
            models.MoodLog(
                patient_id=patient_one.id,
                mood_score=6,
                logged_at=datetime(2026, 7, 14, 8 + hour),
            )
            for hour in range(3)
        ]
    )
    db.commit()
    patient_two_headers = {
        "Authorization": f"Bearer {create_access_token({'sub': str(second_patient_user.id)})}"
    }

    calls = []
    day_one = datetime(2026, 7, 15, 23, 59, 30)
    monkeypatch.setattr("app.routers.mood.utc_now", lambda: day_one)
    monkeypatch.setattr(
        "app.routers.mood.trigger_event_recomputation",
        lambda patient_id: calls.append(patient_id),
    )

    first = client.post("/mood-logs/", headers=headers["patient"], json={"mood_score": 5})
    second = client.post("/mood-logs/", headers=headers["patient"], json={"mood_score": 7})
    assert first.status_code == 201 and second.status_code == 201
    risk_count_before_rejection = db.query(models.RiskScore).count()
    rejected = client.post("/mood-logs/", headers=headers["patient"], json={"mood_score": 9})
    assert rejected.status_code == 409
    assert "2 mood check-ins" in rejected.json()["detail"]
    assert db.query(models.RiskScore).count() == risk_count_before_rejection
    assert calls == [patient_one.id, patient_one.id]

    other_patient = client.post(
        "/mood-logs/", headers=patient_two_headers, json={"mood_score": 8}
    )
    assert other_patient.status_code == 201
    assert calls[-1] == patient_two.id

    monkeypatch.setattr(
        "app.routers.mood.utc_now", lambda: datetime(2026, 7, 16, 0, 0, 1)
    )
    next_day = client.post(
        "/mood-logs/", headers=headers["patient"], json={"mood_score": 6}
    )
    assert next_day.status_code == 201
    assert calls[-1] == patient_one.id
