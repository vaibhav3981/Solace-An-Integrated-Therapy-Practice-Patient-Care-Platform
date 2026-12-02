from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..algorithms.cohort_formation import GROUP_CONSENT_TYPE, _latest_group_consent
from ..database import get_db
from ..deps import get_assigned_patient_or_404, require_roles

router = APIRouter(prefix="/consent", tags=["consent"])
all_roles = require_roles(
    models.UserRole.ADMIN, models.UserRole.THERAPIST, models.UserRole.PATIENT
)
patient_only = require_roles(models.UserRole.PATIENT)


def _is_group_consent(record: models.ConsentRecord) -> bool:
    return (record.consent_type or "").strip().lower() == GROUP_CONSENT_TYPE


def _sync_own_group_opt_in(db: Session, current_user: models.User) -> None:
    """Mirror the caller's latest group-therapy consent onto group_therapy_opt_in."""
    db.flush()
    patient = db.get(models.Patient, current_user.patient_id)
    db.refresh(patient, ["consent_records"])
    patient.group_therapy_opt_in = _latest_group_consent(patient)


@router.post("/", response_model=schemas.ConsentRecordOut, status_code=201)
def create_consent(
    payload: schemas.ConsentRecordCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(patient_only),
):
    if payload.patient_id != current_user.patient_id:
        raise HTTPException(status_code=403, detail="Patients may manage only their own consent")
    record = models.ConsentRecord(**payload.model_dump())
    db.add(record)
    if _is_group_consent(record):
        _sync_own_group_opt_in(db, current_user)
    db.commit()
    db.refresh(record)
    return record


@router.get("/", response_model=List[schemas.ConsentRecordOut])
def list_consent(
    patient_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(all_roles),
):
    query = db.query(models.ConsentRecord)
    if current_user.role == models.UserRole.PATIENT:
        query = query.filter(models.ConsentRecord.patient_id == current_user.patient_id)
    elif current_user.role == models.UserRole.THERAPIST:
        query = query.join(models.Patient).filter(
            models.Patient.therapist_id == current_user.therapist_id
        )
        if patient_id is not None:
            get_assigned_patient_or_404(patient_id, current_user, db)
            query = query.filter(models.ConsentRecord.patient_id == patient_id)
    elif patient_id is not None:
        get_assigned_patient_or_404(patient_id, current_user, db)
        query = query.filter(models.ConsentRecord.patient_id == patient_id)
    return query.order_by(models.ConsentRecord.granted_at.desc()).all()


@router.patch("/{record_id}", response_model=schemas.ConsentRecordOut)
def update_consent(
    record_id: int,
    payload: schemas.ConsentRecordUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(patient_only),
):
    record = (
        db.query(models.ConsentRecord)
        .filter(
            models.ConsentRecord.id == record_id,
            models.ConsentRecord.patient_id == current_user.patient_id,
        )
        .first()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Consent record not found")
    record.granted = payload.granted
    if _is_group_consent(record):
        _sync_own_group_opt_in(db, current_user)
    db.commit()
    db.refresh(record)
    return record
