from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import (
    get_assigned_patient_or_404,
    get_owned_assignment_or_404,
    require_roles,
)

router = APIRouter(prefix="/exercises", tags=["exercises"])
all_roles = require_roles(
    models.UserRole.ADMIN, models.UserRole.THERAPIST, models.UserRole.PATIENT
)
clinical_roles = require_roles(models.UserRole.ADMIN, models.UserRole.THERAPIST)
patient_only = require_roles(models.UserRole.PATIENT)


@router.post("/", response_model=schemas.ExerciseOut, status_code=201)
def create_exercise(
    payload: schemas.ExerciseCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(clinical_roles),
):
    exercise = models.Exercise(**payload.model_dump())
    db.add(exercise)
    db.commit()
    db.refresh(exercise)
    return exercise


@router.get("/", response_model=List[schemas.ExerciseOut])
def list_exercises(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(all_roles),
):
    query = db.query(models.Exercise)
    if current_user.role == models.UserRole.PATIENT:
        query = query.join(models.ExerciseAssignment).filter(
            models.ExerciseAssignment.patient_id == current_user.patient_id
        )
    return query.order_by(models.Exercise.id).distinct().all()


@router.get("/assignments", response_model=List[schemas.ExerciseAssignmentOut])
def list_assignments(
    patient_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(all_roles),
):
    query = db.query(models.ExerciseAssignment)
    if current_user.role == models.UserRole.PATIENT:
        query = query.filter(models.ExerciseAssignment.patient_id == current_user.patient_id)
    elif current_user.role == models.UserRole.THERAPIST:
        query = query.join(models.Patient).filter(
            models.Patient.therapist_id == current_user.therapist_id
        )
        if patient_id is not None:
            get_assigned_patient_or_404(patient_id, current_user, db)
            query = query.filter(models.ExerciseAssignment.patient_id == patient_id)
    elif patient_id is not None:
        get_assigned_patient_or_404(patient_id, current_user, db)
        query = query.filter(models.ExerciseAssignment.patient_id == patient_id)
    return query.order_by(models.ExerciseAssignment.assigned_at).all()


@router.post("/assignments", response_model=schemas.ExerciseAssignmentOut, status_code=201)
def create_assignment(
    payload: schemas.ExerciseAssignmentCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    get_assigned_patient_or_404(payload.patient_id, current_user, db)
    if db.get(models.Exercise, payload.exercise_id) is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    existing = (
        db.query(models.ExerciseAssignment)
        .filter(
            models.ExerciseAssignment.patient_id == payload.patient_id,
            models.ExerciseAssignment.exercise_id == payload.exercise_id,
            models.ExerciseAssignment.status.in_(
                [models.ExerciseAssignmentStatus.ASSIGNED, models.ExerciseAssignmentStatus.STARTED]
            ),
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Exercise is already assigned to this patient")
    assignment = models.ExerciseAssignment(
        **payload.model_dump(), status=models.ExerciseAssignmentStatus.ASSIGNED
    )
    try:
        db.add(assignment)
        db.commit()
        db.refresh(assignment)
        return assignment
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Exercise is already assigned to this patient")


@router.post(
    "/assignments/{assignment_id}/start",
    response_model=schemas.ExerciseAssignmentStartOut,
)
def start_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(patient_only),
):
    assignment = get_owned_assignment_or_404(assignment_id, current_user, db)
    if assignment.status == models.ExerciseAssignmentStatus.STARTED:
        return assignment
    if assignment.status != models.ExerciseAssignmentStatus.ASSIGNED:
        raise HTTPException(status_code=409, detail="Only assigned exercises can be started")
    assignment.status = models.ExerciseAssignmentStatus.STARTED
    assignment.started_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()
    db.refresh(assignment)
    return assignment


@router.post("/completions", response_model=schemas.ExerciseCompletionOut, status_code=201)
def log_completion(
    payload: schemas.ExerciseCompletionCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(patient_only),
):
    assignment = get_owned_assignment_or_404(payload.assignment_id, current_user, db)
    if assignment.status in {
        models.ExerciseAssignmentStatus.COMPLETED,
        models.ExerciseAssignmentStatus.SKIPPED,
        models.ExerciseAssignmentStatus.EXPIRED,
    } or assignment.latest_completion is not None:
        raise HTTPException(status_code=409, detail="Exercise feedback has already been submitted")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    completion = models.ExerciseCompletion(
        assignment_id=assignment.id,
        completed=payload.status == models.ExerciseAssignmentStatus.COMPLETED,
        helpfulness_rating=payload.helpfulness_rating,
        mood_before=payload.mood_before,
        mood_after=payload.mood_after,
        perceived_difficulty=payload.perceived_difficulty,
        feedback_note=payload.feedback_note,
        completed_at=now if payload.status == models.ExerciseAssignmentStatus.COMPLETED else None,
    )
    if payload.status == models.ExerciseAssignmentStatus.COMPLETED:
        assignment.status = models.ExerciseAssignmentStatus.COMPLETED
    else:
        assignment.status = models.ExerciseAssignmentStatus.SKIPPED
        assignment.skipped_at = now
        assignment.skip_reason = payload.skip_reason or payload.feedback_note
    try:
        db.add(completion)
        db.commit()
        db.refresh(completion)
        return completion
    except Exception:
        db.rollback()
        raise


@router.patch("/{exercise_id}", response_model=schemas.ExerciseOut)
def update_exercise(
    exercise_id: int,
    payload: schemas.ExerciseUpdate,
    db: Session = Depends(get_db),
    _: models.User = Depends(clinical_roles),
):
    exercise = db.get(models.Exercise, exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    updates = payload.model_dump(exclude_unset=True)
    minimum = updates.get("minimum_severity", exercise.minimum_severity)
    maximum = updates.get("maximum_severity", exercise.maximum_severity)
    severity_order = {
        models.Severity.MILD: 1,
        models.Severity.MODERATE: 2,
        models.Severity.SEVERE: 3,
    }
    if minimum and maximum and severity_order[minimum] > severity_order[maximum]:
        raise HTTPException(status_code=422, detail="Minimum severity cannot exceed maximum severity")
    for field, value in updates.items():
        setattr(exercise, field, value)
    db.commit()
    db.refresh(exercise)
    return exercise
