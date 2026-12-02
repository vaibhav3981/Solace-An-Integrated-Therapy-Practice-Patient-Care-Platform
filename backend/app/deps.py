"""
FastAPI dependencies for authentication and role-based access control.

get_current_user: validates the JWT and loads the User row.
require_roles(...): a dependency factory -- use as
    Depends(require_roles(models.UserRole.ADMIN))
to restrict a route to specific roles.

Ownership (e.g. "a therapist may only see their own patients") is NOT
handled here -- that's inherently per-resource, so it's enforced inside
each router, using current_user.therapist_id / current_user.patient_id.
"""

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy.orm import Session

from . import models
from .core.security import decode_access_token
from .database import get_db

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> models.User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token)
        user_id = payload.get("sub")
        if user_id is None:
            raise credentials_exception
        user_id = int(user_id)
    except (JWTError, TypeError, ValueError):
        raise credentials_exception

    user = db.query(models.User).filter(models.User.id == user_id).first()
    if user is None:
        raise credentials_exception
    if user.role == models.UserRole.THERAPIST:
        if user.therapist_id is None or db.get(models.Therapist, user.therapist_id) is None:
            raise credentials_exception
    if user.role == models.UserRole.PATIENT:
        if user.patient_id is None or db.get(models.Patient, user.patient_id) is None:
            raise credentials_exception
    return user


def require_roles(*roles: "models.UserRole"):
    def dependency(current_user: models.User = Depends(get_current_user)) -> models.User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires one of these roles: {[r.value for r in roles]}",
            )
        return current_user

    return dependency


def get_patient_or_404(patient_id: int, db: Session) -> models.Patient:
    patient = db.get(models.Patient, patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient


def get_therapist_or_404(therapist_id: int, db: Session) -> models.Therapist:
    therapist = db.get(models.Therapist, therapist_id)
    if therapist is None:
        raise HTTPException(status_code=404, detail="Therapist not found")
    return therapist


def get_assigned_patient_or_404(
    patient_id: int, current_user: models.User, db: Session
) -> models.Patient:
    patient = get_patient_or_404(patient_id, db)
    if current_user.role == models.UserRole.ADMIN:
        return patient
    if (
        current_user.role == models.UserRole.THERAPIST
        and patient.therapist_id == current_user.therapist_id
    ):
        return patient
    raise HTTPException(status_code=404, detail="Patient not found")


def get_owned_appointment_or_404(
    appointment_id: int, current_user: models.User, db: Session
) -> models.Appointment:
    appointment = db.get(models.Appointment, appointment_id)
    if appointment is None:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if current_user.role == models.UserRole.ADMIN:
        return appointment
    if (
        current_user.role == models.UserRole.THERAPIST
        and appointment.therapist_id == current_user.therapist_id
    ):
        return appointment
    if (
        current_user.role == models.UserRole.PATIENT
        and appointment.patient_id == current_user.patient_id
    ):
        return appointment
    raise HTTPException(status_code=404, detail="Appointment not found")


def get_owned_group_or_404(
    group_id: int, current_user: models.User, db: Session
) -> models.TherapyGroup:
    group = db.get(models.TherapyGroup, group_id)
    if group is None:
        raise HTTPException(status_code=404, detail="Group not found")
    if current_user.role == models.UserRole.ADMIN:
        return group
    if (
        current_user.role == models.UserRole.THERAPIST
        and group.therapist_id == current_user.therapist_id
    ):
        return group
    raise HTTPException(status_code=404, detail="Group not found")


def get_owned_assignment_or_404(
    assignment_id: int, current_user: models.User, db: Session
) -> models.ExerciseAssignment:
    assignment = db.get(models.ExerciseAssignment, assignment_id)
    if assignment is None:
        raise HTTPException(status_code=404, detail="Assignment not found")
    if current_user.role == models.UserRole.ADMIN:
        return assignment
    if current_user.role == models.UserRole.PATIENT:
        if assignment.patient_id == current_user.patient_id:
            return assignment
    elif current_user.role == models.UserRole.THERAPIST:
        patient = db.get(models.Patient, assignment.patient_id)
        if patient and patient.therapist_id == current_user.therapist_id:
            return assignment
    raise HTTPException(status_code=404, detail="Assignment not found")
