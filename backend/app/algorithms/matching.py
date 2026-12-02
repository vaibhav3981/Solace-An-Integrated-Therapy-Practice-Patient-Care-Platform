"""Capacitated patient-to-therapist matching."""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from .. import models


@dataclass(frozen=True)
class MatchResult:
    patient_id: int
    therapist_id: int
    score: float
    reasoning: str


def _csv_values(value: str | None) -> set[str]:
    if not value:
        return set()
    return {item.strip().upper() for item in value.split(",") if item.strip()}


def _score(patient: models.Patient, therapist: models.Therapist) -> tuple[float, str]:
    specialties = _csv_values(therapist.specialties)
    approaches = _csv_values(therapist.approaches)

    diagnosis = patient.primary_diagnosis.value.upper()
    preferred_approach = (
        patient.preferred_approach.value.upper() if patient.preferred_approach else None
    )

    specialty_match = diagnosis in specialties
    approach_match = preferred_approach in approaches if preferred_approach else False

    # Clinical specialty carries the most weight. A missing approach preference is
    # neutral rather than a penalty, so those patients can still be matched fairly.
    score = 0.65 if specialty_match else 0.15
    if preferred_approach:
        score += 0.35 if approach_match else 0.0
    else:
        score += 0.175

    reasons = [
        "diagnosis specialty match" if specialty_match else "general specialty fit",
        (
            "preferred approach match"
            if approach_match
            else "no preferred approach specified"
            if preferred_approach is None
            else "alternative therapeutic approach"
        ),
    ]
    return round(score, 3), ", ".join(reasons)


def run_matching(db: Session) -> list[MatchResult]:
    """Return stable, capacity-aware matches for currently unassigned patients."""
    patients = (
        db.query(models.Patient)
        .filter(models.Patient.therapist_id.is_(None))
        .order_by(models.Patient.id)
        .all()
    )
    therapists = db.query(models.Therapist).order_by(models.Therapist.id).all()

    if not patients or not therapists:
        return []

    existing_counts = {
        therapist.id: db.query(models.Patient)
        .filter(models.Patient.therapist_id == therapist.id)
        .count()
        for therapist in therapists
    }
    capacities = {
        therapist.id: max(0, therapist.max_caseload - existing_counts[therapist.id])
        for therapist in therapists
    }

    scores = {
        (patient.id, therapist.id): _score(patient, therapist)
        for patient in patients
        for therapist in therapists
        if capacities[therapist.id] > 0
    }
    preferences = {
        patient.id: sorted(
            (therapist.id for therapist in therapists if capacities[therapist.id] > 0),
            key=lambda therapist_id: (-scores[(patient.id, therapist_id)][0], therapist_id),
        )
        for patient in patients
    }

    patient_by_id = {patient.id: patient for patient in patients}
    next_choice = {patient.id: 0 for patient in patients}
    accepted: dict[int, list[int]] = {therapist.id: [] for therapist in therapists}
    unmatched = [patient.id for patient in patients]

    # Patient-proposing deferred acceptance with therapist capacity. Therapists
    # retain their highest-scoring proposals, producing deterministic matches.
    while unmatched:
        patient_id = unmatched.pop(0)
        choices = preferences[patient_id]
        choice_index = next_choice[patient_id]
        if choice_index >= len(choices):
            continue

        therapist_id = choices[choice_index]
        next_choice[patient_id] += 1
        candidates = accepted[therapist_id] + [patient_id]
        candidates.sort(
            key=lambda candidate_id: (
                -scores[(candidate_id, therapist_id)][0],
                candidate_id,
            )
        )
        accepted[therapist_id] = candidates[: capacities[therapist_id]]

        for rejected_id in candidates[capacities[therapist_id] :]:
            if next_choice[rejected_id] < len(preferences[rejected_id]):
                unmatched.append(rejected_id)

    results = []
    for therapist_id, patient_ids in accepted.items():
        for patient_id in patient_ids:
            score, reasoning = scores[(patient_id, therapist_id)]
            results.append(
                MatchResult(
                    patient_id=patient_by_id[patient_id].id,
                    therapist_id=therapist_id,
                    score=score,
                    reasoning=reasoning,
                )
            )

    return sorted(results, key=lambda result: result.patient_id)
