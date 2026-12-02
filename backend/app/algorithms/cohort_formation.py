"""Deterministic, explainable group-therapy cohort formation.

The compatibility matrix is a course-project configuration, not clinical
guidance. A production deployment would require review and ownership by the
practice's clinical-governance team.
"""

from __future__ import annotations

from collections import Counter
from itertools import combinations
from statistics import mean

from sqlalchemy.orm import Session

from .. import models
from ..utils.availability import availability_set_slots, parse_availability, slot_sort_key


ALGORITHM_VERSION = "cohort-graph-v1.0"
GROUP_CONSENT_TYPE = "group_therapy"
SEVERITY_ORDER = {
    models.Severity.MILD: 1,
    models.Severity.MODERATE: 2,
    models.Severity.SEVERE: 3,
}

# Course-project configuration: 1.0 is fully compatible, partial values are
# allowed only for the two explicitly configured cross-diagnosis combinations.
DIAGNOSIS_COMPATIBILITY = {
    models.DiagnosisCategory.ANXIETY: {
        models.DiagnosisCategory.ANXIETY: 1.0,
        models.DiagnosisCategory.OCD: 0.75,
        models.DiagnosisCategory.DEPRESSION: 0.65,
    },
    models.DiagnosisCategory.DEPRESSION: {
        models.DiagnosisCategory.DEPRESSION: 1.0,
        models.DiagnosisCategory.ANXIETY: 0.65,
    },
    models.DiagnosisCategory.OCD: {
        models.DiagnosisCategory.OCD: 1.0,
        models.DiagnosisCategory.ANXIETY: 0.75,
    },
    models.DiagnosisCategory.TRAUMA_PTSD: {
        models.DiagnosisCategory.TRAUMA_PTSD: 1.0,
    },
    models.DiagnosisCategory.BIPOLAR: {
        models.DiagnosisCategory.BIPOLAR: 1.0,
    },
    models.DiagnosisCategory.OTHER: {
        models.DiagnosisCategory.OTHER: 1.0,
    },
}
WEIGHTS = {
    "diagnosis": 0.45,
    "availability": 0.25,
    "severity": 0.20,
    "care_approach": 0.10,
}


def _csv_values(value: str | None) -> set[str]:
    return {item.strip().upper() for item in (value or "").split(",") if item.strip()}


def _latest_group_consent(patient: models.Patient) -> bool:
    matching = [
        record
        for record in patient.consent_records
        if record.consent_type.strip().lower() == GROUP_CONSENT_TYPE
    ]
    if not matching:
        return False
    latest = max(matching, key=lambda record: (record.granted_at, record.id))
    return bool(latest.granted)


def _existing_group_eligibility_reasons(patient: models.Patient) -> list[str]:
    reasons = []
    for membership in patient.group_memberships:
        group = membership.group
        compatibility = DIAGNOSIS_COMPATIBILITY.get(patient.primary_diagnosis, {}).get(
            group.diagnosis_focus, 0.0
        )
        if compatibility <= 0:
            reasons.append(f"Already assigned to incompatible group '{group.name}'")
        if len(group.memberships) >= group.max_members:
            reasons.append(f"Already assigned to full group '{group.name}'")
    return reasons


def _available_for_new_group(patient: models.Patient) -> set[str]:
    occupied = {
        membership.group.weekly_slot
        for membership in patient.group_memberships
        if membership.group.weekly_slot
    }
    return parse_availability(patient.weekly_availability) - occupied


def eligibility_reasons(patient: models.Patient) -> list[str]:
    reasons = []
    if not patient.is_active:
        reasons.append("Patient is inactive")
    if not patient.group_therapy_opt_in:
        reasons.append("Patient has not opted into group therapy")
    if not _latest_group_consent(patient):
        reasons.append("Missing valid group-therapy consent")
    if not patient.group_therapy_suitable:
        reasons.append("Clinically unsuitable or not yet marked suitable")
    try:
        if not parse_availability(patient.weekly_availability):
            reasons.append("No valid weekly availability")
        elif not _available_for_new_group(patient):
            reasons.append("Already assigned to a conflicting group at every available slot")
    except ValueError:
        reasons.append("Malformed weekly availability")
    reasons.extend(_existing_group_eligibility_reasons(patient))
    return reasons


