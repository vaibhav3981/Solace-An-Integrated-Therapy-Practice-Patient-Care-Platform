"""Clinician-only personalized early-warning and alert workflow APIs."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import get_assigned_patient_or_404, require_roles
from ..services import risk_monitoring_service as service


router = APIRouter(prefix="/risk-monitoring", tags=["risk-monitoring"])
clinical_roles = require_roles(models.UserRole.ADMIN, models.UserRole.THERAPIST)
admin_only = require_roles(models.UserRole.ADMIN)


def _owned_alert(alert_id, current_user, db):
    alert = db.get(models.RiskAlert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Risk alert not found")
    get_assigned_patient_or_404(alert.patient_id, current_user, db)
    return alert


@router.post("/patients/{patient_id}/preview", response_model=schemas.RiskCalculationOut)
def preview(patient_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(clinical_roles)):
    patient = get_assigned_patient_or_404(patient_id, current_user, db)
    return service.calculate_patient_risk(db, patient)


@router.post("/patients/{patient_id}/compute", response_model=schemas.RiskComputeOut, status_code=201)
def compute(patient_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(clinical_roles)):
    patient = get_assigned_patient_or_404(patient_id, current_user, db)
    return service.compute_and_persist(
        db, patient, generated_by_user_id=current_user.id,
        source=models.RiskGenerationSource.MANUAL,
    )


@router.post("/recompute-all", response_model=schemas.RiskRecomputeAllOut)
def recompute_all(db: Session = Depends(get_db), current_user: models.User = Depends(admin_only)):
    return service.recompute_active_patients(
        db, source=models.RiskGenerationSource.MANUAL, generated_by_user_id=current_user.id
    )


@router.get("/patients/{patient_id}/latest", response_model=schemas.RiskCalculationOut)
def latest(patient_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(clinical_roles)):
    get_assigned_patient_or_404(patient_id, current_user, db)
    row = db.query(models.RiskScore).filter(models.RiskScore.patient_id == patient_id).order_by(
        models.RiskScore.computed_at.desc(), models.RiskScore.id.desc()
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="No risk calculation exists for this patient")
    return service.risk_row_to_result(row)


@router.get("/patients/{patient_id}/history", response_model=list[schemas.RiskCalculationOut])
def history(patient_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(clinical_roles)):
    get_assigned_patient_or_404(patient_id, current_user, db)
    rows = db.query(models.RiskScore).filter(models.RiskScore.patient_id == patient_id).order_by(
        models.RiskScore.computed_at, models.RiskScore.id
    ).all()
    return [service.risk_row_to_result(row) for row in rows]


def _alert_query(db, current_user, status=None, level=None, therapist_id=None, date_from=None, date_to=None):
    query = db.query(models.RiskAlert).join(models.Patient)
    if current_user.role == models.UserRole.THERAPIST:
        query = query.filter(models.Patient.therapist_id == current_user.therapist_id)
    elif therapist_id is not None:
        query = query.filter(models.Patient.therapist_id == therapist_id)
    if status:
        query = query.filter(models.RiskAlert.status == status)
    if level:
        query = query.filter(models.RiskAlert.alert_level == level)
    if date_from:
        query = query.filter(models.RiskAlert.created_at >= date_from)
    if date_to:
        query = query.filter(models.RiskAlert.created_at <= date_to)
    return query


@router.get("/alerts", response_model=list[schemas.RiskAlertOut])
def list_alerts(
    status: models.RiskAlertStatus | None = None,
    risk_level: models.RiskLevel | None = None,
    therapist_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    return _alert_query(db, current_user, status, risk_level, therapist_id, date_from, date_to).order_by(
        models.RiskAlert.created_at.desc(), models.RiskAlert.id.desc()
    ).all()


@router.get("/alerts/{alert_id}", response_model=schemas.RiskAlertOut)
def get_alert(alert_id: int, db: Session = Depends(get_db), current_user: models.User = Depends(clinical_roles)):
    return _owned_alert(alert_id, current_user, db)


@router.post("/alerts/{alert_id}/acknowledge", response_model=schemas.RiskAlertOut)
def acknowledge(alert_id: int, payload: schemas.RiskAlertNote, db: Session = Depends(get_db), current_user: models.User = Depends(clinical_roles)):
    alert = _owned_alert(alert_id, current_user, db)
    if alert.status in {models.RiskAlertStatus.RESOLVED, models.RiskAlertStatus.DISMISSED}:
        raise HTTPException(status_code=409, detail="Closed alerts cannot be acknowledged")
    alert.status = models.RiskAlertStatus.ACKNOWLEDGED
    alert.acknowledged_at = service.utc_now()
    alert.acknowledged_by_user_id = current_user.id
    alert.acknowledgement_note = payload.note.strip() if payload.note else None
    db.commit(); db.refresh(alert)
    return alert


def _close_alert(alert, current_user, note, status, db):
    if alert.status in {models.RiskAlertStatus.RESOLVED, models.RiskAlertStatus.DISMISSED}:
        raise HTTPException(status_code=409, detail="This alert is already closed")
    alert.status = status
    alert.resolved_at = service.utc_now()
    alert.resolved_by_user_id = current_user.id
    alert.resolution_note = note.strip()
    db.commit(); db.refresh(alert)
    return alert


@router.post("/alerts/{alert_id}/resolve", response_model=schemas.RiskAlertOut)
def resolve(alert_id: int, payload: schemas.RiskAlertResolution, db: Session = Depends(get_db), current_user: models.User = Depends(clinical_roles)):
    return _close_alert(_owned_alert(alert_id, current_user, db), current_user, payload.note, models.RiskAlertStatus.RESOLVED, db)


@router.post("/alerts/{alert_id}/dismiss", response_model=schemas.RiskAlertOut)
def dismiss(alert_id: int, payload: schemas.RiskAlertResolution, db: Session = Depends(get_db), current_user: models.User = Depends(admin_only)):
    return _close_alert(_owned_alert(alert_id, current_user, db), current_user, payload.note, models.RiskAlertStatus.DISMISSED, db)


@router.get("/overview", response_model=schemas.RiskOverviewOut)
def overview(
    risk_level: models.RiskLevel | None = None,
    confidence: models.RiskConfidence | None = None,
    alert_status: models.RiskAlertStatus | None = None,
    therapist_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    patient_query = db.query(models.Patient).filter(models.Patient.is_active.is_(True))
    if current_user.role == models.UserRole.THERAPIST:
        patient_query = patient_query.filter(models.Patient.therapist_id == current_user.therapist_id)
    elif therapist_id is not None:
        patient_query = patient_query.filter(models.Patient.therapist_id == therapist_id)
    patients = patient_query.order_by(models.Patient.id).all()
    ids = [patient.id for patient in patients]
    score_query = db.query(models.RiskScore).filter(models.RiskScore.patient_id.in_(ids)) if ids else None
    if score_query is not None and date_from:
        score_query = score_query.filter(models.RiskScore.computed_at >= date_from)
    if score_query is not None and date_to:
        score_query = score_query.filter(models.RiskScore.computed_at <= date_to)
    score_rows = score_query.order_by(models.RiskScore.computed_at.desc(), models.RiskScore.id.desc()).all() if score_query is not None else []
    latest_by_patient = {}
    for row in score_rows:
        latest_by_patient.setdefault(row.patient_id, row)
    patient_rows = []
    for patient in patients:
        row = latest_by_patient.get(patient.id)
        if risk_level and (row is None or row.risk_level != risk_level):
            continue
        if confidence and (row is None or row.confidence != confidence):
            continue
        patient_rows.append({
            "patient_id": patient.id, "patient_name": patient.full_name,
            "therapist_id": patient.therapist_id,
            "risk": service.risk_row_to_result(row) if row else None,
        })
    alerts = _alert_query(db, current_user, alert_status, risk_level, therapist_id, date_from, date_to).order_by(
        models.RiskAlert.created_at.desc()
    ).all()
    levels = [row["risk"]["risk_level"] if row["risk"] else "INSUFFICIENT_DATA" for row in patient_rows]
    histories = {}
    for row in score_rows:
        histories.setdefault(row.patient_id, []).append(row)
    recently_changed = 0
    for rows in histories.values():
        if len(rows) >= 2:
            latest, previous = rows[0], rows[1]
            if latest.risk_level != previous.risk_level or abs(latest.score - previous.score) >= 0.15:
                recently_changed += 1
    return {
        "patients": patient_rows,
        "alerts": alerts,
        "last_background_run": service.get_last_background_run(),
        "counts": {
            "open_alerts": sum(alert.status == models.RiskAlertStatus.OPEN for alert in alerts),
            "acknowledged_alerts": sum(alert.status == models.RiskAlertStatus.ACKNOWLEDGED for alert in alerts),
            "resolved_alerts": sum(alert.status == models.RiskAlertStatus.RESOLVED for alert in alerts),
            "elevated_patients": levels.count("ELEVATED"),
            "high_patients": levels.count("HIGH"),
            "insufficient_patients": levels.count("INSUFFICIENT_DATA"),
            "recently_changed_scores": recently_changed,
        },
    }
