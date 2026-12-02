from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import get_assigned_patient_or_404, get_patient_or_404, require_roles
from ..utils.availability import (
    availability_set_slots,
    matching_availability_sets,
    parse_availability,
    serialize_availability,
    slot_sort_key,
)

router = APIRouter(prefix="/patients", tags=["patients"])
admin_only = require_roles(models.UserRole.ADMIN)
clinical_roles = require_roles(models.UserRole.ADMIN, models.UserRole.THERAPIST)
patient_only = require_roles(models.UserRole.PATIENT)
THERAPIST_EDITABLE_FIELDS = {"target_approaches", "group_therapy_suitable"}


def _own_availability(patient: models.Patient) -> dict:
    try:
        slots = sorted(parse_availability(patient.weekly_availability), key=slot_sort_key)
    except ValueError:
        slots = []
    return {
        "availability_sets": matching_availability_sets(patient.weekly_availability),
        "slots": slots,
    }


@router.get("/me/availability", response_model=schemas.PatientAvailabilityOut)
def get_own_availability(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(patient_only),
):
    return _own_availability(get_patient_or_404(current_user.patient_id, db))


@router.patch("/me/availability", response_model=schemas.PatientAvailabilityOut)
def update_own_availability(
    update: schemas.PatientAvailabilityUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(patient_only),
):
    patient = get_patient_or_404(current_user.patient_id, db)
    slots: set[str] = set()
    for key in update.availability_sets:
        slots.update(availability_set_slots(key))
    patient.weekly_availability = serialize_availability(slots)
    db.commit()
    db.refresh(patient)
    return _own_availability(patient)


@router.post("/", response_model=schemas.PatientOut, status_code=201)
def create_patient(
    patient: schemas.PatientCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    db_patient = models.Patient(**patient.model_dump())
    try:
        db.add(db_patient)
        db.commit()
        db.refresh(db_patient)
        return db_patient
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A patient already uses this email") from exc


@router.get("/", response_model=List[schemas.PatientOut])
def list_patients(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    query = db.query(models.Patient)
    if current_user.role == models.UserRole.THERAPIST:
        query = query.filter(models.Patient.therapist_id == current_user.therapist_id)
    return query.order_by(models.Patient.id).offset(skip).limit(limit).all()


@router.get("/{patient_id}", response_model=schemas.PatientOut)
def get_patient(
    patient_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    return get_assigned_patient_or_404(patient_id, current_user, db)


@router.patch("/{patient_id}", response_model=schemas.PatientOut)
def update_patient(
    patient_id: int,
    update: schemas.PatientUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    patient = get_assigned_patient_or_404(patient_id, current_user, db)
    changes = update.model_dump(exclude_unset=True)
    if current_user.role == models.UserRole.THERAPIST and set(changes) - THERAPIST_EDITABLE_FIELDS:
        raise HTTPException(
            status_code=403,
            detail=(
                "Therapists may update only care-plan target approaches and "
                "group-therapy suitability on this route"
            ),
        )
    if "group_therapy_suitable" in changes and changes["group_therapy_suitable"] is None:
        raise HTTPException(status_code=422, detail="group_therapy_suitable must be true or false")
    if update.therapist_id is not None and db.get(models.Therapist, update.therapist_id) is None:
        raise HTTPException(status_code=404, detail="Therapist not found")
    if "target_approaches" in changes:
        requested = {
            part.strip().upper()
            for part in (update.target_approaches or "").split(",")
            if part.strip()
        }
        valid = {approach.value for approach in models.TherapyApproach}
        invalid = requested - valid
        if invalid:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown care-plan approach: {', '.join(sorted(invalid))}",
            )
        therapist = db.get(models.Therapist, patient.therapist_id) if patient.therapist_id else None
        available = {
            part.strip().upper()
            for part in (therapist.approaches if therapist else "").split(",")
            if part.strip()
        }
        unsupported = requested - available
        if unsupported:
            raise HTTPException(
                status_code=422,
                detail=(
                    "The assigned therapist does not provide: "
                    f"{', '.join(sorted(unsupported))}"
                ),
            )
        changes["target_approaches"] = ",".join(sorted(requested)) or None
    for field, value in changes.items():
        setattr(patient, field, value)
    db.commit()
    db.refresh(patient)
    return patient


@router.delete("/{patient_id}")
def delete_patient(
    patient_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    patient = get_patient_or_404(patient_id, db)
    linked = any(
        (
            db.query(models.User).filter(models.User.patient_id == patient_id).first(),
            db.query(models.Appointment).filter(models.Appointment.patient_id == patient_id).first(),
            db.query(models.SessionNote).filter(models.SessionNote.patient_id == patient_id).first(),
            db.query(models.MoodLog).filter(models.MoodLog.patient_id == patient_id).first(),
            db.query(models.ExerciseAssignment).filter(models.ExerciseAssignment.patient_id == patient_id).first(),
            db.query(models.GroupMembership).filter(models.GroupMembership.patient_id == patient_id).first(),
            db.query(models.ConsentRecord).filter(models.ConsentRecord.patient_id == patient_id).first(),
            db.query(models.BillingRecord).filter(models.BillingRecord.patient_id == patient_id).first(),
        )
    )
    if linked:
        raise HTTPException(
            status_code=409,
            detail="Patient has linked account or clinical data and cannot be deleted safely",
        )
    db.delete(patient)
    db.commit()
    return {"deleted": True}