def pairwise_compatibility(
    first: models.Patient,
    second: models.Patient,
    allowed_severity_distance: int,
) -> dict | None:
    diagnosis = DIAGNOSIS_COMPATIBILITY.get(first.primary_diagnosis, {}).get(
        second.primary_diagnosis, 0.0
    )
    severity_distance = abs(SEVERITY_ORDER[first.severity] - SEVERITY_ORDER[second.severity])
    shared = _available_for_new_group(first) & _available_for_new_group(second)
    if diagnosis <= 0 or severity_distance > allowed_severity_distance or not shared:
        return None

    first_slots = _available_for_new_group(first)
    second_slots = _available_for_new_group(second)
    availability = len(shared) / min(len(first_slots), len(second_slots))
    severity = 1.0 if severity_distance == 0 else max(
        0.0, 1.0 - severity_distance / (allowed_severity_distance + 1)
    )
    if first.preferred_approach is None or second.preferred_approach is None:
        care_approach = 0.5  # documented neutral value for missing preference
    else:
        care_approach = 1.0 if first.preferred_approach == second.preferred_approach else 0.0
    weighted = (
        diagnosis * WEIGHTS["diagnosis"]
        + availability * WEIGHTS["availability"]
        + severity * WEIGHTS["severity"]
        + care_approach * WEIGHTS["care_approach"]
    )
    return {
        "diagnosis": round(diagnosis, 4),
        "availability": round(availability, 4),
        "severity": round(severity, 4),
        "care_approach": round(care_approach, 4),
        "weighted_total": round(weighted, 4),
        "shared_slots": sorted(shared, key=slot_sort_key),
    }


def _diagnosis_focus(members: list[models.Patient]) -> models.DiagnosisCategory:
    counts = Counter(patient.primary_diagnosis for patient in members)
    return sorted(counts, key=lambda diagnosis: (-counts[diagnosis], diagnosis.value))[0]


def _select_therapist_and_slot(
    db: Session,
    members: list[models.Patient],
    common_slots: set[str],
    diagnosis_focus: models.DiagnosisCategory,
    max_therapist_groups: int,
) -> tuple[models.Therapist | None, str]:
    therapists = db.query(models.Therapist).order_by(models.Therapist.id).all()
    candidates = []
    member_approaches = [
        patient.preferred_approach.value
        for patient in members
        if patient.preferred_approach is not None
    ]
    for therapist in therapists:
        specialties = _csv_values(therapist.specialties)
        if diagnosis_focus.value not in specialties:
            continue
        approaches = _csv_values(therapist.approaches)
        try:
            therapist_slots = parse_availability(therapist.weekly_availability)
        except ValueError:
            continue
        groups = (
            db.query(models.TherapyGroup)
            .filter(models.TherapyGroup.therapist_id == therapist.id)
            .all()
        )
        if len(groups) >= max_therapist_groups:
            continue
        occupied = {group.weekly_slot for group in groups if group.weekly_slot}
        viable_slots = sorted(common_slots & therapist_slots - occupied, key=slot_sort_key)
        if not viable_slots:
            continue
        diagnosis_match = sum(
            patient.primary_diagnosis.value in specialties for patient in members
        ) / len(members)
        approach_match = (
            sum(approach in approaches for approach in member_approaches) / len(member_approaches)
            if member_approaches
            else 0.5
        )
        caseload_ratio = len(therapist.patients) / max(therapist.max_caseload, 1)
        for slot in viable_slots:
            candidates.append(
                (
                    -diagnosis_match,
                    -approach_match,
                    len(groups),
                    caseload_ratio,
                    therapist.id,
                    slot_sort_key(slot),
                    therapist,
                    slot,
                )
            )
    if not candidates:
        return None, sorted(common_slots, key=slot_sort_key)[0]
    selected = min(candidates)
    return selected[-2], selected[-1]


