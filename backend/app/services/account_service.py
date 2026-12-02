"""Transactional account/profile management shared by auth and admin routes."""

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models, schemas
from ..core.security import hash_password


def account_is_linked(user: models.User, db: Session) -> bool:
    if user.role == models.UserRole.ADMIN:
        return user.therapist_id is None and user.patient_id is None
    if user.role == models.UserRole.THERAPIST:
        return user.therapist_id is not None and db.get(models.Therapist, user.therapist_id) is not None
    if user.role == models.UserRole.PATIENT:
        return user.patient_id is not None and db.get(models.Patient, user.patient_id) is not None
    return False


def create_account(payload: schemas.UserAdminCreate, db: Session) -> models.User:
    if db.query(models.User).filter(models.User.email == payload.email).first():
        raise HTTPException(status_code=409, detail="Email is already registered")

    therapist_id = None
    patient_id = None

    try:
        if payload.role == models.UserRole.THERAPIST:
            if payload.therapist is None:
                raise HTTPException(status_code=422, detail="Therapist details are required")
            if db.query(models.Therapist).filter(models.Therapist.email == payload.email).first():
                raise HTTPException(status_code=409, detail="A therapist profile already uses this email")
            profile = models.Therapist(
                full_name=payload.full_name,
                email=payload.email,
                **payload.therapist.model_dump(),
            )
            db.add(profile)
            db.flush()
            therapist_id = profile.id

        elif payload.role == models.UserRole.PATIENT:
            if payload.patient is None:
                raise HTTPException(status_code=422, detail="Patient details are required")
            if db.query(models.Patient).filter(models.Patient.email == payload.email).first():
                raise HTTPException(status_code=409, detail="A patient profile already uses this email")
            profile = models.Patient(
                full_name=payload.full_name,
                email=payload.email,
                **payload.patient.model_dump(),
            )
            db.add(profile)
            db.flush()
            patient_id = profile.id

        elif payload.patient is not None or payload.therapist is not None:
            raise HTTPException(status_code=422, detail="Admin accounts cannot have clinical profile data")

        user = models.User(
            email=payload.email,
            full_name=payload.full_name,
            hashed_password=hash_password(payload.password),
            role=payload.role,
            therapist_id=therapist_id,
            patient_id=patient_id,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Account or profile already exists") from exc


def update_account(
    user: models.User, payload: schemas.UserAdminUpdate, db: Session
) -> models.User:
    values = payload.model_dump(exclude_unset=True)
    new_email = values.get("email")
    if new_email and new_email != user.email:
        existing = db.query(models.User).filter(models.User.email == new_email).first()
        if existing:
            raise HTTPException(status_code=409, detail="Email is already registered")

    try:
        if payload.email is not None:
            user.email = payload.email
        if payload.full_name is not None:
            user.full_name = payload.full_name
        if payload.password is not None:
            user.hashed_password = hash_password(payload.password)

        if user.role == models.UserRole.THERAPIST:
            profile = db.get(models.Therapist, user.therapist_id)
            if profile is None:
                raise HTTPException(status_code=409, detail="Therapist account is not linked")
            if payload.email is not None:
                profile.email = payload.email
            if payload.full_name is not None:
                profile.full_name = payload.full_name
            if payload.therapist is not None:
                for field, value in payload.therapist.model_dump().items():
                    setattr(profile, field, value)
        elif user.role == models.UserRole.PATIENT:
            profile = db.get(models.Patient, user.patient_id)
            if profile is None:
                raise HTTPException(status_code=409, detail="Patient account is not linked")
            if payload.email is not None:
                profile.email = payload.email
            if payload.full_name is not None:
                profile.full_name = payload.full_name
            if payload.patient is not None:
                for field, value in payload.patient.model_dump().items():
                    setattr(profile, field, value)

        db.commit()
        db.refresh(user)
        return user
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email is already in use") from exc


def delete_account(user: models.User, db: Session) -> None:
    profile = None
    if user.role == models.UserRole.THERAPIST and user.therapist_id is not None:
        profile = db.get(models.Therapist, user.therapist_id)
        linked = any(
            (
                db.query(models.Patient).filter(models.Patient.therapist_id == user.therapist_id).first(),
                db.query(models.Appointment).filter(models.Appointment.therapist_id == user.therapist_id).first(),
                db.query(models.TherapyGroup).filter(models.TherapyGroup.therapist_id == user.therapist_id).first(),
                db.query(models.MatchRecord).filter(models.MatchRecord.therapist_id == user.therapist_id).first(),
            )
        )
        if linked:
            raise HTTPException(
                status_code=409,
                detail="Therapist has linked clinical data; reassign it before deleting the account",
            )
    elif user.role == models.UserRole.PATIENT and user.patient_id is not None:
        profile = db.get(models.Patient, user.patient_id)
        linked = any(
            (
                db.query(models.Appointment).filter(models.Appointment.patient_id == user.patient_id).first(),
                db.query(models.SessionNote).filter(models.SessionNote.patient_id == user.patient_id).first(),
                db.query(models.MoodLog).filter(models.MoodLog.patient_id == user.patient_id).first(),
                db.query(models.ExerciseAssignment).filter(models.ExerciseAssignment.patient_id == user.patient_id).first(),
                db.query(models.GroupMembership).filter(models.GroupMembership.patient_id == user.patient_id).first(),
                db.query(models.ConsentRecord).filter(models.ConsentRecord.patient_id == user.patient_id).first(),
                db.query(models.BillingRecord).filter(models.BillingRecord.patient_id == user.patient_id).first(),
            )
        )
        if linked:
            raise HTTPException(
                status_code=409,
                detail="Patient has linked clinical data; remove it safely before deleting the account",
            )

    db.delete(user)
    if profile is not None:
        db.delete(profile)
    db.commit()
