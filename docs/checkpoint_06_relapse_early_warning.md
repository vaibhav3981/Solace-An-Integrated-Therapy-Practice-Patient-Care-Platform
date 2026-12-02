# Checkpoint 06 — Personalized Relapse Early-Warning System

## Purpose and safety boundary

MindPath now includes a personalized multi-signal early-warning algorithm that detects meaningful changes from each patient's own historical baseline and presents explainable risk signals for clinician review.

It is not a medical diagnostic model, guaranteed relapse predictor, suicide/self-harm predictor, emergency service, or replacement for professional judgment. UI/API language uses “risk signal,” “meaningful change from personal baseline,” “requires clinician review,” and “insufficient data.” No action is automatically taken beyond creating an internal clinician workflow alert.

## Baseline inspection and verification

The existing project already contained a minimal `RiskScore` scaffold with patient, numeric score, JSON-text `contributing_factors`, and calculation time. No router, personalized formula, alert workflow, scheduler, or clinician risk UI existed. Existing `MoodLog`, VADER-derived `SessionNote.sentiment_score`, and `Appointment.status` records were reused without changing their meaning.

Clean baseline before this checkpoint:

- Backend: 71 passed; one third-party Starlette/httpx deprecation warning.
- Frontend: 27 passed across six files.
- Vite production build: passed, 101 modules.
- npm audit: zero vulnerabilities.

Smart Matching, Intake Screening, Cohort Formation, and Adaptive Care Plan algorithm/approval source files and formulas were not modified.

## Versioned configuration and windows

All numbers live in `RELAPSE_WARNING_V1` in `backend/app/algorithms/relapse_early_warning.py`. Algorithm version: `relapse-early-warning-v1`.

- Recent window: latest 14 days, ending at calculation time.
- Baseline window: preceding 60 days; it excludes the recent window.
- Future records and records older than the baseline start are excluded.
- All internal comparisons normalize timestamps to UTC. Existing SQLite-naive timestamps are interpreted as UTC.
- Signal weights: mood 0.45, sentiment 0.30, attendance 0.25. Startup validation requires their sum to equal 1.0.

For calculation time `T`:

```text
recent_start   = T - 14 days
baseline_start = recent_start - 60 days
baseline       = [baseline_start, recent_start)
recent         = [recent_start, T]
```

## Mood deterioration

Minimum evidence is four baseline and two recent valid mood records. Values outside 1–10, non-finite values, future rows, and exact duplicate timestamp/value observations are excluded and reported as data-quality evidence.

```text
baseline_mean = mean(valid baseline mood)
recent_mean   = mean(valid recent mood)
baseline_sd   = population standard deviation

mood_z = max(0, (baseline_mean - recent_mean)
                / max(baseline_sd, 1.0))

mood_signal = clamp(mood_z / 3, 0, 1)
```

Thus z=0 maps to 0, z=1 to approximately 0.333, z=2 to approximately 0.667, and z>=3 to 1. Improvement never creates negative risk.

## Session-note sentiment deterioration

Only the already stored VADER compound value is used. Notes are not resent to a service. Raw note text is never copied into a risk explanation, alert, dashboard, or risk log.

Minimum evidence is three baseline notes with valid sentiment and one recent valid note. Missing sentiment remains missing—not neutral—and is counted in data-quality evidence.

```text
sentiment_z = max(0, (baseline_sentiment_mean - recent_sentiment_mean)
                     / max(baseline_sentiment_sd, 0.15))

sentiment_signal = clamp(sentiment_z / 3, 0, 1)
```

Valid VADER values are -1 to +1. Stable/improving sentiment maps to zero deterioration.

## Attendance deterioration

Events are scored as:

```text
COMPLETED = 0.0
CANCELLED = 0.4
NO_SHOW   = 1.0
```

Future appointments are ignored. Past `SCHEDULED` appointments are not converted to no-shows; they are reported as data-quality issues. Minimum evidence is three baseline final events and one recent final event.

```text
baseline_event_rate = mean(baseline event values)
recent_event_rate   = mean(recent event values)

attendance_signal = clamp(max(0,
    recent_event_rate - baseline_event_rate), 0, 1)
```

The explanation also includes baseline/recent counts and recent completed, cancelled, and no-show counts.

## Missing evidence and combined score

An unavailable signal has `normalized_signal: null`, an explicit reason, and no contribution. It is not silently treated as healthy. Available weights are renormalized:

```text
effective_weight(signal) = configured_weight(signal)
                           / sum(configured weights of available signals)

combined_score = Σ(normalized_signal × effective_weight)
```

For example, if sentiment is unavailable, mood becomes `0.45 / 0.70 = 0.642857` and attendance becomes `0.25 / 0.70 = 0.357143`. If every signal is unavailable, the API returns `risk_score: null` and `risk_level: INSUFFICIENT_DATA`. The legacy database score column remains non-null, so such rows use an internal compatibility sentinel of 0; API/history serialization always converts it back to null using the explicit level.