def _component_average(edges: list[dict]) -> dict:
    keys = ["diagnosis", "availability", "severity", "care_approach", "weighted_total"]
    if not edges:
        return {key: 0.0 for key in keys}
    return {key: round(mean(edge[key] for edge in edges), 4) for key in keys}


def _existing_group_additions(
    db: Session,
    eligible: list[models.Patient],
    allowed_severity_distance: int,
    allowed_slots: set[str] | None = None,
) -> tuple[list[dict], set[int]]:
    """Build deterministic, non-destructive add-to-existing recommendations."""
    proposals = []
    consumed = set()
    groups = db.query(models.TherapyGroup).order_by(models.TherapyGroup.id).all()
    for group in groups:
        if not group.weekly_slot or group.therapist_id is None:
            continue
        if allowed_slots is not None and group.weekly_slot not in allowed_slots:
            continue
        therapist = db.get(models.Therapist, group.therapist_id)
        if therapist is None:
            continue
        if group.diagnosis_focus.value not in _csv_values(therapist.specialties):
            continue
        try:
            if group.weekly_slot not in parse_availability(therapist.weekly_availability):
                continue
        except ValueError:
            continue
        remaining_capacity = group.max_members - len(group.memberships)
        if remaining_capacity <= 0:
            continue
        existing_members = [membership.patient for membership in group.memberships]
        chosen = []
        breakdowns = []
        for patient in eligible:
            if patient.id in consumed or any(member.id == patient.id for member in existing_members):
                continue
            if group.weekly_slot not in _available_for_new_group(patient):
                continue
            comparison_members = existing_members + chosen
            diagnoses = [member.primary_diagnosis for member in comparison_members] or [group.diagnosis_focus]
            diagnosis_scores = [
                DIAGNOSIS_COMPATIBILITY.get(patient.primary_diagnosis, {}).get(diagnosis, 0.0)
                for diagnosis in diagnoses
            ]
            if any(score <= 0 for score in diagnosis_scores):
                continue
            severity_distances = [
                abs(SEVERITY_ORDER[patient.severity] - SEVERITY_ORDER[member.severity])
                for member in comparison_members
            ]
            if any(distance > allowed_severity_distance for distance in severity_distances):
                continue
            severity_component = (
                mean(
                    1.0 if distance == 0 else max(0.0, 1.0 - distance / (allowed_severity_distance + 1))
                    for distance in severity_distances
                )
                if severity_distances
                else 1.0
            )
            approach_component = (
                0.5
                if patient.preferred_approach is None
                else float(patient.preferred_approach.value in _csv_values(therapist.approaches))
            )
            breakdown = {
                "diagnosis": round(mean(diagnosis_scores), 4),
                "availability": 1.0,
                "severity": round(severity_component, 4),
                "care_approach": round(approach_component, 4),
            }
            breakdown["weighted_total"] = round(
                sum(breakdown[key] * WEIGHTS[key] for key in WEIGHTS), 4
            )
            breakdowns.append(
                {
                    "patient_ids": [patient.id],
                    "patient_names": [patient.full_name],
                    "shared_slots": [group.weekly_slot],
                    **breakdown,
                }
            )
            chosen.append(patient)
            consumed.add(patient.id)
            if len(chosen) >= remaining_capacity:
                break
        if not chosen:
            continue
        component_summary = _component_average(breakdowns)
        severities = existing_members + chosen
        proposals.append(
            {
                "proposed_group_name": group.name,
                "diagnosis_focus": group.diagnosis_focus.value,
                "minimum_severity": min(severities, key=lambda item: SEVERITY_ORDER[item.severity]).severity.value,
                "maximum_severity": max(severities, key=lambda item: SEVERITY_ORDER[item.severity]).severity.value,
                "selected_weekly_slot": group.weekly_slot,
                "common_availability": [group.weekly_slot],
                "proposed_therapist_id": therapist.id,
                "proposed_therapist_name": therapist.full_name,
                "target_group_id": group.id,
                "capacity": group.max_members,
                "quality_score": component_summary["weighted_total"],
                "component_summary": component_summary,
                "pairwise_breakdowns": breakdowns,
                "explanation": f"Add {len(chosen)} eligible patient(s) to the compatible existing group without changing current members.",
                "final_action": "ADD_TO_EXISTING",
                "members": [
                    {
                        "patient_id": patient.id,
                        "patient_name": patient.full_name,
                        "compatibility_contribution": breakdowns[index]["weighted_total"],
                        "inclusion_explanation": "Meets consent, suitability, diagnosis, severity, capacity, therapist, and existing-group slot constraints.",
                    }
                    for index, patient in enumerate(chosen)
                ],
            }
        )
    return proposals, consumed


