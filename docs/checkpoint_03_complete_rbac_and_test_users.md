# Checkpoint 3 — Complete RBAC and test users

## Starting point and gaps

MindPath already had its clinical models, CRUD routers, matching algorithm, VADER sentiment integration, video-link stub, JWT helpers, login UI, protected React routes, and role-specific navigation. The main security gap was that frontend visibility was doing most of the work: only `/auth/me` required a bearer token, public registration accepted privileged roles, and clinical queries were not scoped to the logged-in profile.

## Authorization matrix

| Area | Admin | Therapist | Patient |
|---|---|---|---|
| Patients | Full registry CRUD and assignment | Assigned caseload, read only | No registry access |
| Therapists/users | Full account administration | Own profile only | No access |
| Matching | Run and view history | Forbidden | Forbidden |
| Appointments | All | Own sessions; schedule assigned patients | Own sessions, read only |
| Session notes | All clinical records | Assigned patients only | Always forbidden |
| Mood | Read all | Read assigned patients | Read/create own |
| Exercises | Catalogue and assignments | Catalogue and assigned-patient assignments | Catalogue, own assignments/completions |
| Groups | Full management and membership | Own groups and membership | Forbidden |
| Billing | Full | Forbidden | Forbidden |
| Consent | Read all | Read assigned patients | Read/create/update own |

## Implementation

- `deps.py` now centralizes safe patient, appointment, group, and assignment ownership lookups. Direct cross-owner access returns a safe 404 where appropriate.
- Public `/auth/register` is patient-only. Admins create linked admin, therapist, or patient accounts transactionally through `/users`; failed profile creation rolls back the whole account.
- Every business operation has JWT security. Therapist and patient list queries filter by authenticated profile IDs in SQL, not after serialization.
- Therapist deletion and other unsafe destructive operations return `409 Conflict` when clinical dependencies remain.
- Exercise assignment responses expose persisted completion fields, and mood/completion ratings have bounded Pydantic validation.
- Group update and membership add/remove APIs support the complete admin workflow.
- The React UI preserves the existing design while adding patient assignment/editing, linked therapist-account management, group membership management, persisted exercise state, accessible mood trends, and friendly API errors.

## Development users and seed

`python -m app.seed_test_data` creates or refreshes three admins, three linked therapists, and three linked patients using email-based upserts. It also adds appointments, mood history, VADER-scored notes, exercises, assignments, groups, membership, billing, consent, and video links. It is manual and never runs from `main.py`. See `docs/test_accounts.md`.

## Tests

```bash
cd backend
source venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q
```

Result: **26 passed**. Tests use `MINDPATH_DATABASE_URL=sqlite://` with a shared in-memory pool, so the development `mindpath.db` is never touched.

Frontend verification:

```bash
cd frontend
npm install
npm run build
```

Result: Vite production build succeeded (93 modules transformed).

## Known limitations

- Public patient self-registration is intentionally basic; production deployments should add email verification, password reset, rate limiting, and invitation policies.
- SQLite and the deterministic video URL stub remain development choices.
- The installed Starlette TestClient emits one upstream deprecation warning recommending its future `httpx2` integration.

RBAC remains a supporting boundary around MindPath’s clinical, scheduling, sentiment, exercise, group, billing, and matching capabilities; it does not replace or remove them.
