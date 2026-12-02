"""Persistence, alerting, event triggers, and scheduling for risk monitoring."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from .. import models
from ..algorithms.relapse_early_warning import (
    ALGORITHM_VERSION,
    RELAPSE_WARNING_V1,
    calculate_risk,
    risk_requirements,
)
from ..database import SessionLocal


logger = logging.getLogger("mindpath.risk_monitoring")
_last_background_run = None
_scheduler_task = None


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def calculate_patient_risk(db: Session, patient: models.Patient, *, now=None):
    aware_now = _aware(now or utc_now())
    start = (aware_now - timedelta(days=RELAPSE_WARNING_V1["baseline_days"] + RELAPSE_WARNING_V1["recent_days"])).replace(tzinfo=None)
    end = aware_now.replace(tzinfo=None)
    moods = db.query(models.MoodLog).filter(
        models.MoodLog.patient_id == patient.id,
        models.MoodLog.logged_at >= start,
        models.MoodLog.logged_at <= end,
    ).order_by(models.MoodLog.logged_at, models.MoodLog.id).all()
    notes = db.query(models.SessionNote).filter(
        models.SessionNote.patient_id == patient.id,
        models.SessionNote.created_at >= start,
        models.SessionNote.created_at <= end,
    ).order_by(models.SessionNote.created_at, models.SessionNote.id).all()
    appointments = db.query(models.Appointment).filter(
        models.Appointment.patient_id == patient.id,
        models.Appointment.scheduled_at >= start,
        models.Appointment.scheduled_at <= end,
    ).order_by(models.Appointment.scheduled_at, models.Appointment.id).all()
    return calculate_risk(patient.id, moods, notes, appointments, now=aware_now)


def risk_row_to_result(row: models.RiskScore):
    try:
        result = json.loads(row.contributing_factors or "{}")
    except (TypeError, json.JSONDecodeError):
        result = {}
    result.update({
        "risk_score_id": row.id,
        "patient_id": row.patient_id,
        "algorithm_version": row.algorithm_version or result.get("algorithm_version") or "legacy",
        "risk_score": None if row.risk_level == models.RiskLevel.INSUFFICIENT_DATA else row.score,
        "risk_level": row.risk_level.value if row.risk_level else result.get("risk_level", "INSUFFICIENT_DATA"),
        "confidence": row.confidence.value if row.confidence else result.get("confidence", "LOW"),
        "computed_at": row.computed_at,
        "generation_source": row.generation_source.value if row.generation_source else result.get("generation_source"),
        "summary": row.summary or result.get("summary") or "Legacy risk record; detailed evidence is unavailable.",
    })
    result.setdefault("windows", {})
    result.setdefault("signals", {})
    result.setdefault("effective_weights", {})
    result.setdefault("data_quality", [])
    result.setdefault("requirements", risk_requirements())
    return result


def _alert_reason(previous, result):
    level = models.RiskLevel(result["risk_level"])
    previous_level = previous.risk_level if previous else None
    previous_score = previous.score if previous else 0.0
    if level == models.RiskLevel.HIGH and previous_level != models.RiskLevel.HIGH:
        return "Risk signal crossed into HIGH and requires clinician review"
    if level == models.RiskLevel.ELEVATED and previous_level in {None, models.RiskLevel.LOW, models.RiskLevel.INSUFFICIENT_DATA}:
        return "Risk signal crossed from low/insufficient evidence into ELEVATED"
    if level == models.RiskLevel.HIGH and previous_level == models.RiskLevel.HIGH:
        increase = (result["risk_score"] or 0) - previous_score
        if increase >= RELAPSE_WARNING_V1["high_increase_alert_delta"]:
            return f"HIGH risk signal increased meaningfully by {increase:.2f}"
    return None


def _maybe_create_alert(db, patient_id, risk_row, previous, result):
    reason = _alert_reason(previous, result)
    if not reason:
        return None
    level = models.RiskLevel(result["risk_level"])
    open_duplicate = db.query(models.RiskAlert).filter(
        models.RiskAlert.patient_id == patient_id,
        models.RiskAlert.alert_level == level,
        models.RiskAlert.status.in_([models.RiskAlertStatus.OPEN, models.RiskAlertStatus.ACKNOWLEDGED]),
    ).first()
    if open_duplicate:
        return None
    cooldown_start = utc_now() - timedelta(hours=RELAPSE_WARNING_V1["alert_cooldown_hours"])
    recent_alert = db.query(models.RiskAlert).filter(
        models.RiskAlert.patient_id == patient_id,
        models.RiskAlert.created_at >= cooldown_start,
    ).order_by(models.RiskAlert.created_at.desc()).first()
    # A stronger crossing into HIGH is never hidden by a recent lower-level
    # alert; the cooldown suppresses repetition of the same condition.
    if recent_alert and recent_alert.alert_level == level:
        return None
    alert = models.RiskAlert(
        patient_id=patient_id,
        risk_score_id=risk_row.id,
        alert_level=level,
        previous_risk_level=previous.risk_level if previous else None,
        trigger_reason=reason,
        status=models.RiskAlertStatus.OPEN,
    )
    db.add(alert)
    db.flush()
    return alert


def compute_and_persist(db: Session, patient: models.Patient, *, generated_by_user_id=None,
                        source=models.RiskGenerationSource.MANUAL, now=None):
    previous = db.query(models.RiskScore).filter(
        models.RiskScore.patient_id == patient.id
    ).order_by(models.RiskScore.computed_at.desc(), models.RiskScore.id.desc()).first()
    result = calculate_patient_risk(db, patient, now=now)
    result["generation_source"] = source.value
    windows = result["windows"]
    stored_explanation = json.dumps(result, sort_keys=True, default=str)
    risk_row = models.RiskScore(
        patient_id=patient.id,
        score=result["risk_score"] if result["risk_score"] is not None else 0.0,
        risk_level=models.RiskLevel(result["risk_level"]),
        confidence=models.RiskConfidence(result["confidence"]),
        algorithm_version=ALGORITHM_VERSION,
        baseline_start=_aware(windows["baseline_start"]).replace(tzinfo=None),
        baseline_end=_aware(windows["baseline_end"]).replace(tzinfo=None),
        recent_start=_aware(windows["recent_start"]).replace(tzinfo=None),
        recent_end=_aware(windows["recent_end"]).replace(tzinfo=None),
        contributing_factors=stored_explanation,
        summary=result["summary"],
        generated_by_user_id=generated_by_user_id,
        generation_source=source,
        computed_at=_aware(result["computed_at"]).replace(tzinfo=None),
    )
    try:
        db.add(risk_row)
        db.flush()
        alert = _maybe_create_alert(db, patient.id, risk_row, previous, result)
        db.commit()
        db.refresh(risk_row)
        if alert:
            db.refresh(alert)
        result["risk_score_id"] = risk_row.id
        result["computed_at"] = risk_row.computed_at
        return {"risk": result, "alert": alert, "alert_created": alert is not None}
    except Exception:
        db.rollback()
        raise


def recompute_active_patients(db: Session, *, source=models.RiskGenerationSource.SCHEDULED,
                              generated_by_user_id=None, batch_size=50):
    processed = succeeded = failed = alerts_created = 0
    failures = []
    last_id = 0
    while True:
        ids = [row[0] for row in db.query(models.Patient.id).filter(
            models.Patient.is_active.is_(True), models.Patient.id > last_id
        ).order_by(models.Patient.id).limit(batch_size).all()]
        if not ids:
            break
        for patient_id in ids:
            processed += 1
            try:
                patient = db.get(models.Patient, patient_id)
                outcome = compute_and_persist(
                    db, patient, generated_by_user_id=generated_by_user_id, source=source
                )
                succeeded += 1
                alerts_created += outcome["alert_created"]
            except Exception:
                db.rollback()
                failed += 1
                failures.append({"patient_id": patient_id, "reason": "Risk calculation failed"})
                logger.error("Risk calculation failed for one patient; clinical content omitted")
        last_id = ids[-1]
    return {"processed": processed, "succeeded": succeeded, "failed": failed,
            "alerts_created": alerts_created, "failures": failures}


def trigger_event_recomputation(patient_id: int):
    db = SessionLocal()
    try:
        patient = db.get(models.Patient, patient_id)
        if patient and patient.is_active:
            compute_and_persist(db, patient, source=models.RiskGenerationSource.EVENT_TRIGGER)
    except Exception:
        db.rollback()
        logger.error("Background risk calculation failed; clinical source operation remains committed")
    finally:
        db.close()


def run_scheduled_recomputation():
    global _last_background_run
    db = SessionLocal()
    try:
        result = recompute_active_patients(db, source=models.RiskGenerationSource.SCHEDULED)
        _last_background_run = utc_now()
        return result
    finally:
        db.close()


def get_last_background_run():
    return _last_background_run


def scheduler_enabled():
    return os.getenv("MINDPATH_RISK_SCHEDULER_ENABLED", "true").lower() in {"1", "true", "yes"}


async def _scheduler_loop():
    interval = max(60, int(os.getenv("MINDPATH_RISK_SCHEDULER_INTERVAL_SECONDS", "21600")))
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(run_scheduled_recomputation)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.error("Scheduled risk-monitoring job failed; clinical content omitted")


def start_scheduler():
    global _scheduler_task
    if scheduler_enabled() and (_scheduler_task is None or _scheduler_task.done()):
        _scheduler_task = asyncio.create_task(_scheduler_loop(), name="mindpath-risk-monitoring")


async def stop_scheduler():
    global _scheduler_task
    if _scheduler_task and not _scheduler_task.done():
        _scheduler_task.cancel()
        try:
            await _scheduler_task
        except asyncio.CancelledError:
            pass
    _scheduler_task = None
