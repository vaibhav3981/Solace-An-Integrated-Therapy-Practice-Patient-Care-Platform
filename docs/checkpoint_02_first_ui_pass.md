# Checkpoint 2 — First UI Pass

## What was built
A React + Vite frontend (`frontend/`) wired to the backend from Checkpoint 1:
- **Design system** (`src/styles/globals.css`): a clinical-but-warm palette (deep teal anchor, warm sand background, sage = positive, clay = risk — reserved for actual warning states only), Fraunces/Inter/IBM Plex Mono type pairing.
- **Signature visual — "Tideline"** (`src/components/Tideline.jsx`): both mood and session-sentiment scores are drawn as a marker riding a soft wave baseline, rather than a generic progress bar. This embodies the product's core idea — tracking a value drifting over time — and will be reused later for the risk-score trend once the relapse early-warning algorithm is built.
- **Pages:** Dashboard (caseload/appointment overview), Patients (list + create + detail with mood logging and session notes), Therapists (list + create), Appointments (list + schedule), Groups (placeholder — will be populated once cohort formation is built).
- **API client** (`src/lib/api.js`): thin fetch wrapper over the backend's REST endpoints, proxied through Vite dev server (`/api/*` → `127.0.0.1:8000`).

## Why this is still "just CRUD + 3rd party" at the UI level
This UI pass only exposes what Checkpoint 1 built: create/read patients, therapists, appointments, mood logs, session notes (with live sentiment scoring shown via the Tideline). No complex algorithm output is displayed yet because none has been built — the Groups page explicitly says so, rather than faking data.

## Verified working
- `npm install && vite build` completes with no errors (45 modules, ~58KB gzipped bundle).
- Manually smoke-tested locally in dev mode against the Checkpoint 1 backend: creating a therapist, patient, and appointment all render correctly, and creating a session note visibly updates the sentiment Tideline.

## Next checkpoint
Complex Feature #1 — **Smart Therapist Matching**. This will add a new endpoint + `algorithms/matching.py`, and a "Run matching" action in the UI that assigns unassigned patients to therapists and shows the reasoning.
