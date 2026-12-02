from typing import List

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import models, schemas
from ..algorithms import matching as matching_algorithm
from ..database import get_db
from ..deps import require_roles

router = APIRouter(prefix="/matching", tags=["matching"])
admin_only = require_roles(models.UserRole.ADMIN)


@router.post("/run", response_model=schemas.RunMatchingResponse)
def run_matching(
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    """Match unassigned patients and persist the decisions."""
    results = matching_algorithm.run_matching(db)

    records = []
    for result in results:
        patient = db.get(models.Patient, result.patient_id)
        if patient is None:
            continue

        patient.therapist_id = result.therapist_id
        record = models.MatchRecord(
            patient_id=result.patient_id,
            therapist_id=result.therapist_id,
            score=result.score,
            reasoning=result.reasoning,
        )
        db.add(record)
        records.append(record)

    db.commit()
    for record in records:
        db.refresh(record)

    return schemas.RunMatchingResponse(matches_made=len(records), records=records)


@router.get("/records", response_model=List[schemas.MatchRecordOut])
def list_match_records(
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    return (
        db.query(models.MatchRecord)
        .order_by(models.MatchRecord.matched_at.desc())
        .all()
    )
