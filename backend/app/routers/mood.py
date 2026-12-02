from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import get_assigned_patient_or_404, require_roles
from ..services.risk_monitoring_service import trigger_event_recomputation

router = APIRouter(prefix="/mood-logs", tags=["mood-logs"])
all_roles = require_roles(
    models.UserRole.ADMIN, models.UserRole.THERAPIST, models.UserRole.PATIENT
)
patient_only = require_roles(models.UserRole.PATIENT)
DAILY_MOOD_LOG_LIMIT = 2
_mood_creation_lock = Lock()


def utc_now() -> datetime:
    """Return a naive UTC timestamp, matching the database's DateTime columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.post("/", response_model=schemas.MoodLogOut, status_code=201)
def create_mood_log(
    payload: schemas.MoodLogCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(patient_only),
):
    if payload.patient_id is not None and payload.patient_id != current_user.patient_id:
        raise HTTPException(status_code=403, detail="Patients may log only their own mood")
    with _mood_creation_lock:
        # PostgreSQL deployments additionally serialize this patient's writes
        # at the database row; the process lock provides the equivalent safety
        # for the project's local SQLite configuration.
        db.query(models.Patient.id).filter(
            models.Patient.id == current_user.patient_id
        ).with_for_update().one()
        now = utc_now()
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start + timedelta(days=1)
        today_count = (
            db.query(models.MoodLog)
            .filter(
                models.MoodLog.patient_id == current_user.patient_id,
                models.MoodLog.logged_at >= day_start,
                models.MoodLog.logged_at < day_end,
            )
            .count()
        )
        if today_count >= DAILY_MOOD_LOG_LIMIT:
            raise HTTPException(
                status_code=409,
                detail=(
                    "You have already completed 2 mood check-ins today. "
                    "You can check in again tomorrow (UTC)."
                ),
            )

        log = models.MoodLog(
            patient_id=current_user.patient_id,
            mood_score=payload.mood_score,
            note=payload.note,
            logged_at=now,
        )
        db.add(log)
        db.commit()
        db.refresh(log)
    background_tasks.add_task(trigger_event_recomputation, log.patient_id)
    return log


@router.get("/", response_model=List[schemas.MoodLogOut])
def list_mood_logs(
    patient_id: int | None = None,
    skip: int = 0,
    limit: int = 200,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(all_roles),
):
    query = db.query(models.MoodLog)
    if current_user.role == models.UserRole.PATIENT:
        query = query.filter(models.MoodLog.patient_id == current_user.patient_id)
    elif current_user.role == models.UserRole.THERAPIST:
        query = query.join(models.Patient).filter(
            models.Patient.therapist_id == current_user.therapist_id
        )
        if patient_id is not None:
            get_assigned_patient_or_404(patient_id, current_user, db)
            query = query.filter(models.MoodLog.patient_id == patient_id)
    elif patient_id is not None:
        get_assigned_patient_or_404(patient_id, current_user, db)
        query = query.filter(models.MoodLog.patient_id == patient_id)
    return query.order_by(models.MoodLog.logged_at).offset(skip).limit(limit).all()