def form_cohorts(db: Session, parameters: dict) -> dict:
    minimum_size = parameters["minimum_group_size"]
    maximum_size = parameters["maximum_group_size"]
    severity_distance = parameters["allowed_severity_distance"]
    max_therapist_groups = parameters["max_therapist_groups"]
    availability_set = parameters.get("required_availability_set")
    allowed_slots = set(availability_set_slots(availability_set)) if availability_set else None

    all_patients = db.query(models.Patient).order_by(models.Patient.id).all()
    eligible = []
    unmatched = []
    for patient in all_patients:
        reasons = eligibility_reasons(patient)
        if not reasons and allowed_slots is not None and not (
            _available_for_new_group(patient) & allowed_slots
        ):
            reasons = [f"No availability in the selected availability set ({availability_set})"]
        if reasons:
            unmatched.append(
                {"patient_id": patient.id, "patient_name": patient.full_name, "reasons": reasons}
            )
        else:
            eligible.append(patient)

    edge_map = {}
    for first, second in combinations(eligible, 2):
        score = pairwise_compatibility(first, second, severity_distance)
        if score is not None:
            edge_map[(min(first.id, second.id), max(first.id, second.id))] = score

    proposals, existing_addition_ids = _existing_group_additions(
        db, eligible, severity_distance, allowed_slots
    )
    remaining = {
        patient.id: patient
        for patient in eligible
        if patient.id not in existing_addition_ids
    }
    while remaining:
        def seed_rank(patient):
            edges = [
                edge_map.get((min(patient.id, other.id), max(patient.id, other.id)))
                for other in remaining.values()
                if other.id != patient.id
            ]
            strong = [edge for edge in edges if edge and edge["weighted_total"] >= 0.5]
            return (-len(strong), -sum(edge["weighted_total"] for edge in strong), patient.id)

        seed = min(remaining.values(), key=seed_rank)
        cohort = [seed]
        common_slots = _available_for_new_group(seed)
        if allowed_slots is not None:
            common_slots &= allowed_slots
        while len(cohort) < maximum_size:
            ranked = []
            for candidate in remaining.values():
                if candidate.id in {member.id for member in cohort}:
                    continue
                edges = []
                for member in cohort:
                    edge = edge_map.get((min(candidate.id, member.id), max(candidate.id, member.id)))
                    if edge is None:
                        break
                    edges.append(edge)
                if len(edges) != len(cohort):
                    continue
                next_slots = common_slots & _available_for_new_group(candidate)
                if not next_slots:
                    continue
                ranked.append((-mean(edge["weighted_total"] for edge in edges), candidate.id, candidate, next_slots))
            if not ranked:
                break
            _, _, selected, next_slots = min(ranked)
            cohort.append(selected)
            common_slots = next_slots

        for patient in cohort:
            remaining.pop(patient.id, None)

        if len(cohort) < minimum_size:
            for patient in cohort:
                has_any_edge = any(
                    patient.id in pair for pair in edge_map
                )
                reason = "Group below minimum size" if has_any_edge else "No compatible peers with shared availability"
                unmatched.append(
                    {"patient_id": patient.id, "patient_name": patient.full_name, "reasons": [reason]}
                )
            continue

        focus = _diagnosis_focus(cohort)
        therapist, selected_slot = _select_therapist_and_slot(
            db, cohort, common_slots, focus, max_therapist_groups
        )
        pairwise = []
        for first, second in combinations(cohort, 2):
            breakdown = edge_map[(min(first.id, second.id), max(first.id, second.id))]
            pairwise.append(
                {
                    "patient_ids": [first.id, second.id],
                    "patient_names": [first.full_name, second.full_name],
                    **breakdown,
                }
            )
        component_summary = _component_average(pairwise)
        unassigned = therapist is None
        explanation = (
            f"{len(cohort)} eligible patients form a fully connected compatibility graph and share "
            f"{len(common_slots)} weekly slot(s)."
        )
        if unassigned:
            explanation += " No eligible therapist is available, so this proposal cannot be committed."
        else:
            explanation += f" {therapist.full_name} is the highest-ranked eligible therapist."
        member_rows = []
        for patient in cohort:
            contributions = [
                item["weighted_total"]
                for item in pairwise
                if patient.id in item["patient_ids"]
            ]
            contribution = round(mean(contributions), 4) if contributions else 0.0
            member_rows.append(
                {
                    "patient_id": patient.id,
                    "patient_name": patient.full_name,
                    "compatibility_contribution": contribution,
                    "inclusion_explanation": "Meets consent, suitability, diagnosis, severity, and common-slot constraints.",
                }
            )
        proposals.append(
            {
                "proposed_group_name": f"{focus.value.replace('_', ' ').title()} cohort {sum(p['final_action'] == 'CREATE_NEW' for p in proposals) + 1}",
                "diagnosis_focus": focus.value,
                "minimum_severity": min(cohort, key=lambda item: SEVERITY_ORDER[item.severity]).severity.value,
                "maximum_severity": max(cohort, key=lambda item: SEVERITY_ORDER[item.severity]).severity.value,
                "selected_weekly_slot": selected_slot,
                "common_availability": sorted(common_slots, key=slot_sort_key),
                "proposed_therapist_id": therapist.id if therapist else None,
                "proposed_therapist_name": therapist.full_name if therapist else None,
                "target_group_id": None,
                "capacity": maximum_size,
                "quality_score": component_summary["weighted_total"],
                "component_summary": component_summary,
                "pairwise_breakdowns": pairwise,
                "explanation": explanation,
                "final_action": "CREATE_NEW" if therapist else "UNASSIGNED",
                "members": member_rows,
            }
        )

    assigned_ids = {
        member["patient_id"]
        for proposal in proposals
        if proposal["final_action"] == "CREATE_NEW"
        for member in proposal["members"]
    }
    for proposal in proposals:
        if proposal["final_action"] == "UNASSIGNED":
            for member in proposal["members"]:
                unmatched.append(
                    {
                        "patient_id": member["patient_id"],
                        "patient_name": member["patient_name"],
                        "reasons": ["No eligible therapist is available at a shared slot"],
                    }
                )
    unmatched = [row for row in unmatched if row["patient_id"] not in assigned_ids]
    unmatched.sort(key=lambda row: row["patient_id"])
    quality = round(mean(p["quality_score"] for p in proposals), 4) if proposals else 0.0
    existing_actions = [
        {"group_id": group.id, "group_name": group.name, "action": "KEEP_UNCHANGED"}
        for group in db.query(models.TherapyGroup).order_by(models.TherapyGroup.id).all()
    ]
    return {
        "algorithm_version": ALGORITHM_VERSION,
        "parameters": parameters,
        "overall_quality_score": quality,
        "proposals": proposals,
        "unmatched": unmatched,
        "existing_group_actions": existing_actions,
        "summary": {
            "eligible_patients": len(eligible),
            "proposed_cohorts": len(proposals),
            "committable_cohorts": sum(p["final_action"] in {"CREATE_NEW", "ADD_TO_EXISTING"} for p in proposals),
            "unmatched_patients": len(unmatched),
            "existing_groups_preserved": len(existing_actions),
        },
    }
