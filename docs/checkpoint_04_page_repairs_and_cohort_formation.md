# Checkpoint 04 — Page repairs and cohort formation

## Blank-page diagnosis and repairs

The supplied Vite trace showed the reproducible project-level white-screen cause: the frontend imported `react-router-dom` while the installed package was `react-router`, so Vite could not transform `App.jsx` and React never mounted. The current source had already moved to `react-router`; a clean `node_modules` install confirmed that dependency/build issue is gone.

Two page-specific failure paths also had no containment:

- `/therapists` assumed both parallel API results were arrays and rendered no initial loading state. A rejected or malformed response could reach `.filter()`, `.map()`, or `.length` without normalization, and there was no route error boundary. `Therapists.jsx` now normalizes the roster, safely handles null CSV fields and JSON availability, and renders loading, success, empty, API/authorization, validation, saving, deletion, and linked-data conflict states. Login/password administration remains on `/staff`; `/therapists` edits clinical profile fields only.
- `/mood` dereferenced `user.patientId` before an explicit authentication-ready state, assumed the API returned an array, and used `.at()` during render. A missing patient link, malformed response, or incompatible runtime could throw before fallback UI appeared. `Mood.jsx` now waits for authentication, handles missing linkage, normalizes numeric scores and timestamps, sorts chronologically, supports zero/one/many entries, and renders loading, empty, API error, validation, submission, average, latest change, and text/chart fallback states. The create endpoint derives the patient ID from the JWT-linked account; a client-supplied different ID is rejected.

`AppErrorBoundary.jsx` wraps the authenticated outlet. Unexpected render errors show a safe “Something went wrong” panel with retry/reload actions; development builds log the underlying exception without displaying clinical details. `lib/errors.js` supplies reusable handling for 401, 403, 404, 409, 422, 500, and network failures.

## Cohort eligibility and clinical boundary

A patient enters the formation pool only when all of these are true:

- `is_active` is true.
- `group_therapy_opt_in` is true.
- the latest `ConsentRecord` with type `group_therapy` is granted.
- `group_therapy_suitable` is true; this is a separate clinician decision and is never inferred from diagnosis.
- at least one canonical availability slot remains after existing group bookings.
- the patient is not already in an incompatible or full group.

No demographic attributes participate. These rules and the compatibility matrix are course-project configuration, not medical authority; production use requires clinical-governance review.

## Diagnosis and severity configuration

The named `DIAGNOSIS_COMPATIBILITY` matrix allows:

- identical diagnoses at `1.0`;
- anxiety–OCD at `0.75`;
- anxiety–depression at `0.65`;
- trauma/PTSD only with trauma/PTSD;
- bipolar only with bipolar;
- `OTHER` only with explicitly configured `OTHER`.

Unlisted pairs are incompatible (`0.0`) and are never relaxed. Severity is ordinal (`MILD=1`, `MODERATE=2`, `SEVERE=3`); the default maximum distance is one and is configurable from zero to two. The algorithm never changes stored diagnosis or severity.

## Availability format

`app/utils/availability.py` is the single parser/serializer for patients, therapists, groups, the seed, schemas, algorithm, and tests. Availability is a JSON array of `DDD_HH:MM` values such as `MON_09:00`. It normalizes case/whitespace, validates weekday and 24-hour time, rejects malformed data, removes duplicates, and serializes in weekday/time order. Frontend therapist, patient, and group forms use a canonical slot selector instead of free-form text.

## Scoring and deterministic graph clustering

Each hard-compatible patient pair receives:

```text
score = diagnosis × 0.45
      + shared-availability ratio × 0.25
      + severity compatibility × 0.20
      + care-approach compatibility × 0.10
```

The availability ratio is shared slots divided by the smaller availability set and is never positive with no shared slot. Equal severity scores higher than adjacent severity. Equal preferred approaches score `1.0`, different approaches `0.0`, and a missing preference uses the documented neutral value `0.5`. Every proposal returns aggregate and pairwise component breakdowns.

