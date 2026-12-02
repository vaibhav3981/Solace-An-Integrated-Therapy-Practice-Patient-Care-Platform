import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..algorithms import intake_screening
from ..database import get_db
from ..deps import get_current_user, require_roles

router = APIRouter(prefix="/intake", tags=["intake"])
clinical_only = require_roles(models.UserRole.ADMIN, models.UserRole.THERAPIST)


def _assessment_out(
    assessment: models.IntakeAssessment, db: Session
) -> schemas.IntakeAssessmentOut:
    """Add parsed, read-only screening detail while preserving legacy fields."""
    result = schemas.IntakeAssessmentOut.model_validate(assessment)
    try:
        questionnaire_responses = schemas.IntakeResponses.model_validate(
            json.loads(assessment.raw_responses)
        )
    except (TypeError, ValueError):
        questionnaire_responses = None
    try:
        instrument_results = [
            schemas.IntakeInstrumentScore.model_validate(item)
            for item in json.loads(assessment.instrument_scores)
        ]
    except (TypeError, ValueError):
        instrument_results = []
    try:
        reasoning_details = json.loads(assessment.reasoning) if assessment.reasoning else None
        if not isinstance(reasoning_details, dict):
            reasoning_details = None
    except (TypeError, ValueError):
        reasoning_details = None
    reviewer = (
        db.get(models.User, assessment.reviewed_by_user_id)
        if assessment.reviewed_by_user_id
        else None
    )
    return result.model_copy(
        update={
            "questionnaire_responses": questionnaire_responses,
            "instrument_results": instrument_results,
            "reasoning_details": reasoning_details,
            "reviewed_by_name": reviewer.full_name if reviewer else None,
        }
    )


@router.post("/screen", response_model=schemas.IntakeResult)
def screen(payload: schemas.IntakeResponses, db: Session = Depends(get_db)):
    """
    Stateless preview: scores the submitted questionnaire and returns the
    suggested diagnosis/severity/approach without persisting anything. Used
    by the registration wizard so a prospective patient can see their result
    before creating an account. Public (no auth) since it runs pre-signup.
    """
    result = intake_screening.run_intake_screening(payload.model_dump(), db)
    return result


@router.get("/{patient_id}", response_model=schemas.IntakeAssessmentOut)
def get_assessment(
    patient_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_only),
):
    if current_user.role == models.UserRole.THERAPIST:
        patient = db.get(models.Patient, patient_id)
        if patient is None or patient.therapist_id != current_user.therapist_id:
            raise HTTPException(status_code=404, detail="Patient not found")

    assessment = (
        db.query(models.IntakeAssessment)
        .filter(models.IntakeAssessment.patient_id == patient_id)
        .order_by(models.IntakeAssessment.created_at.desc())
        .first()
    )
    if assessment is None:
        raise HTTPException(status_code=404, detail="No intake assessment on file")
    return _assessment_out(assessment, db)


@router.patch("/{patient_id}/review", response_model=schemas.IntakeAssessmentOut)
def review_assessment(
    patient_id: int,
    payload: schemas.IntakeReview,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(clinical_only),
):
    """
    Clinician confirms (submit with no fields set) or overrides the
    algorithm's suggestion. Either way, the Patient record is updated to the
    final values and the assessment is marked reviewed, closing the loop
    between "algorithm suggestion" and "clinician-confirmed record".
    """
    if current_user.role == models.UserRole.THERAPIST:
        patient = db.get(models.Patient, patient_id)
        if patient is None or patient.therapist_id != current_user.therapist_id:
            raise HTTPException(status_code=404, detail="Patient not found")

    assessment = (
        db.query(models.IntakeAssessment)
        .filter(models.IntakeAssessment.patient_id == patient_id)
        .order_by(models.IntakeAssessment.created_at.desc())
        .first()
    )
    if assessment is None:
        raise HTTPException(status_code=404, detail="No intake assessment on file")

    patient = db.get(models.Patient, patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="Patient not found")

    final_diagnosis = payload.primary_diagnosis or assessment.suggested_diagnosis
    final_severity = payload.severity or assessment.suggested_severity
    final_approach = (
        payload.preferred_approach
        if payload.preferred_approach is not None
        else assessment.suggested_approach
    )

    patient.primary_diagnosis = final_diagnosis
    patient.severity = final_severity
    patient.preferred_approach = final_approach

    assessment.reviewed = True
    assessment.reviewed_by_user_id = current_user.id
    assessment.reviewed_at = models.utc_now()

    db.commit()
    db.refresh(assessment)
    return _assessment_out(assessment, db)
