"""Admin-only preview, commit, and audit endpoints for cohort formation."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..algorithms.cohort_formation import form_cohorts
from ..database import get_db
from ..deps import require_roles


router = APIRouter(prefix="/cohort-formation", tags=["cohort-formation"])
admin_only = require_roles(models.UserRole.ADMIN)


def _store_audit_run(
    db: Session,
    outcome: dict,
    current_user: models.User,
    run_type: str,
    status: str,
) -> models.CohortFormationRun:
    run = models.CohortFormationRun(
        run_type=run_type,
        algorithm_version=outcome["algorithm_version"],
        parameters=json.dumps(outcome["parameters"], sort_keys=True),
        created_by_user_id=current_user.id,
        overall_quality_score=outcome["overall_quality_score"],
        status=status,
        summary=json.dumps(
            {
                **outcome["summary"],
                "unmatched": outcome["unmatched"],
                "existing_group_actions": outcome["existing_group_actions"],
            },
            sort_keys=True,
        ),
    )
    db.add(run)
    db.flush()
    for proposal in outcome["proposals"]:
        row = models.CohortProposal(
            run_id=run.id,
            proposed_group_name=proposal["proposed_group_name"],
            diagnosis_focus=proposal["diagnosis_focus"],
            minimum_severity=proposal["minimum_severity"],
            maximum_severity=proposal["maximum_severity"],
            selected_weekly_slot=proposal["selected_weekly_slot"],
            proposed_therapist_id=proposal["proposed_therapist_id"],
            target_group_id=proposal.get("target_group_id"),
            capacity=proposal["capacity"],
            quality_score=proposal["quality_score"],
            score_breakdown=json.dumps(
                {
                    "component_summary": proposal["component_summary"],
                    "pairwise_breakdowns": proposal["pairwise_breakdowns"],
                    "common_availability": proposal["common_availability"],
                    "proposed_therapist_name": proposal["proposed_therapist_name"],
                },
                sort_keys=True,
            ),
            explanation=proposal["explanation"],
            final_action=proposal["final_action"],
        )
        db.add(row)
        db.flush()
        proposal["proposal_id"] = row.id
        proposal["_audit_row"] = row
        for member in proposal["members"]:
            db.add(
                models.CohortProposalMember(
                    proposal_id=row.id,
                    patient_id=member["patient_id"],
                    compatibility_contribution=member["compatibility_contribution"],
                    inclusion_explanation=member["inclusion_explanation"],
                )
            )
    return run


def _public_outcome(outcome: dict, run: models.CohortFormationRun) -> dict:
    proposals = []
    for proposal in outcome["proposals"]:
        proposals.append({key: value for key, value in proposal.items() if not key.startswith("_")})
    return {
        **outcome,
        "run_id": run.id,
        "run_type": run.run_type,
        "status": run.status,
        "proposals": proposals,
    }


def _proposal_fingerprint(proposal: dict) -> tuple:
    return (
        tuple(sorted(member["patient_id"] for member in proposal["members"])),
        proposal["diagnosis_focus"],
        proposal["selected_weekly_slot"],
        proposal["proposed_therapist_id"],
        proposal.get("target_group_id"),
    )


def _stored_proposal_fingerprint(proposal: models.CohortProposal) -> tuple:
    return (
        tuple(sorted(member.patient_id for member in proposal.members)),
        proposal.diagnosis_focus.value,
        proposal.selected_weekly_slot,
        proposal.proposed_therapist_id,
        proposal.target_group_id,
    )


@router.post("/preview", response_model=schemas.CohortFormationResponse)
def preview_cohorts(
    parameters: schemas.CohortFormationParameters,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(admin_only),
):
    outcome = form_cohorts(db, parameters.model_dump())
    try:
        run = _store_audit_run(db, outcome, current_user, "PREVIEW", "PREVIEWED")
        db.commit()
        return _public_outcome(outcome, run)
    except Exception:
        db.rollback()
        raise


@router.post("/run", response_model=schemas.CohortFormationResponse)
def run_cohort_formation(
    request: schemas.CohortRunRequest,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(admin_only),
):
    preview = db.get(models.CohortFormationRun, request.preview_run_id)
    if preview is None or preview.run_type != "PREVIEW":
        raise HTTPException(status_code=404, detail="Cohort preview run not found")
    selected_rows = (
        db.query(models.CohortProposal)
        .filter(
            models.CohortProposal.run_id == preview.id,
            models.CohortProposal.id.in_(request.proposal_ids),
        )
        .order_by(models.CohortProposal.id)
        .all()
    )
    if len(selected_rows) != len(set(request.proposal_ids)):
        raise HTTPException(status_code=422, detail="One or more selected proposals do not belong to this preview")
    if any(row.final_action not in {"CREATE_NEW", "ADD_TO_EXISTING"} or row.proposed_therapist_id is None for row in selected_rows):
        raise HTTPException(status_code=409, detail="Only assigned create-group or add-to-group proposals can be committed")

    parameters = json.loads(preview.parameters)
    fresh = form_cohorts(db, parameters)
    fresh_by_fingerprint = {_proposal_fingerprint(proposal): proposal for proposal in fresh["proposals"]}
    chosen = []
    for stored in selected_rows:
        current = fresh_by_fingerprint.get(_stored_proposal_fingerprint(stored))
        if current is None or current["final_action"] not in {"CREATE_NEW", "ADD_TO_EXISTING"}:
            raise HTTPException(
                status_code=409,
                detail="The selected proposal is stale; create a new preview before committing",
            )
        chosen.append(current)

    committed_outcome = {
        **fresh,
        "proposals": chosen,
        "overall_quality_score": round(
            sum(proposal["quality_score"] for proposal in chosen) / len(chosen), 4
        ),
        "summary": {
            **fresh["summary"],
            "proposed_cohorts": len(chosen),
            "committable_cohorts": len(chosen),
            "committed_cohorts": len(chosen),
        },
    }
    try:
        run = _store_audit_run(db, committed_outcome, current_user, "COMMITTED", "COMMITTED")
        for proposal in chosen:
            if proposal["final_action"] == "ADD_TO_EXISTING":
                group = db.get(models.TherapyGroup, proposal["target_group_id"])
                if group is None:
                    raise HTTPException(status_code=409, detail="Target group no longer exists")
                proposal["_audit_row"].created_group_id = group.id
                proposal["_audit_row"].final_action = "ADDED"
                proposal["final_action"] = "ADDED"
            else:
                group = models.TherapyGroup(
                    name=proposal["proposed_group_name"],
                    diagnosis_focus=proposal["diagnosis_focus"],
                    therapist_id=proposal["proposed_therapist_id"],
                    weekly_slot=proposal["selected_weekly_slot"],
                    max_members=proposal["capacity"],
                )
                db.add(group)
                db.flush()
                proposal["_audit_row"].created_group_id = group.id
                proposal["_audit_row"].final_action = "CREATED"
                proposal["final_action"] = "CREATED"
            for member in proposal["members"]:
                db.add(
                    models.GroupMembership(
                        group_id=group.id,
                        patient_id=member["patient_id"],
                    )
                )
        db.commit()
        return _public_outcome(committed_outcome, run)
    except Exception:
        db.rollback()
        raise


def _run_list_item(run: models.CohortFormationRun) -> dict:
    return {
        "id": run.id,
        "run_type": run.run_type,
        "algorithm_version": run.algorithm_version,
        "created_by_user_id": run.created_by_user_id,
        "created_at": run.created_at,
        "overall_quality_score": run.overall_quality_score,
        "status": run.status,
        "summary": json.loads(run.summary),
    }


@router.get("/runs", response_model=list[schemas.CohortRunListItem])
def list_runs(
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    return [
        _run_list_item(run)
        for run in db.query(models.CohortFormationRun)
        .order_by(models.CohortFormationRun.id.desc())
        .all()
    ]


@router.get("/runs/{run_id}", response_model=schemas.CohortFormationResponse)
def get_run(
    run_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    run = db.get(models.CohortFormationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Cohort formation run not found")
    summary = json.loads(run.summary)
    proposals = []
    for row in sorted(run.proposals, key=lambda proposal: proposal.id):
        scores = json.loads(row.score_breakdown)
        proposals.append(
            {
                "proposal_id": row.id,
                "proposed_group_name": row.proposed_group_name,
                "diagnosis_focus": row.diagnosis_focus.value,
                "minimum_severity": row.minimum_severity.value,
                "maximum_severity": row.maximum_severity.value,
                "selected_weekly_slot": row.selected_weekly_slot,
                "common_availability": scores["common_availability"],
                "proposed_therapist_id": row.proposed_therapist_id,
                "target_group_id": row.target_group_id,
                "proposed_therapist_name": scores["proposed_therapist_name"],
                "capacity": row.capacity,
                "quality_score": row.quality_score,
                "component_summary": scores["component_summary"],
                "pairwise_breakdowns": scores["pairwise_breakdowns"],
                "explanation": row.explanation,
                "final_action": row.final_action,
                "members": [
                    {
                        "patient_id": member.patient_id,
                        "patient_name": member.patient.full_name if hasattr(member, "patient") and member.patient else f"Patient #{member.patient_id}",
                        "compatibility_contribution": member.compatibility_contribution,
                        "inclusion_explanation": member.inclusion_explanation or "Included in proposal",
                    }
                    for member in row.members
                ],
            }
        )
    return {
        "run_id": run.id,
        "run_type": run.run_type,
        "algorithm_version": run.algorithm_version,
        "status": run.status,
        "parameters": json.loads(run.parameters),
        "overall_quality_score": run.overall_quality_score,
        "proposals": proposals,
        "unmatched": summary.get("unmatched", []),
        "existing_group_actions": summary.get("existing_group_actions", []),
        "summary": {key: value for key, value in summary.items() if key not in {"unmatched", "existing_group_actions"}},
    }
