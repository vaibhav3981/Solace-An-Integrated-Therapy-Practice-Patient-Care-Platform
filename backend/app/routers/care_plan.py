"""Clinician review workflow for adaptive exercise recommendations."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models, schemas
from ..algorithms.adaptive_care_plan import rank_exercises
from ..database import get_db
from ..deps import get_assigned_patient_or_404, require_roles


router = APIRouter(prefix="/care-plan", tags=["adaptive-care-plan"])
clinical_roles = require_roles(models.UserRole.ADMIN, models.UserRole.THERAPIST)


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _owned_recommendation(
    recommendation_id: int,
    current_user: models.User,
    db: Session,
) -> models.CarePlanRecommendation:
    recommendation = db.get(models.CarePlanRecommendation, recommendation_id)
    if recommendation is None:
        raise HTTPException(status_code=404, detail="Care-plan recommendation not found")
    get_assigned_patient_or_404(recommendation.patient_id, current_user, db)
    return recommendation


def _recommendation_out(row: models.CarePlanRecommendation) -> dict:
    evidence = row.evidence
    return {
        "recommendation_id": row.id,
        "run_id": row.run_id,
        "patient_id": row.patient_id,
        "exercise_id": row.exercise_id,
        "exercise_title": row.exercise.title,
        "rank": row.rank,
        "final_score": row.final_score,
        "confidence": row.confidence.value,
        "components": json.loads(row.component_scores),
        "evidence": {
            "same_exercise_trials": evidence.same_exercise_trials,
            "same_approach_trials": evidence.same_approach_trials,
            "average_helpfulness": evidence.average_helpfulness,
            "average_mood_change": evidence.average_mood_change,
            "completion_rate": evidence.completion_rate,
            "difficulty_history": json.loads(evidence.difficulty_history),
            "last_assigned_at": evidence.last_assigned_at,
            "feedback_completeness": evidence.feedback_completeness,
            "cold_start": evidence.cold_start,
            "used_global_fallback": evidence.used_global_fallback,
        },
        "reason": row.explanation,
        "status": row.status.value,
        "approved_by_user_id": row.approved_by_user_id,
        "approved_at": row.approved_at,
        "rejected_by_user_id": row.rejected_by_user_id,
        "rejected_at": row.rejected_at,
        "rejection_reason": row.rejection_reason,
        "linked_assignment_id": row.linked_assignment_id,
        "created_at": row.created_at,
    }


@router.get(
    "/patients/{patient_id}/approach-options",
    response_model=schemas.CarePlanApproachOptionsOut,
)
def get_approach_options(
    patient_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    patient = get_assigned_patient_or_404(patient_id, current_user, db)
    therapist = db.get(models.Therapist, patient.therapist_id) if patient.therapist_id else None
    valid = {approach.value for approach in models.TherapyApproach}
    available = sorted(
        {
            part.strip().upper()
            for part in (therapist.approaches if therapist else "").split(",")
            if part.strip().upper() in valid
        }
    )
    targets = sorted(
        {
            part.strip().upper()
            for part in (patient.target_approaches or "").split(",")
            if part.strip().upper() in valid
        }
    )
    return {
        "patient_id": patient.id,
        "preferred_approach": patient.preferred_approach,
        "target_approaches": targets,
        "available_approaches": available,
        "assigned_therapist_id": patient.therapist_id,
    }


@router.post(
    "/patients/{patient_id}/recommendations/preview",
    response_model=schemas.CarePlanRunOut,
)
def preview_recommendations(
    patient_id: int,
    payload: schemas.CarePlanRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    patient = get_assigned_patient_or_404(patient_id, current_user, db)
    return {"run_id": None, **rank_exercises(db, patient, top_n=payload.top_n)}


@router.post(
    "/patients/{patient_id}/recommendations/generate",
    response_model=schemas.CarePlanRunOut,
    status_code=201,
)
def generate_recommendations(
    patient_id: int,
    payload: schemas.CarePlanRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    patient = get_assigned_patient_or_404(patient_id, current_user, db)
    result = rank_exercises(db, patient, top_n=payload.top_n)
    try:
        run = models.CarePlanRecommendationRun(
            patient_id=patient.id,
            generated_by_user_id=current_user.id,
            algorithm_version=result["algorithm_version"],
            configuration=json.dumps(result["configuration"], sort_keys=True),
            generated_at=result["generated_at"],
            status="GENERATED",
            total_candidates_considered=result["candidates_considered"],
            total_candidates_excluded=result["candidates_excluded"],
            summary=json.dumps(
                {
                    "excluded": result["excluded"],
                    "history_summary": result["history_summary"],
                },
                sort_keys=True,
                default=str,
            ),
        )
        db.add(run)
        db.flush()
        for candidate in result["recommendations"]:
            recommendation = models.CarePlanRecommendation(
                run_id=run.id,
                patient_id=patient.id,
                exercise_id=candidate["exercise_id"],
                rank=candidate["rank"],
                final_score=candidate["final_score"],
                confidence=candidate["confidence"],
                component_scores=json.dumps(candidate["components"], sort_keys=True),
                explanation=candidate["reason"],
                status=models.CarePlanRecommendationStatus.PROPOSED,
            )
            db.add(recommendation)
            db.flush()
            evidence = candidate["evidence"]
            db.add(
                models.CarePlanRecommendationEvidence(
                    recommendation_id=recommendation.id,
                    same_exercise_trials=evidence["same_exercise_trials"],
                    same_approach_trials=evidence["same_approach_trials"],
                    average_helpfulness=evidence["average_helpfulness"],
                    average_mood_change=evidence["average_mood_change"],
                    completion_rate=evidence["completion_rate"],
                    difficulty_history=json.dumps(evidence["difficulty_history"], sort_keys=True),
                    last_assigned_at=evidence["last_assigned_at"],
                    feedback_completeness=evidence["feedback_completeness"],
                    cold_start=evidence["cold_start"],
                    used_global_fallback=evidence["used_global_fallback"],
                )
            )
            candidate["recommendation_id"] = recommendation.id
        db.commit()
        result["run_id"] = run.id
        result["status"] = "GENERATED"
        return result
    except Exception:
        db.rollback()
        raise


@router.get(
    "/patients/{patient_id}/recommendations",
    response_model=list[schemas.CarePlanRecommendationDetail],
)
def list_recommendations(
    patient_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    get_assigned_patient_or_404(patient_id, current_user, db)
    rows = (
        db.query(models.CarePlanRecommendation)
        .filter(models.CarePlanRecommendation.patient_id == patient_id)
        .order_by(models.CarePlanRecommendation.created_at.desc(), models.CarePlanRecommendation.rank)
        .all()
    )
    return [_recommendation_out(row) for row in rows]


@router.get(
    "/recommendations/{recommendation_id}",
    response_model=schemas.CarePlanRecommendationDetail,
)
def get_recommendation(
    recommendation_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    return _recommendation_out(_owned_recommendation(recommendation_id, current_user, db))


@router.post(
    "/recommendations/{recommendation_id}/approve",
    response_model=schemas.CarePlanRecommendationDetail,
)
def approve_recommendation(
    recommendation_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    row = _owned_recommendation(recommendation_id, current_user, db)
    if row.status == models.CarePlanRecommendationStatus.APPROVED:
        return _recommendation_out(row)
    if row.status != models.CarePlanRecommendationStatus.PROPOSED:
        raise HTTPException(status_code=409, detail="Only proposed recommendations can be approved")
    row.status = models.CarePlanRecommendationStatus.APPROVED
    row.approved_by_user_id = current_user.id
    row.approved_at = utc_now()
    db.commit()
    db.refresh(row)
    return _recommendation_out(row)


@router.post(
    "/recommendations/{recommendation_id}/reject",
    response_model=schemas.CarePlanRecommendationDetail,
)
def reject_recommendation(
    recommendation_id: int,
    payload: schemas.CarePlanRejectRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    row = _owned_recommendation(recommendation_id, current_user, db)
    if row.status not in {
        models.CarePlanRecommendationStatus.PROPOSED,
        models.CarePlanRecommendationStatus.APPROVED,
    }:
        raise HTTPException(status_code=409, detail="This recommendation can no longer be rejected")
    row.status = models.CarePlanRecommendationStatus.REJECTED
    row.rejected_by_user_id = current_user.id
    row.rejected_at = utc_now()
    row.rejection_reason = payload.reason.strip()
    row.approved_by_user_id = None
    row.approved_at = None
    db.commit()
    db.refresh(row)
    return _recommendation_out(row)


@router.post(
    "/recommendations/{recommendation_id}/assign",
    response_model=schemas.ExerciseAssignmentOut,
    status_code=201,
)
def assign_recommendation(
    recommendation_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_roles),
):
    row = _owned_recommendation(recommendation_id, current_user, db)
    if row.linked_assignment_id is not None:
        assignment = db.get(models.ExerciseAssignment, row.linked_assignment_id)
        if assignment is not None:
            return assignment
    if row.status != models.CarePlanRecommendationStatus.APPROVED:
        raise HTTPException(status_code=409, detail="Recommendation must be approved before assignment")
    existing = (
        db.query(models.ExerciseAssignment)
        .filter(
            models.ExerciseAssignment.patient_id == row.patient_id,
            models.ExerciseAssignment.exercise_id == row.exercise_id,
            models.ExerciseAssignment.status.in_(
                [models.ExerciseAssignmentStatus.ASSIGNED, models.ExerciseAssignmentStatus.STARTED]
            ),
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="This exercise already has an active assignment")
    try:
        assignment = models.ExerciseAssignment(
            patient_id=row.patient_id,
            exercise_id=row.exercise_id,
            selection_reason=row.explanation,
            recommendation_id=row.id,
            status=models.ExerciseAssignmentStatus.ASSIGNED,
        )
        db.add(assignment)
        db.flush()
        row.linked_assignment_id = assignment.id
        row.status = models.CarePlanRecommendationStatus.ASSIGNED
        db.commit()
        db.refresh(assignment)
        return assignment
    except IntegrityError:
        db.rollback()
        # A concurrent request may have won the unique recommendation link.
        # Return that assignment to keep this endpoint idempotent.
        existing = (
            db.query(models.ExerciseAssignment)
            .filter(models.ExerciseAssignment.recommendation_id == recommendation_id)
            .first()
        )
        if existing is not None:
            return existing
        active = (
            db.query(models.ExerciseAssignment)
            .filter(
                models.ExerciseAssignment.patient_id == row.patient_id,
                models.ExerciseAssignment.exercise_id == row.exercise_id,
                models.ExerciseAssignment.status.in_(
                    [models.ExerciseAssignmentStatus.ASSIGNED, models.ExerciseAssignmentStatus.STARTED]
                ),
            )
            .first()
        )
        if active is not None:
            raise HTTPException(status_code=409, detail="This exercise already has an active assignment")
        raise
    except Exception:
        db.rollback()
        raise
