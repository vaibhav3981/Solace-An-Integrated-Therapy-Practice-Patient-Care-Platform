# Checkpoint 05 — Adaptive Care Plan

## Purpose and baseline

This checkpoint adds a personalized adaptive exercise recommender to MindPath. It is transparent clinical decision support: it ranks eligible exercises from the patient's own feedback, but it cannot prescribe an exercise. A therapist or admin must generate, approve, and separately assign a recommendation.

Before changes, MindPath already had an `Exercise` catalogue, manual `ExerciseAssignment`, and a basic `ExerciseCompletion` containing completion, helpfulness, and mood values. The patient page could mark an assignment complete, but it did not collect the complete evidence needed for adaptation or represent started/skipped lifecycle states.

Baseline verification before implementation:

- Backend: `49 passed`, with one Starlette/httpx deprecation warning.
- Frontend: `12 passed` across three test files.
- Production build: passed; Vite transformed 99 modules.

Smart Matching, its weights/tie-breaking, Intake Screening, and Cohort Formation source files were not changed. Their existing regression tests remain part of the final suite.

## Closed feedback cycle

The complete workflow is:

1. A clinician previews ranked recommendations. Preview is read-only.
2. The clinician generates auditable recommendations.
3. The clinician reads confidence, explanation, and score components.
4. The clinician approves one recommendation.
5. A separate assign action creates the existing `ExerciseAssignment` and links it to the recommendation.
6. The patient starts, completes, or skips the assignment.
7. A completed exercise records mood before/after, helpfulness, perceived difficulty, and an optional note.
8. The next run incorporates that persisted feedback.

Manual assignment remains available beside this workflow and has no recommendation link.

## Data changes and migration

Additive, idempotent SQLite migrations extend existing tables without deleting or recreating `mindpath.db`:

- `Patient`: `blocked_exercise_ids`, `care_plan_notes`, `target_approaches`.
- `Exercise`: active state, supported diagnoses, min/max severity, therapist-managed contraindication tags, repeat interval, and introductory flag.
- `ExerciseAssignment`: `ASSIGNED/STARTED/COMPLETED/SKIPPED/EXPIRED`, start/skip metadata, and recommendation link.
- `ExerciseCompletion`: perceived difficulty and optional feedback note.
- New audit tables: `CarePlanRecommendationRun`, `CarePlanRecommendation`, and `CarePlanRecommendationEvidence`.

Legacy assignments with a completed completion row are backfilled to `COMPLETED`. Existing exercise fields receive safe defaults. Unique partial indexes on non-null `recommendation_id` and active `(patient_id, exercise_id)` pairs prevent one recommendation—or two concurrent recommendation/manual requests—from creating duplicate active assignments.

## Feedback validation

A completed exercise requires all four values:

- mood before and mood after: integer 1–10;
- helpfulness and perceived difficulty: integer 1–5.

A skip can instead carry a skip reason. The endpoint checks patient ownership with safe 404 behavior, rejects a second final submission with 409, and commits the completion and assignment status together.

## Eligibility before scoring

An exercise is excluded before exploration or scoring when the patient is inactive or lacks current data-processing/adaptive-care consent, or when the exercise is inactive, outside clinician-approved approaches, outside configured diagnosis/severity, already active, clinician-blocked, recently rejected unchanged, inside its completion/skip cooldown, or above safe difficulty progression.

Default cooldowns are 14 days after completion and 7 days after skip; an exercise-specific repeat interval overrides the default. Future-dated history is not loaded. Exploration can never rescue an excluded exercise.

## Algorithm version and reward

Version: `adaptive-care-plan-v1`. All weights and intervals live in the named `ADAPTIVE_CARE_PLAN_V1` configuration and both weight groups are validated to sum to 1.0.

For a historical assignment:

```text
reward =
    0.35 × helpfulness
  + 0.30 × mood_improvement
  + 0.20 × completion_behavior
  + 0.15 × historical_difficulty_fit
```

`helpfulness = helpfulness_rating / 5`.

Mood uses piecewise-linear interpolation and retains negative evidence:

