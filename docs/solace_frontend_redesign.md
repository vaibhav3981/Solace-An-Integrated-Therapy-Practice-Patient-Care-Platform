# Solace frontend redesign

## Product identity

The visible product brand is **Solace** with the tagline **Mind. Balance. Thrive.** Internal backend identifiers remain MindPath where changing them would risk API, storage, event, database, or deployment compatibility.

The redesign is a React/HTML interface. The supplied reference image is not used as a background and no interface text is baked into imagery.

## Baseline

Before visual changes:

- Backend: 88 tests passed; one third-party Starlette/httpx deprecation warning.
- Frontend: 42 tests passed across 8 files.
- Vite production build: passed with 103 transformed modules.
- npm audit: zero vulnerabilities.

## Supplied asset inventory

- Brand: `brand/solace-mark.svg`
- Mood characters: great, good, okay, low, and overwhelmed
- Group artwork: anxiety, depression, OCD, and generic
- Mascots: alert, breathing, calm, and insight
- Decoration: low-contrast night speckles
- Theme: approved Solace night tokens
- Reference: night dashboard target, used only as visual guidance

All assets remain under `frontend/public/assets/solace` and were not overwritten.

## Implementation

- Near-black shell with charcoal/midnight panels, restrained borders and shadows.
- Teal, blue, amber, orange, sage, and occasional purple accents.
- Live Solace wordmark/tagline with the supplied SVG mark.
- Role-aware navigation with inline accessible icons and unchanged route restrictions.
- Sticky clinician top bar, responsive navigation, skip link, strong focus states, reduced-motion support, and horizontal containment for dense tables.
- Redesigned login and registration surfaces using supplied mascots.
- Admin and therapist dashboards use real patient, therapist, and appointment API data with role-specific quick actions.
- Patient dashboard uses warmer care language and direct links to mood, exercises, and appointments.
- Mood check-in uses five illustrated, keyboard-accessible choices that still submit valid numeric `MoodLog` scores to the existing API.
- Therapy group cards select supplied artwork from the real diagnosis focus while cohort preview/commit behavior remains unchanged.
- Existing forms, tables, charts, empty states, alerts, and clinical boundary notices inherit the night design system.

## Functional preservation

No backend file, endpoint, database model, migration, RBAC rule, algorithm, or environment variable was changed. Existing SQLite data was not deleted or recreated.

The following implementation hashes were recorded before the redesign and rechecked afterward:

- Smart matching
- Intake screening
- Cohort formation
- Adaptive care plan
- Personalized risk monitoring algorithm/service
- Sentiment service
- Video-link service

## Verification

```bash
cd backend
./venv/bin/python -m pytest -q

cd ../frontend
npm install
npm run test -- --run
npm run build
npm audit
```

Final results:

- Backend: 88 tests passed; one third-party deprecation warning.
- Frontend: 47 tests passed across 10 files.
- Vite build: passed with 106 transformed modules.
- npm audit: zero vulnerabilities.

The additional tests cover illustrated mood submission, live Solace branding, role-restricted navigation, and diagnosis-aware group artwork.
