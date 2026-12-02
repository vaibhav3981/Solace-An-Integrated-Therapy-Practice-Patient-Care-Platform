from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import get_therapist_or_404, require_roles

router = APIRouter(prefix="/therapists", tags=["therapists"])
admin_only = require_roles(models.UserRole.ADMIN)
therapist_only = require_roles(models.UserRole.THERAPIST)


@router.get("/me", response_model=schemas.TherapistOut)
def own_profile(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(therapist_only),
):
    return get_therapist_or_404(current_user.therapist_id, db)


@router.post("/", response_model=schemas.TherapistOut, status_code=201)
def create_therapist(
    therapist: schemas.TherapistCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    raise HTTPException(
        status_code=409,
        detail="Create therapist login accounts through POST /users so identity and profile stay linked",
    )


@router.get("/", response_model=List[schemas.TherapistOut])
def list_therapists(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    return db.query(models.Therapist).order_by(models.Therapist.id).offset(skip).limit(limit).all()


@router.get("/{therapist_id}", response_model=schemas.TherapistOut)
def get_therapist(
    therapist_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    return get_therapist_or_404(therapist_id, db)


@router.patch("/{therapist_id}", response_model=schemas.TherapistOut)
def update_therapist(
    therapist_id: int,
    update: schemas.TherapistUpdate,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    therapist = get_therapist_or_404(therapist_id, db)
    for field, value in update.model_dump(exclude_unset=True).items():
        setattr(therapist, field, value)
    linked_user = db.query(models.User).filter(models.User.therapist_id == therapist_id).first()
    if linked_user:
        if update.full_name is not None:
            linked_user.full_name = update.full_name
        if update.email is not None:
            linked_user.email = update.email
    db.commit()
    db.refresh(therapist)
    return therapist


@router.delete("/{therapist_id}")
def delete_therapist(
    therapist_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    therapist = get_therapist_or_404(therapist_id, db)
    linked = any(
        (
            db.query(models.User).filter(models.User.therapist_id == therapist_id).first(),
            db.query(models.Patient).filter(models.Patient.therapist_id == therapist_id).first(),
            db.query(models.Appointment).filter(models.Appointment.therapist_id == therapist_id).first(),
            db.query(models.TherapyGroup).filter(models.TherapyGroup.therapist_id == therapist_id).first(),
        )
    )
    if linked:
        raise HTTPException(
            status_code=409,
            detail="Therapist has a login or linked clinical data; manage the account through /users and reassign data first",
        )
    db.delete(therapist)
    db.commit()
    return {"deleted": True}
