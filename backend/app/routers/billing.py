from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import get_patient_or_404, require_roles

router = APIRouter(prefix="/billing", tags=["billing"])
admin_only = require_roles(models.UserRole.ADMIN)


@router.post("/", response_model=schemas.BillingRecordOut, status_code=201)
def create_billing_record(
    payload: schemas.BillingRecordCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    get_patient_or_404(payload.patient_id, db)
    if payload.appointment_id is not None:
        appointment = db.get(models.Appointment, payload.appointment_id)
        if appointment is None or appointment.patient_id != payload.patient_id:
            raise HTTPException(status_code=404, detail="Appointment not found")
    record = models.BillingRecord(**payload.model_dump())
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@router.get("/", response_model=List[schemas.BillingRecordOut])
def list_billing_records(
    patient_id: int | None = None,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    query = db.query(models.BillingRecord)
    if patient_id is not None:
        get_patient_or_404(patient_id, db)
        query = query.filter(models.BillingRecord.patient_id == patient_id)
    return query.order_by(models.BillingRecord.issued_at.desc()).all()


@router.patch("/{record_id}/mark-paid", response_model=schemas.BillingRecordOut)
def mark_paid(
    record_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    record = db.get(models.BillingRecord, record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Billing record not found")
    record.paid = True
    db.commit()
    db.refresh(record)
    return record