```text
change <= -4 → 0.0
change =  -2 → 0.2
change =   0 → 0.5
change =  +2 → 0.8
change >= +4 → 1.0
```

Completion behavior is 1.0 for completed with full feedback, 0.7 for completed without full feedback, 0.25 started, 0.20 skipped, 0.10 expired, and 0.40 assigned. Historical difficulty fit compares configured and perceived difficulty: equal = 1.0, difference 1 = 0.75, difference 2 = 0.35, difference 3+ = 0.10; missing feedback = 0.50.

## Personalized recommendation score

```text
final_score =
    0.40 × personal_response
  + 0.20 × approach_compatibility
  + 0.15 × completion_tendency
  + 0.10 × difficulty_progression_fit
  + 0.10 × exploration_bonus
  + 0.05 × recency_adjustment
```

Scores and components are clamped to 0–1. Sorting is deterministic by descending score and then exercise ID.

Personal reward evidence is aggregated with specificity weights: same exercise ×3, same approach ×2, and nearby difficulty (±1) ×1. Its weighted mean is shrunk toward neutral 0.5 using `n / (n + 2)`, preventing one observation from pretending to be strong evidence. In a true cold start, an anonymized aggregate can contribute only 2% as a close tie-break and is explicitly labelled as fallback evidence; no other patient's record is returned.

Approach compatibility is 1.0 for the preferred approach and 0.7 for a clinician-approved secondary target. Other approaches are excluded when care-plan targets exist. Completion tendency uses the last 90 days for the candidate approach, falling back to lifetime evidence only when no recent final records exist.

Difficulty progression targets one level above the highest exercise with reward at least 0.70, capped at 5. With no success history the target is level 1 and maximum eligible difficulty is 2. Two abandonments above the successful level prevent further increase. Cold-start non-introductory exercises receive a small reduction within the difficulty-fit component.

Recency is `min(1, days_since_assignment / repeat_interval)`. An unseen exercise receives 1.0.

## Exploration

The bounded UCB-style component is:

```text
exploration_bonus = min(1, sqrt(log(total_final_patient_trials + 2)
                                / (final_trials_for_exercise + 1)))
```

It is worth 10% of the final score, decreases as that exercise is tried, and only operates after hard eligibility. Plain-language explanations state when a suitable exercise has not been tried enough to evaluate personally.

## Worked example

For a hypothetical eligible Thought Reframing recommendation:

```text
Personal response       0.82 × 0.40 = 0.3280
Approach compatibility  1.00 × 0.20 = 0.2000
Completion tendency     0.75 × 0.15 = 0.1125
Difficulty fit          0.80 × 0.10 = 0.0800
Exploration             0.35 × 0.10 = 0.0350
Recency adjustment      0.90 × 0.05 = 0.0450
                                         ------
Final score                              0.8005
```

Confidence is separate from score: `LOW` below two complete relevant feedback records, `MODERATE` at two or more, and `HIGH` at five or more when at least three are from the last 90 days.

## API, audit, and authorization

Endpoints use the `/care-plan` prefix and support preview, generate, history/detail, approve, reject-with-reason, and assign. Preview writes nothing. Generate stores the exact algorithm version/configuration, exclusions summary, component scores, evidence counts/averages, difficulty history, confidence, and explanation. Approval records clinician/time but does not assign. Assignment requires `APPROVED`; rejection prevents assignment and temporarily excludes an unchanged candidate.

- Admin: all care-plan actions for every patient and exercise catalogue UI.
- Therapist: actions only for patients assigned to that therapist; other patient IDs return 404.
- Patient: only their own assigned exercise catalogue/history and lifecycle feedback. Care-plan endpoints return 403 and never expose candidate scores or rejected recommendations.
- Unauthenticated requests return 401.

## Frontend

