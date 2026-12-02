"""Personalized adaptive exercise ranking with deterministic exploration.

This is transparent clinical decision support, not a prescription and not a
trained machine-learning model. Eligibility is applied before scoring and a
clinician must approve a persisted recommendation before assignment.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean

from sqlalchemy.orm import Session, selectinload

from .. import models


ALGORITHM_VERSION = "adaptive-care-plan-v1"
ADAPTIVE_CARE_PLAN_V1 = {
    "weights": {
        "personal_response": 0.40,
        "approach_compatibility": 0.20,
        "completion_tendency": 0.15,
        "difficulty_fit": 0.10,
        "exploration_bonus": 0.10,
        "recency_adjustment": 0.05,
    },
    "reward_weights": {
        "helpfulness": 0.35,
        "mood_improvement": 0.30,
        "completion_behavior": 0.20,
        "difficulty_fit": 0.15,
    },
    "completed_cooldown_days": 14,
    "skipped_cooldown_days": 7,
    "rejection_cooldown_days": 7,
    "completion_tendency_window_days": 90,
    "cold_start_max_difficulty": 2,
    # Aggregate outcomes only break close cold-start ties; personal evidence
    # remains the dominant signal as soon as it exists.
    "global_fallback_influence": 0.02,
}

if not math.isclose(sum(ADAPTIVE_CARE_PLAN_V1["weights"].values()), 1.0):
    raise RuntimeError("Adaptive care-plan recommendation weights must sum to 1.0")
if not math.isclose(sum(ADAPTIVE_CARE_PLAN_V1["reward_weights"].values()), 1.0):
    raise RuntimeError("Adaptive care-plan reward weights must sum to 1.0")

SEVERITY_ORDER = {
    models.Severity.MILD: 1,
    models.Severity.MODERATE: 2,
    models.Severity.SEVERE: 3,
}
FINAL_STATUSES = {
    models.ExerciseAssignmentStatus.COMPLETED,
    models.ExerciseAssignmentStatus.SKIPPED,
    models.ExerciseAssignmentStatus.EXPIRED,
}
ACTIVE_STATUSES = {
    models.ExerciseAssignmentStatus.ASSIGNED,
    models.ExerciseAssignmentStatus.STARTED,
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _csv_values(value: str | None) -> set[str]:
    return {part.strip().upper() for part in (value or "").split(",") if part.strip()}


def _blocked_ids(value: str | None) -> set[int]:
    if not value:
        return set()
    try:
        raw = json.loads(value)
        if isinstance(raw, list):
            return {int(item) for item in raw}
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    result = set()
    for item in value.split(","):
        try:
            result.add(int(item.strip()))
        except ValueError:
            continue
    return result


def _latest_completion(assignment: models.ExerciseAssignment):
    return max(assignment.completions, key=lambda row: row.id, default=None)


def normalize_mood_improvement(change: float) -> float:
    """Piecewise-linear mapping: -4=0, -2=.2, 0=.5, +2=.8, +4=1."""
    points = [(-4.0, 0.0), (-2.0, 0.2), (0.0, 0.5), (2.0, 0.8), (4.0, 1.0)]
    if change <= points[0][0]:
        return 0.0
    if change >= points[-1][0]:
        return 1.0
    for (left_x, left_y), (right_x, right_y) in zip(points, points[1:]):
        if left_x <= change <= right_x:
            ratio = (change - left_x) / (right_x - left_x)
            return left_y + ratio * (right_y - left_y)
    return 0.5


def historical_reward(assignment: models.ExerciseAssignment) -> dict:
    completion = _latest_completion(assignment)
    full_feedback = bool(
        completion
        and completion.helpfulness_rating is not None
        and completion.mood_before is not None
        and completion.mood_after is not None
        and completion.perceived_difficulty is not None
    )
    helpfulness = (
        completion.helpfulness_rating / 5 if completion and completion.helpfulness_rating is not None else 0.5
    )
    mood_change = (
        completion.mood_after - completion.mood_before
        if completion and completion.mood_before is not None and completion.mood_after is not None
        else 0.0
    )
    mood = normalize_mood_improvement(mood_change) if completion else 0.5
    if assignment.status == models.ExerciseAssignmentStatus.COMPLETED:
        behavior = 1.0 if full_feedback else 0.7
    elif assignment.status == models.ExerciseAssignmentStatus.STARTED:
        behavior = 0.25
    elif assignment.status == models.ExerciseAssignmentStatus.SKIPPED:
        behavior = 0.2
    elif assignment.status == models.ExerciseAssignmentStatus.EXPIRED:
        behavior = 0.1
    else:
        behavior = 0.4
    if completion and completion.perceived_difficulty is not None:
        difference = abs(assignment.exercise.difficulty - completion.perceived_difficulty)
        difficulty = {0: 1.0, 1: 0.75, 2: 0.35}.get(difference, 0.1)
    else:
        difficulty = 0.5
    components = {
        "helpfulness": helpfulness,
        "mood_improvement": mood,
        "completion_behavior": behavior,
        "difficulty_fit": difficulty,
    }
    weights = ADAPTIVE_CARE_PLAN_V1["reward_weights"]
    reward = sum(components[key] * weights[key] for key in weights)
    return {
        "reward": round(max(0.0, min(1.0, reward)), 6),
        "components": {key: round(value, 6) for key, value in components.items()},
        "full_feedback": full_feedback,
        "mood_change": mood_change,
    }


def _has_care_plan_consent(patient: models.Patient) -> bool:
    accepted_types = {"adaptive_care_plan", "data_processing"}
    by_type = defaultdict(list)
    for record in patient.consent_records:
        if record.consent_type.strip().lower() in accepted_types:
            by_type[record.consent_type.strip().lower()].append(record)
    return any(
        max(records, key=lambda row: (row.granted_at, row.id)).granted
        for records in by_type.values()
    )


def _safe_max_difficulty(history: list[models.ExerciseAssignment]) -> int:
    completed = [
        assignment
        for assignment in history
        if assignment.status == models.ExerciseAssignmentStatus.COMPLETED
        and historical_reward(assignment)["reward"] >= 0.7
    ]
    if not completed:
        return ADAPTIVE_CARE_PLAN_V1["cold_start_max_difficulty"]
    successful_max = max(assignment.exercise.difficulty for assignment in completed)
    abandoned = [
        assignment.exercise.difficulty
        for assignment in history
        if assignment.status in {
            models.ExerciseAssignmentStatus.SKIPPED,
            models.ExerciseAssignmentStatus.EXPIRED,
        }
    ]
    if sum(level >= successful_max + 1 for level in abandoned) >= 2:
        return successful_max
    return min(5, successful_max + 1)


def _confidence(complete_count: int, recent_count: int) -> models.RecommendationConfidence:
    if complete_count >= 5 and recent_count >= 3:
        return models.RecommendationConfidence.HIGH
    if complete_count >= 2:
        return models.RecommendationConfidence.MODERATE
    return models.RecommendationConfidence.LOW


def _history_summary(history: list[models.ExerciseAssignment]) -> dict:
    completed = [a for a in history if a.status == models.ExerciseAssignmentStatus.COMPLETED]
    skipped = [a for a in history if a.status == models.ExerciseAssignmentStatus.SKIPPED]
    active = [a for a in history if a.status in ACTIVE_STATUSES]
    final = [a for a in history if a.status in FINAL_STATUSES]
    full = [(a, historical_reward(a)) for a in completed if historical_reward(a)["full_feedback"]]
    return {
        "total_assignments": len(history),
        "completed": len(completed),
        "skipped": len(skipped),
        "active": len(active),
        "completion_rate": round(len(completed) / len(final), 4) if final else 0.0,
        "average_helpfulness": round(mean(_latest_completion(a).helpfulness_rating for a, _ in full), 2) if full else None,
        "average_mood_change": round(mean(reward["mood_change"] for _, reward in full), 2) if full else None,
    }


def _global_fallback_rewards(db: Session, now: datetime) -> dict[int, float]:
    assignments = (
        db.query(models.ExerciseAssignment)
        .options(
            selectinload(models.ExerciseAssignment.completions),
            selectinload(models.ExerciseAssignment.exercise),
        )
        .filter(models.ExerciseAssignment.assigned_at <= now)
        .all()
    )
    by_exercise = defaultdict(list)
    for assignment in assignments:
        if assignment.status == models.ExerciseAssignmentStatus.COMPLETED:
            reward = historical_reward(assignment)
            if reward["full_feedback"]:
                by_exercise[assignment.exercise_id].append(reward["reward"])
    return {exercise_id: mean(values) for exercise_id, values in by_exercise.items()}


def rank_exercises(
    db: Session,
    patient: models.Patient,
    *,
    top_n: int = 5,
    now: datetime | None = None,
) -> dict:
    now = now or _utc_now()
    exercises = db.query(models.Exercise).order_by(models.Exercise.id).all()
    history = (
        db.query(models.ExerciseAssignment)
        .options(
            selectinload(models.ExerciseAssignment.completions),
            selectinload(models.ExerciseAssignment.exercise),
        )
        .filter(
            models.ExerciseAssignment.patient_id == patient.id,
            models.ExerciseAssignment.assigned_at <= now,
        )
        .order_by(models.ExerciseAssignment.id)
        .all()
    )
    # Build all history aggregates in one pass. Candidate scoring below uses
    # constant-time lookups rather than querying or rescanning per exercise.
    history_by_exercise = defaultdict(list)
    final_by_approach = defaultdict(
        lambda: {"total": 0, "completed": 0, "recent_total": 0, "recent_completed": 0}
    )
    final_trials_by_exercise = defaultdict(int)
    completed_trials_by_exercise = defaultdict(int)
    completed_trials_by_approach = defaultdict(int)
    full_by_exercise = defaultdict(lambda: {"count": 0, "recent": 0, "reward": 0.0, "helpfulness": 0.0, "mood": 0.0})
    full_by_approach = defaultdict(lambda: {"count": 0, "recent": 0, "reward": 0.0, "helpfulness": 0.0, "mood": 0.0})
    full_by_difficulty = defaultdict(lambda: {"count": 0, "recent": 0, "reward": 0.0})
    successful_difficulties = []
    difficulty_history = []
    completed_count = 0
    for assignment in history:
        history_by_exercise[assignment.exercise_id].append(assignment)
        if assignment.status in FINAL_STATUSES:
            final_trials_by_exercise[assignment.exercise_id] += 1
            approach_stats = final_by_approach[assignment.exercise.approach]
            approach_stats["total"] += 1
            approach_stats["completed"] += assignment.status == models.ExerciseAssignmentStatus.COMPLETED
            final_at = assignment.completed_at or assignment.skipped_at or assignment.assigned_at
            if (now - final_at).days <= ADAPTIVE_CARE_PLAN_V1["completion_tendency_window_days"]:
                approach_stats["recent_total"] += 1
                approach_stats["recent_completed"] += assignment.status == models.ExerciseAssignmentStatus.COMPLETED
            completion = _latest_completion(assignment)
            difficulty_history.append({
                "exercise_id": assignment.exercise_id,
                "configured": assignment.exercise.difficulty,
                "perceived": completion.perceived_difficulty if completion else None,
                "status": assignment.status.value,
            })
        if assignment.status != models.ExerciseAssignmentStatus.COMPLETED:
            continue
        completed_count += 1
        completed_trials_by_exercise[assignment.exercise_id] += 1
        completed_trials_by_approach[assignment.exercise.approach] += 1
        reward = historical_reward(assignment)
        if reward["reward"] >= 0.7:
            successful_difficulties.append(assignment.exercise.difficulty)
        if not reward["full_feedback"]:
            continue
        completion = _latest_completion(assignment)
        is_recent = (now - (assignment.completed_at or assignment.assigned_at)).days <= 90
        for stats in (
            full_by_exercise[assignment.exercise_id],
            full_by_approach[assignment.exercise.approach],
            full_by_difficulty[assignment.exercise.difficulty],
        ):
            stats["count"] += 1
            stats["recent"] += is_recent
            stats["reward"] += reward["reward"]
        full_by_exercise[assignment.exercise_id]["helpfulness"] += completion.helpfulness_rating
        full_by_exercise[assignment.exercise_id]["mood"] += reward["mood_change"]
        full_by_approach[assignment.exercise.approach]["helpfulness"] += completion.helpfulness_rating
        full_by_approach[assignment.exercise.approach]["mood"] += reward["mood_change"]
    rejected = (
        db.query(models.CarePlanRecommendation)
        .filter(
            models.CarePlanRecommendation.patient_id == patient.id,
            models.CarePlanRecommendation.status == models.CarePlanRecommendationStatus.REJECTED,
            models.CarePlanRecommendation.rejected_at >= now - timedelta(days=ADAPTIVE_CARE_PLAN_V1["rejection_cooldown_days"]),
        )
        .all()
    )
    rejected_ids = {row.exercise_id for row in rejected}
    blocked = _blocked_ids(patient.blocked_exercise_ids)
    allowed_approaches = _csv_values(patient.target_approaches)
    if patient.preferred_approach:
        allowed_approaches.add(patient.preferred_approach.value)
    active_exercise_ids = {a.exercise_id for a in history if a.status in ACTIVE_STATUSES}
    safe_max = _safe_max_difficulty(history)
    has_consent = _has_care_plan_consent(patient)
    global_rewards = _global_fallback_rewards(db, now) if completed_count == 0 else {}
    total_trials = sum(final_trials_by_exercise.values())
    excluded = []
    candidates = []

    for exercise in exercises:
        reasons = []
        if not patient.is_active:
            reasons.append("Patient is inactive")
        if not has_consent:
            reasons.append("Required care-plan/data-processing consent is absent")
        if not exercise.is_active:
            reasons.append("Exercise is inactive")
        if allowed_approaches and exercise.approach.value not in allowed_approaches:
            reasons.append("Exercise approach is outside the therapist-managed care-plan approaches")
        supported = _csv_values(exercise.supported_diagnoses)
        if supported and patient.primary_diagnosis.value not in supported:
            reasons.append("Exercise is not configured for the patient's diagnosis")
        severity = SEVERITY_ORDER[patient.severity]
        if exercise.minimum_severity and severity < SEVERITY_ORDER[exercise.minimum_severity]:
            reasons.append("Patient severity is below the configured range")
        if exercise.maximum_severity and severity > SEVERITY_ORDER[exercise.maximum_severity]:
            reasons.append("Patient severity is above the configured range")
        if exercise.id in active_exercise_ids:
            reasons.append("The same exercise already has an active assignment")
        if exercise.id in blocked:
            reasons.append("Exercise is blocked by the clinician")
        if exercise.id in rejected_ids:
            reasons.append("A clinician recently rejected this unchanged recommendation")
        if exercise.difficulty > safe_max:
            reasons.append(f"Difficulty exceeds the safe progression limit of {safe_max}")

        exercise_history = history_by_exercise[exercise.id]
        if exercise_history:
            latest = max(exercise_history, key=lambda a: (a.completed_at or a.skipped_at or a.assigned_at, a.id))
            latest_date = latest.completed_at or latest.skipped_at or latest.assigned_at
            default_days = (
                ADAPTIVE_CARE_PLAN_V1["completed_cooldown_days"]
                if latest.status == models.ExerciseAssignmentStatus.COMPLETED
                else ADAPTIVE_CARE_PLAN_V1["skipped_cooldown_days"]
            )
            cooldown = exercise.minimum_days_before_repeat if exercise.minimum_days_before_repeat is not None else default_days
            if latest.status in FINAL_STATUSES and latest_date > now - timedelta(days=cooldown):
                reasons.append(f"Exercise is inside its {cooldown}-day repetition cooldown")
        if reasons:
            excluded.append({"exercise_id": exercise.id, "exercise_title": exercise.title, "reasons": reasons})
            continue

        same_exercise_stats = full_by_exercise[exercise.id]
        same_approach_stats = full_by_approach[exercise.approach]
        nearby_stats = [full_by_difficulty[level] for level in range(max(1, exercise.difficulty - 1), min(5, exercise.difficulty + 1) + 1)]
        weighted_count = same_exercise_stats["count"] * 3 + same_approach_stats["count"] * 2 + sum(stats["count"] for stats in nearby_stats)
        weighted_reward = same_exercise_stats["reward"] * 3 + same_approach_stats["reward"] * 2 + sum(stats["reward"] for stats in nearby_stats)
        relevant_count = same_approach_stats["count"] or sum(stats["count"] for stats in nearby_stats)
        relevant_recent = same_approach_stats["recent"] or sum(stats["recent"] for stats in nearby_stats)
        used_global = False
        if weighted_count:
            evidence_weight = relevant_count / (relevant_count + 2)
            personal_response = (weighted_reward / weighted_count) * evidence_weight + 0.5 * (1 - evidence_weight)
        else:
            global_reward = global_rewards.get(exercise.id, 0.5)
            influence = ADAPTIVE_CARE_PLAN_V1["global_fallback_influence"]
            personal_response = 0.5 * (1 - influence) + global_reward * influence
            used_global = exercise.id in global_rewards

        if patient.preferred_approach and exercise.approach == patient.preferred_approach:
            approach = 1.0
        elif exercise.approach.value in _csv_values(patient.target_approaches):
            approach = 0.7
        else:
            approach = 0.5 if not allowed_approaches else 0.0

        similar_stats = final_by_approach[exercise.approach]
        if similar_stats["recent_total"]:
            completion_tendency = similar_stats["recent_completed"] / similar_stats["recent_total"]
        elif similar_stats["total"]:
            completion_tendency = similar_stats["completed"] / similar_stats["total"]
        else:
            completion_tendency = 0.5

        target_difficulty = (
            min(5, max(successful_difficulties) + 1)
            if successful_difficulties
            else 1
        )
        difficulty_fit = max(0.0, 1.0 - abs(exercise.difficulty - target_difficulty) / 3)
        if completed_count == 0 and not exercise.is_introductory:
            difficulty_fit *= 0.9
        exercise_trials = final_trials_by_exercise[exercise.id]
        exploration = min(1.0, math.sqrt(math.log(total_trials + 2) / (exercise_trials + 1)))
        last_assigned = max((a.assigned_at for a in exercise_history), default=None)
        if last_assigned is None:
            recency = 1.0
        else:
            days = max(0, (now - last_assigned).days)
            interval = exercise.minimum_days_before_repeat or ADAPTIVE_CARE_PLAN_V1["completed_cooldown_days"]
            recency = min(1.0, days / max(1, interval))

        components = {
            "personal_response": personal_response,
            "approach_compatibility": approach,
            "completion_tendency": completion_tendency,
            "difficulty_fit": difficulty_fit,
            "exploration_bonus": exploration,
            "recency_adjustment": recency,
        }
        final_score = sum(
            components[key] * ADAPTIVE_CARE_PLAN_V1["weights"][key]
            for key in ADAPTIVE_CARE_PLAN_V1["weights"]
        )
        confidence = _confidence(relevant_count, relevant_recent)
        cold_start = completed_count == 0
        reason_parts = []
        if cold_start:
            reason_parts.append("Recommendation basis: initial care profile")
        elif personal_response >= 0.65:
            reason_parts.append(f"Similar {exercise.approach.value} exercises have produced positive personal feedback")
        else:
            reason_parts.append("Personal evidence is still limited or mixed")
        if exercise.difficulty == target_difficulty:
            reason_parts.append("the difficulty provides a gradual next step")
        if exercise_trials == 0:
            reason_parts.append("this suitable exercise has not yet been tried enough to evaluate personally")
        evidence = {
            "same_exercise_trials": completed_trials_by_exercise[exercise.id],
            "same_approach_trials": completed_trials_by_approach[exercise.approach],
            "average_helpfulness": round(same_approach_stats["helpfulness"] / same_approach_stats["count"], 2) if same_approach_stats["count"] else None,
            "average_mood_change": round(same_approach_stats["mood"] / same_approach_stats["count"], 2) if same_approach_stats["count"] else None,
            "completion_rate": round(completion_tendency, 4),
            "difficulty_history": difficulty_history,
            "last_assigned_at": last_assigned,
            "feedback_completeness": round(same_approach_stats["count"] / completed_trials_by_approach[exercise.approach], 4) if completed_trials_by_approach[exercise.approach] else 0.0,
            "cold_start": cold_start,
            "used_global_fallback": used_global,
        }
        candidates.append(
            {
                "exercise_id": exercise.id,
                "exercise_title": exercise.title,
                "final_score": round(max(0.0, min(1.0, final_score)), 6),
                "confidence": confidence.value,
                "components": {key: round(value, 6) for key, value in components.items()},
                "evidence": evidence,
                "reason": "; ".join(reason_parts) + ".",
                "status": models.CarePlanRecommendationStatus.PROPOSED.value,
            }
        )

    candidates.sort(key=lambda row: (-row["final_score"], row["exercise_id"]))
    for index, candidate in enumerate(candidates, start=1):
        candidate["rank"] = index
    return {
        "patient_id": patient.id,
        "algorithm_version": ALGORITHM_VERSION,
        "generated_at": now,
        "status": "PREVIEW",
        "configuration": ADAPTIVE_CARE_PLAN_V1,
        "candidates_considered": len(exercises),
        "candidates_excluded": len(excluded),
        "excluded": excluded,
        "recommendations": candidates[:top_n],
        "history_summary": _history_summary(history),
    }