Numerical results and components are finite, clamped to 0–1, and deterministic for identical records, configuration, and calculation time.

## Risk level and confidence

Risk levels are restrained and non-diagnostic:

```text
INSUFFICIENT_DATA: no available signal
LOW:               0.00 <= score < 0.30
ELEVATED:          0.30 <= score < 0.60
HIGH:              0.60 <= score <= 1.00
```

Confidence is evidence sufficiency, separate from risk:

- LOW: zero/one sufficient signal, including a high score supported by only one source.
- MODERATE: at least two sufficient signals.
- HIGH: all three signals available and every baseline has at least 1.5 times its configured minimum records.

This allows “HIGH risk signal — LOW confidence” when the change is large but evidence is limited.

## Worked numerical example

```text
Mood signal
Normalized deterioration: 0.80
Configured/effective weight: 0.45
Contribution: 0.80 × 0.45 = 0.360

Sentiment signal
Normalized deterioration: 0.65
Configured/effective weight: 0.30
Contribution: 0.65 × 0.30 = 0.195

Attendance signal
Normalized deterioration: 0.40
Configured/effective weight: 0.25
Contribution: 0.40 × 0.25 = 0.100

Combined score = 0.360 + 0.195 + 0.100 = 0.655
Risk level = HIGH
Confidence = MODERATE (example evidence counts support two signals strongly,
not all three at the HIGH-confidence requirement)
```

## Explainability and privacy

Every stored score keeps algorithm version, score/level/confidence, exact windows, effective weights, aggregate baseline/recent means/deviations/counts, normalized signals, contributions, data-quality messages, and a restrained summary. It never stores an additional copy of note content.

Risk monitoring assumes the existing `data_processing` consent covers clinician-side quality/safety monitoring within this course project. It does not disclose results to patients. A production deployment would require practice/legal review of consent language and retention policy.

Sanitized background logs contain only a generic failure message; exception text and clinical content are omitted. Scheduler job names contain no patient information.

## Persistence and migration

The safe additive SQLite migration preserves all existing `risk_scores` and adds nullable/default-safe fields:

- level, confidence, algorithm version;
- baseline/recent window timestamps;
- summary;
- generating user and generation source.

The existing `contributing_factors` JSON column is reused for the structured explanation rather than introducing a conflicting duplicate.

New `risk_alerts` stores patient/score links, level, `OPEN/ACKNOWLEDGED/RESOLVED/DISMISSED`, creation and acknowledgement/resolution users/times/notes, prior level, and exact trigger reason. Alert records are never deleted by workflow actions.

Generation sources are `MANUAL`, `EVENT_TRIGGER`, `SCHEDULED`, and `BACKFILL`.

## Alert rules

A score is always stored, but an alert is created only for:

1. crossing from LOW/INSUFFICIENT into ELEVATED;
2. crossing into HIGH;
3. remaining HIGH while increasing by at least 0.15;
4. a closed condition becoming elevated again after returning low.

A stronger HIGH crossing is not hidden by a recent lower-level alert. Duplicate open/acknowledged alerts for the same patient/level are suppressed. The same-level cooldown is 24 hours. Acknowledgement stores user/time and optional note. Resolve and dismiss require a two-character-or-longer follow-up/reason and preserve history.

## API and RBAC

`/risk-monitoring` provides patient preview/compute/latest/history, admin recompute-all, scoped overview/alerts, and alert detail/acknowledge/resolve/dismiss.

- Preview performs no writes and creates no alerts.
- Compute stores history and evaluates transitions.
- Recompute-all is admin-only, pages through active patient IDs, commits per patient, and continues after sanitized individual failures.
- Admins access all active patients and alerts, including dismissal when a signal is not actionable or is caused by data quality.
- Therapists access only assigned patients and scoped alerts; they may acknowledge or resolve them, and guessed foreign IDs return safe 404.
- Patients receive 403 and have no risk navigation.
- Unauthenticated requests receive 401.

## Event-triggered and scheduled monitoring

Mood creation, therapist session-note creation, and appointment changes into COMPLETED/CANCELLED/NO_SHOW first commit their source record, then queue `EVENT_TRIGGER` recomputation with FastAPI `BackgroundTasks`. The wrapper opens its own database session and catches failures, so risk processing cannot roll back the successful clinical operation.

The application lifespan starts one non-blocking in-process scheduler task in the serving process. The development reloader supervisor does not execute application lifespan, and a per-process guard prevents a second task. Configuration:

```text
MINDPATH_RISK_SCHEDULER_ENABLED=true|false   (default true)
MINDPATH_RISK_SCHEDULER_INTERVAL_SECONDS=21600 (default six hours, minimum 60)
```

Tests set the enabled flag to false before importing the application. One patient failure does not stop the batch. Alert deduplication applies equally to scheduled runs.

