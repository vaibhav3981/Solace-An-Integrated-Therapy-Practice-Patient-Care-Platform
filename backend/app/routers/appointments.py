from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import (
    get_assigned_patient_or_404,
    get_owned_appointment_or_404,
    get_patient_or_404,
    get_therapist_or_404,
    require_roles,
)
from ..services import video_service
from ..services.risk_monitoring_service import trigger_event_recomputation

router = APIRouter(prefix="/appointments", tags=["appointments"])
all_roles = require_roles(
    models.UserRole.ADMIN, models.UserRole.THERAPIST, models.UserRole.PATIENT
)
clinical_roles = require_roles(models.UserRole.ADMIN, models.UserRole.THERAPIST)


@router.post("/", response_model=schemas.AppointmentOut, status_code=201)
def create_appointment(
    payload: schemas.AppointmentCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    if current_user.role == models.UserRole.THERAPIST:
        if payload.therapist_id != current_user.therapist_id:
            raise HTTPException(status_code=403, detail="Cannot schedule for another therapist")
        patient = get_assigned_patient_or_404(payload.patient_id, current_user, db)
        therapist_id = current_user.therapist_id
    else:
        patient = get_patient_or_404(payload.patient_id, db)
        get_therapist_or_404(payload.therapist_id, db)
        therapist_id = payload.therapist_id

    db_appointment = models.Appointment(
        patient_id=patient.id,
        therapist_id=therapist_id,
        scheduled_at=payload.scheduled_at,
        video_call_url=video_service.create_meeting_link(patient.id, therapist_id),
    )
    db.add(db_appointment)
    db.commit()
    db.refresh(db_appointment)
    return db_appointment


@router.get("/", response_model=List[schemas.AppointmentOut])
def list_appointments(
    patient_id: int | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(all_roles),
):
    query = db.query(models.Appointment)
    if current_user.role == models.UserRole.THERAPIST:
        query = query.filter(models.Appointment.therapist_id == current_user.therapist_id)
        if patient_id is not None:
            get_assigned_patient_or_404(patient_id, current_user, db)
            query = query.filter(models.Appointment.patient_id == patient_id)
    elif current_user.role == models.UserRole.PATIENT:
        query = query.filter(models.Appointment.patient_id == current_user.patient_id)
    elif patient_id is not None:
        get_patient_or_404(patient_id, db)
        query = query.filter(models.Appointment.patient_id == patient_id)
    return query.order_by(models.Appointment.scheduled_at).offset(skip).limit(limit).all()


@router.get("/{appointment_id}", response_model=schemas.AppointmentOut)
def get_appointment(
    appointment_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(all_roles),
):
    return get_owned_appointment_or_404(appointment_id, current_user, db)


@router.patch("/{appointment_id}", response_model=schemas.AppointmentOut)
def update_appointment(
    appointment_id: int,
    update: schemas.AppointmentUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    appointment = get_owned_appointment_or_404(appointment_id, current_user, db)
    previous_status = appointment.status
    for field, value in update.model_dump(exclude_unset=True).items():
        setattr(appointment, field, value)
    db.commit()
    db.refresh(appointment)
    if (
        appointment.status != previous_status
        and appointment.status in {
            models.AppointmentStatus.COMPLETED,
            models.AppointmentStatus.CANCELLED,
            models.AppointmentStatus.NO_SHOW,
        }
    ):
        background_tasks.add_task(trigger_event_recomputation, appointment.patient_id)
    return appointment


@router.delete("/{appointment_id}")
def delete_appointment(
    appointment_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    appointment = get_owned_appointment_or_404(appointment_id, current_user, db)
    if db.query(models.SessionNote).filter(models.SessionNote.appointment_id == appointment_id).first():
        raise HTTPException(
            status_code=409,
            detail="Appointment has a clinical session note and cannot be deleted",
        )
    db.delete(appointment)
    db.commit()
    return {"deleted": True}