- Patient **My Exercises** shows active and previous work, descriptions, approach/difficulty, clinician reason, start/complete/skip actions, full validation, persisted outcomes, and explicit loading/empty/error/submitting states. It never shows internal scores.
- Clinician **Adaptive care plan** at `/patients/:id/care-plan` shows profile/history metrics, preview/generate, ranked cards, confidence, explanation, expandable score breakdown, approval/rejection/assignment, current assignments, audit history, and preserved manual assignment.
- Admin **Exercise catalogue** configures optional eligibility fields while safely rendering legacy exercises with missing values.

## Seed scenarios

The idempotent seed uses stable titles/emails rather than fixed IDs and preserves all existing accounts/cohort data:

- Luca (Patient A): three high-helpfulness CBT completions with +2/+3 mood changes; Graduated Worry Exposure at difficulty 3 is the expected gradual next step.
- Giulia (Patient B): success with Grounding Practice but two difficult DBT skips; Simple Sensory Grounding is expected above advanced work.
- Matteo (Patient C): no final exercise history; Values Micro-action is an introductory ACT cold-start recommendation with low confidence.
- Untried suitable exercises demonstrate exploration without bypassing eligibility.

Seed command: `cd backend && ./venv/bin/python -m app.seed_test_data`. Repeating it does not duplicate named history records.

## Performance

The catalogue and patient history are each loaded once with completions/exercises eagerly loaded. History indexes and aggregates are built in one pass, candidate scoring uses in-memory lookups, then candidates are sorted. For `E` exercises and `H` personal history rows the main ranking phase is approximately `O(E + H)`, followed by `O(E log E)` sorting. Cold start may additionally scan aggregate completion records once. This is an adaptive scoring/exploration algorithm, not a trained machine-learning model.

## Verification

Commands:

```bash
cd backend
python -m venv venv
./venv/bin/pip install -r requirements-dev.txt
./venv/bin/python -m pytest -q

cd ../frontend
npm install
npm run test -- --run
npm run build
```

Final clean-environment results:

- Backend: `71 passed`, one third-party Starlette/httpx deprecation warning.
- Frontend: `27 passed` across six test files.
- Production build: passed; Vite transformed 101 modules.

The backend adaptive test module contains 22 test functions/cases (including parametrized cases) covering all 41 requested feedback, eligibility, scoring, exploration, workflow, and RBAC checks. Tests use isolated in-memory SQLite databases and never modify `mindpath.db`.

## Known limitations

- The algorithm is deliberately transparent and configuration-driven; it is not AI/ML and does not infer medical contraindications.
- Diagnosis, approach, restrictions, and contraindication labels are clinician-managed project fields rather than a medical ontology.
- Global fallback is a small local-practice aggregate tie-break, not a population model.
- Confidence measures evidence sufficiency, not treatment efficacy or certainty.
- Automatic assignment expiration and multi-site configuration are outside this checkpoint.

## Manual professor demo

1. Start backend: `cd backend && source venv/bin/activate && uvicorn app.main:app --reload --port 8000`.
2. Start frontend in another terminal: `cd frontend && npm run dev`.
3. Sign in as `therapist1@mindpath.test` / `MindPath123!`, open Luca Ferri, then **Adaptive care plan**.
4. Click **Preview recommendations**. Point out no assignment is created, the eligibility exclusion count, Graduated Worry Exposure, confidence, explanation, and expandable component scores.
5. Click **Generate for review**, approve a recommendation, and show that approval alone does not assign it. Click **Assign exercise** and show the linked active assignment.
6. Sign in as `patient1@mindpath.test`, open **My Exercises**, mark the exercise started, then complete it with mood before/after, helpfulness, perceived difficulty, and a note. Refresh to show persistence.
7. Return as therapist 1 and preview again to demonstrate the new feedback entering the history summary and score evidence.
8. Sign in as therapist 2 and view Giulia to demonstrate simpler DBT ranking after difficult skips; sign in as therapist 3 and view Matteo to show the `LOW`-confidence initial-care-profile cold start.
9. Sign in as `admin1@mindpath.test`, open **Exercise catalogue**, and show optional eligibility configuration plus access to any patient's recommendation history.
10. Attempt a care-plan URL as a patient or another therapist to demonstrate backend 403/safe-404 enforcement; show manual assignment still exists alongside adaptive recommendations.