The in-process scheduler is suitable for the course-project deployment. A production multi-instance deployment would move scheduled jobs to a dedicated worker or distributed task queue.

## Frontend

The clinician-only `/risk-monitoring` dashboard provides open/elevated/high/acknowledged/resolved/insufficient/recently-changed counts, last scheduler-run time, patient and alert cards, risk/alert/confidence/therapist/date filters, scoped therapist results, and admin recompute-all.

`/patients/:id/risk-monitoring` provides latest score and separate confidence, baseline/recent windows, three signal cards, data sufficiency/quality, preview/recompute, alert workflow, and chronological history.

The dependency-free SVG history chart has fixed dimensions, 30%/60% threshold references, SVG title tooltips, invalid-value filtering, safe empty and one-record states, and an accessible textual value list. The existing application error boundary provides a final render fallback.

No raw session-note text appears in either risk page or its test fixtures.

## Seed scenarios

Stable emails/names and source markers avoid fixed IDs and duplicate data:

- Rina Stable: mood around 5 in both windows, stable/improving sentiment, completed appointments → LOW.
- Dario Mood Change: baseline mood around 7–8 and recent mood exactly 5, with stable other signals → ELEVATED, driven by mood.
- Marta Multi Signal: mood 7→3, sentiment +0.40→-0.40, recent no-show and cancellation → HIGH from all three signals.
- Ivo Insufficient Data: one mood, no notes, one appointment → INSUFFICIENT_DATA.

Rina and Dario have the same recent mood average (5) but different personal baselines, directly demonstrating personalization. One initial `BACKFILL` score per demo patient makes the dashboard immediately usable; repeated seed runs do not duplicate it.

## Performance

For one patient, the service makes one bounded query each for mood, sentiment, and attendance. The algorithm aggregates in linear passes: `O(M + S + A)`. Recompute-all pages active patient IDs in batches of 50 and its work is proportional to total relevant clinical records. It never loads all patients' clinical records into one structure.

This is a personalized multi-signal anomaly and trend-detection algorithm, not machine learning.

## Verification

```bash
cd backend
rm -rf venv
python -m venv venv
./venv/bin/pip install -r requirements-dev.txt
./venv/bin/python -m pytest -q

cd ../frontend
rm -rf node_modules
npm install
npm run test -- --run
npm run build
npm audit
```

Final clean results:

- Backend: 88 passed; one third-party Starlette/httpx deprecation warning.
- Frontend: 42 passed across eight files.
- Production build: passed, 103 modules.
- npm audit: zero vulnerabilities.

The new backend module collects 17 focused unit/integration cases with assertions covering the requested mood, sentiment, attendance, personalization, combined-score, confidence, preview/persistence, alert, trigger, scheduler, and RBAC behaviors. Existing regression coverage remains green.

## Known limitations

- This is a transparent baseline-change heuristic, not a diagnosis or trained predictive model.
- Cancellation ownership is unavailable, so cancellation is conservatively weighted 0.4.
- Exact duplicate timestamp/value mood records are deduplicated; semantically duplicated entries at different timestamps cannot be identified reliably.
- The course scheduler is single-process infrastructure, not horizontally scalable.
- The current SQLite schema retains the legacy non-null numeric score column; explicit `INSUFFICIENT_DATA` records serialize their internal sentinel as API null.
- Exercise adherence is intentionally excluded from v1 scoring and may become non-scoring context or a future reviewed signal.
- No emergency outreach or automated treatment action is performed.

## Manual professor demo

1. Start backend: `cd backend && source venv/bin/activate && uvicorn app.main:app --reload --port 8000`.
2. Start frontend separately: `cd frontend && npm run dev`.
3. Sign in as `admin1@mindpath.test` / `MindPath123!` and open **Risk monitoring**.
4. Compare Rina Stable (LOW), Dario Mood Change (ELEVATED from mood), Marta Multi Signal (HIGH from all signals), and Ivo Insufficient Data.
5. Open Dario and compare baseline/recent mood, confidence, effective contribution, score history, and explanation; point out that Rina has the same recent mood average but no personalized decline.
6. Open Marta, inspect all three contributions and the alert trigger, then acknowledge it. Resolve it with a short follow-up note and show that history remains.
7. Use **Preview signal** and explain that it changes nothing; use **Recompute and store** and show a new history point without duplicate alert spam.
8. Return to the dashboard, exercise risk/alert/confidence/therapist/date filters, then run admin **Recompute active patients**.
9. Sign in as `therapist1@mindpath.test` and show that only that therapist's caseload/alerts are returned. Attempt another therapist's patient ID to demonstrate safe 404.
10. Sign in as a patient and demonstrate that risk routes/navigation are unavailable and direct API access returns 403.
11. As a therapist, add a session note or mark an appointment final; explain that the source commits first and background recalculation cannot undo it.
12. Show API documentation and the stored structured breakdown, emphasizing that raw note text never appears in risk results.
