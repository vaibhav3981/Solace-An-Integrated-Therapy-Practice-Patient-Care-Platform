# Checkpoint 08 — Workflow clarity and limits

This checkpoint adds enforcement and missing workflow controls around the existing Adaptive Care Plan and Risk Monitoring systems. It does not change the Adaptive Care ranking formula or the Risk Monitoring thresholds, weights, windows, dynamic reweighting, or confidence rules.

## Mood limit

Patients may create at most two mood logs in one UTC calendar day. `POST /mood-logs/` counts that authenticated patient's records from UTC midnight (inclusive) to the next UTC midnight (exclusive) before inserting. A third request returns `409 Conflict`; it creates no mood row and schedules no risk recomputation. Historical days that already contain more than two entries are retained.

The server must enforce this rule because disabled browser controls can be bypassed, stale tabs can race, and an API client can call the route directly. The patient UI mirrors the authoritative rule with `0 / 2`, `1 / 2`, or `2 / 2` status, disables every submission control at the limit, and refreshes after a server-side 409.

## Adaptive Care

The existing algorithm remains a clinician decision-support workflow:

1. Hard eligibility rules run before scoring.
2. Preview recalculates without persistence.
3. Generate creates auditable proposed recommendations.
4. Approval records clinical review but does not assign an exercise.
5. Assignment remains a separate, explicit action and requires approval.

Manual exercise assignment remains independent from Adaptive Care consent.

The patient My Exercises page now manages the existing accepted consent records. New grants use the purpose-specific `adaptive_care_plan` type. The current state follows the existing latest-record-per-type semantics; withdrawal revokes any currently granted accepted Adaptive Care/data-processing record. Only the patient may change consent. Clinicians may only view scoped consent data.

The clinician Care Plan page shows the preferred approach as read-only primary context and allows explicit secondary `target_approaches` choices. The available choices come from the assigned therapist's configured approaches. The existing Patient PATCH route now permits an assigned therapist to change only `target_approaches`; all other therapist PATCH fields remain forbidden. Both therapist and admin updates are validated server-side against the assigned therapist's approaches.

Preview now includes an Eligibility review with aggregate blockers and an expandable exercise-to-reasons audit. Eligibility is not weakened to produce a result.

Armin Van Diesel's read-only verification returned zero eligible exercises because he has no accepted Adaptive Care consent, no secondary target approach, no Psychodynamic exercise in the catalogue, and other exercises also fail diagnosis/difficulty gates. This is an eligibility/configuration outcome, not a ranking failure. No Armin-specific logic or automatic data update was added.

## Risk Monitoring

The unchanged calculation configuration uses:

- 60-day baseline followed by a 14-day recent period.
- Base weights: mood 45%, session-note sentiment 30%, attendance 25%.
- Mood minimums: baseline 4, recent 2.
- Sentiment minimums: baseline 3, recent 1.
- Attendance minimums: baseline 3, recent 1.
- Dynamic reweighting across whichever signals have sufficient evidence.
- LOW confidence for one available signal, MODERATE for at least two, and HIGH only when all three have the configured stronger baseline depth.

The response now contains a read-only `requirements` structure derived directly from `RELAPSE_WARNING_V1`. The frontend combines these requirements with actual signal counts to show Evidence readiness. Many entries created today can add recent evidence, but cannot manufacture observations in the preceding baseline window. Past appointments still marked `SCHEDULED` are not attendance outcomes.

`risk_score: null` is never coerced to zero. Only genuine finite numeric scores are charted. Insufficient-data calculations remain in the complete audit list and are described as `No numerical signal — insufficient evidence`; the UI also summarizes how many stored calculations have no numerical chart value.

Preview remains read-only: it writes no RiskScore, creates no RiskAlert, and does not alter history. A distinct Current read-only preview compares level, numerical signal availability/value, confidence, contribution changes, and evidence counts with the latest stored calculation. Closing it restores the stored-summary-only view. `Recompute and store` remains the explicit persistence action.

## UI

The login supporting sentence is now:

> A calmer space to understand progress, stay connected to care, and take the next step at your own pace.

The right panel uses grid rows for independent copy and mascot regions. The mascot is no longer absolutely positioned over text and scales within its own lower-right grid area before the existing mobile breakpoint hides the aside.

Mood and Risk charts now share `ChartAxisLabels`. First, optional middle, and last labels use the same plot inset percentages as their SVG coordinates. A single point and label are centered. The non-essential middle threshold label is hidden on small screens, while accessible chart/axis descriptions remain available.

## Verification

Baseline before this checkpoint:

- Backend: 88 passed (one third-party Starlette/httpx deprecation warning).
- Frontend: 47 passed across 10 files.
- Production build: passed, 106 modules transformed.

Final verification:

- Backend: 93 passed (the same third-party deprecation warning).
- Frontend: 55 passed across 11 files.
- Production build: passed, 107 modules transformed.

The real `backend/mindpath.db` was never deleted or migrated by this checkpoint. Armin verification was read-only.
