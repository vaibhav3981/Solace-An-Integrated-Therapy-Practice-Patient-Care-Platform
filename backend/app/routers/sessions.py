from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import get_assigned_patient_or_404, require_roles
from ..services import sentiment_service
from ..services.risk_monitoring_service import trigger_event_recomputation

router = APIRouter(prefix="/session-notes", tags=["session-notes"])
clinical_roles = require_roles(models.UserRole.ADMIN, models.UserRole.THERAPIST)


def _note_or_404(
    note_id: int, current_user: models.User, db: Session
) -> models.SessionNote:
    query = db.query(models.SessionNote).filter(models.SessionNote.id == note_id)
    if current_user.role == models.UserRole.THERAPIST:
        query = query.join(models.Patient).filter(
            models.Patient.therapist_id == current_user.therapist_id
        )
    note = query.first()
    if note is None:
        raise HTTPException(status_code=404, detail="Session note not found")
    return note


@router.post("/", response_model=schemas.SessionNoteOut, status_code=201)
def create_session_note(
    payload: schemas.SessionNoteCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    get_assigned_patient_or_404(payload.patient_id, current_user, db)
    if payload.appointment_id is not None:
        appointment = db.get(models.Appointment, payload.appointment_id)
        if appointment is None or appointment.patient_id != payload.patient_id:
            raise HTTPException(status_code=404, detail="Appointment not found")
        if (
            current_user.role == models.UserRole.THERAPIST
            and appointment.therapist_id != current_user.therapist_id
        ):
            raise HTTPException(status_code=404, detail="Appointment not found")

    note = models.SessionNote(**payload.model_dump())
    note.sentiment_score = sentiment_service.analyze_sentiment(payload.raw_text)
    db.add(note)
    db.commit()
    db.refresh(note)
    background_tasks.add_task(trigger_event_recomputation, note.patient_id)
    return note


@router.get("/", response_model=List[schemas.SessionNoteOut])
def list_session_notes(
    patient_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    query = db.query(models.SessionNote)
    if current_user.role == models.UserRole.THERAPIST:
        query = query.join(models.Patient).filter(
            models.Patient.therapist_id == current_user.therapist_id
        )
    if patient_id is not None:
        get_assigned_patient_or_404(patient_id, current_user, db)
        query = query.filter(models.SessionNote.patient_id == patient_id)
    return query.order_by(models.SessionNote.created_at).offset(skip).limit(limit).all()


@router.get("/{note_id}", response_model=schemas.SessionNoteOut)
def get_session_note(
    note_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    return _note_or_404(note_id, current_user, db)