Eligible patients become graph nodes; edges exist only for pairs satisfying diagnosis, severity, and shared-slot constraints. The seed is chosen by highest strong-edge degree, then edge-score sum, then patient ID. The highest-average compatible candidate is added iteratively, with all-member common availability recomputed after each addition. Growth stops at capacity or when no valid candidate remains. Under-minimum components are returned unmatched. All ordering and final tie-breaks are deterministic.

## Therapist and existing-group selection

For each new cohort/common slot, therapists must support the diagnosis focus, be available, remain below the configured group-load limit, and have no group collision at that slot. Ranking uses diagnosis coverage, shared approach suitability, lowest group load, lowest patient-caseload ratio, and therapist ID as the final tie-break.

Existing groups are never deleted or restructured. Preview records `KEEP_UNCHANGED` for each group and can propose `ADD_TO_EXISTING` when consent, suitability, diagnosis, severity, capacity, therapist, and weekly-slot constraints remain valid. It can also create a new group or leave a patient unmatched. Remove/move/merge operations remain manual future work.

## Preview, commit, audit, and migration

Admin-only endpoints are:

```text
POST /cohort-formation/preview
POST /cohort-formation/run
GET  /cohort-formation/runs
GET  /cohort-formation/runs/{run_id}
```

Preview calculates proposals and stores an explainability audit marked `PREVIEW`; it creates no groups or memberships and changes no patient. Run accepts preview proposal IDs, reloads stored parameters, recalculates current server-side scores/eligibility, compares stable proposal fingerprints, and rejects stale proposals. Selected create/add actions and their committed audit are written in one transaction; any failure rolls back the whole run. Client-supplied scores are never trusted.

Audit tables are `CohortFormationRun`, `CohortProposal`, and `CohortProposalMember`, containing algorithm version, parameters, creator/time, quality/status/summary, diagnosis/severity/slot/therapist/capacity/action, component breakdowns, members, contributions, explanations, and created/target group references.

The additive SQLite migration adds `group_therapy_opt_in=false`, `group_therapy_suitable=false`, and `is_active=true` to legacy patient tables and the existing-group audit reference when needed. It preserves all rows and never deletes or recreates `mindpath.db`.

## Seed scenarios

The idempotent seed preserves the nine core login accounts and adds stable-email clinical demo rows for three anxiety patients sharing `MON_10:00`, two depression patients sharing `TUE_14:00`, one no-shared-slot patient, one opted-out patient, one not-suitable patient, and one incompatible trauma patient. Core therapist availability demonstrates eligible and unavailable choices, and existing manual care groups remain preserved. Numeric IDs are discovered after email-based upserts.

## Verification

Clean environments were recreated before final verification:

```bash
cd backend
python -m venv venv
./venv/bin/pip install -r requirements-dev.txt
./venv/bin/python -m pytest -q
# 49 passed, 1 dependency deprecation warning

cd frontend
npm install
npm run test -- --run
# 3 files, 12 tests passed
npm run build
# Vite production build passed; 99 modules transformed
```

`npm install` reported zero vulnerabilities. `.nvmrc`, `package.json`, and `README.md` agree on Node 22.12+ and pin development to 22.13.1. Live smoke checks returned API root `200`, admin login `200`, therapist roster `200`, cohort preview `200` with two demo proposals, login page `200`, and Vite application module `200`.

Tests cover all requested cohort constraints, deterministic tie-breaking, preview non-mutation, atomic stale-run rejection, create/add commits, audit history, admin RBAC, manual-group preservation, availability normalization/migration, and therapist/mood blank-page states.

## Smart Matching confirmation and limitations

`backend/app/algorithms/matching.py`, its weights, eligibility, tie-breaks, records, specialties, assignment behavior, and frontend workflow were not edited. Regression coverage confirms the existing depression/CBT score (`1.0`), therapist-ID tie result, endpoint persistence, and admin-only access. A guard test fails if cohort formation calls individual Smart Matching, and cohort commits do not change `Patient.therapist_id`.

Known limitations: the compatibility matrix requires clinical validation; destructive existing-group restructuring is intentionally unsupported; therapist group capacity is currently a run parameter rather than a persisted workload policy; preview audits accumulate by design; and the frontend uses an accessible native SVG/text trend rather than a specialized chart package.
