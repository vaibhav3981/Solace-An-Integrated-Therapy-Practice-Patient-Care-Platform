from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import (
    get_owned_group_or_404,
    get_patient_or_404,
    get_therapist_or_404,
    require_roles,
)

router = APIRouter(prefix="/groups", tags=["groups"])
admin_only = require_roles(models.UserRole.ADMIN)
clinical_roles = require_roles(models.UserRole.ADMIN, models.UserRole.THERAPIST)


@router.post("/", response_model=schemas.TherapyGroupOut, status_code=201)
def create_group(
    payload: schemas.TherapyGroupCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    if payload.therapist_id is not None:
        get_therapist_or_404(payload.therapist_id, db)
    group = models.TherapyGroup(**payload.model_dump())
    db.add(group)
    db.commit()
    db.refresh(group)
    return group


@router.get("/", response_model=List[schemas.TherapyGroupOut])
def list_groups(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    query = db.query(models.TherapyGroup)
    if current_user.role == models.UserRole.THERAPIST:
        query = query.filter(models.TherapyGroup.therapist_id == current_user.therapist_id)
    return query.order_by(models.TherapyGroup.id).all()


@router.patch("/{group_id}", response_model=schemas.TherapyGroupOut)
def update_group(
    group_id: int,
    payload: schemas.TherapyGroupUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(admin_only),
):
    group = get_owned_group_or_404(group_id, current_user, db)
    if payload.therapist_id is not None:
        get_therapist_or_404(payload.therapist_id, db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(group, field, value)
    db.commit()
    db.refresh(group)
    return group


@router.get("/{group_id}/members", response_model=List[schemas.GroupMembershipOut])
def list_members(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    get_owned_group_or_404(group_id, current_user, db)
    return (
        db.query(models.GroupMembership)
        .filter(models.GroupMembership.group_id == group_id)
        .order_by(models.GroupMembership.id)
        .all()
    )


@router.post("/{group_id}/members", response_model=schemas.GroupMembershipOut, status_code=201)
def add_member(
    group_id: int,
    payload: schemas.GroupMembershipCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(admin_only),
):
    group = get_owned_group_or_404(group_id, current_user, db)
    get_patient_or_404(payload.patient_id, db)
    existing = (
        db.query(models.GroupMembership)
        .filter(
            models.GroupMembership.group_id == group_id,
            models.GroupMembership.patient_id == payload.patient_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Patient is already a group member")
    member_count = (
        db.query(models.GroupMembership)
        .filter(models.GroupMembership.group_id == group_id)
        .count()
    )
    if member_count >= group.max_members:
        raise HTTPException(status_code=409, detail="Group is at maximum capacity")
    membership = models.GroupMembership(group_id=group_id, patient_id=payload.patient_id)
    db.add(membership)
    db.commit()
    db.refresh(membership)
    return membership


@router.delete("/{group_id}/members/{patient_id}")
def remove_member(
    group_id: int,
    patient_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(admin_only),
):
    get_owned_group_or_404(group_id, current_user, db)
    membership = (
        db.query(models.GroupMembership)
        .filter(
            models.GroupMembership.group_id == group_id,
            models.GroupMembership.patient_id == patient_id,
        )
        .first()
    )
    if membership is None:
        raise HTTPException(status_code=404, detail="Group membership not found")
    db.delete(membership)
    db.commit()
    return {"deleted": True}


@router.delete("/{group_id}")
def delete_group(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(admin_only),
):
    group = get_owned_group_or_404(group_id, current_user, db)
    if db.query(models.GroupMembership).filter(models.GroupMembership.group_id == group_id).first():
        raise HTTPException(status_code=409, detail="Remove group members before deleting the group")
    db.delete(group)
    db.commit()
    return {"deleted": True}
