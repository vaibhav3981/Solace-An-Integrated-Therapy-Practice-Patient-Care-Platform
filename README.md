# MindPath — Integrated Therapy Practice & Patient Care Platform

Software Engineering course project. See `docs/` for phase-by-phase checkpoint documentation.

## Project structure
```
mindpath/
├── backend/          FastAPI + SQLAlchemy REST API
│   └── app/
│       ├── models.py       DB models (Data/CRUD layer)
│       ├── schemas.py      Pydantic request/response schemas
│       ├── routers/        REST endpoints per entity
│       ├── services/       3rd-party integrations (sentiment, video)
│       └── algorithms/     Intake, individual matching, and cohort formation
├── frontend/          React + Vite UI
└── docs/               Checkpoint documentation per build phase
```

## Requirements
- Python 3.10+
- Node.js 22.12+ (`.nvmrc` pins 22.13.1; run `nvm use` from the project root)

## Setup & launch

### 1. Backend
```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
python -m app.seed_test_data     # optional, idempotent development data
python -m pytest -q
uvicorn app.main:app --reload --port 8000
```
Backend runs at **http://127.0.0.1:8000**. Interactive API docs (Swagger UI) at **http://127.0.0.1:8000/docs**.

The first run auto-creates `mindpath.db` (SQLite) — no manual DB setup needed. To switch to PostgreSQL later, only `backend/app/database.py`'s connection string needs to change (the ORM code is already Postgres-compatible).

### 2. Frontend
In a separate terminal:
```bash
cd frontend
npm install
npm run test -- --run
npm run dev
```
Frontend runs at **http://127.0.0.1:5173** and proxies `/api/*` requests to the backend on port 8000 (configured in `vite.config.js`).

### 3. Open the app
Visit **http://127.0.0.1:5173** — you should see the MindPath dashboard. Add a therapist, then a patient, then schedule an appointment to try the full flow. Session notes trigger real-time sentiment scoring via the pretrained VADER model.

## Current status
- ✅ Full CRUD data layer (patients, therapists, appointments, session notes, mood logs, exercises, groups, consent, billing)
- ✅ 2 of several 3rd-party integrations wired in (sentiment analysis — real model; video conferencing — stubbed)
- ✅ JWT authentication and server-enforced Admin/Therapist/Patient RBAC
- ✅ Patient intake screening and deterministic individual Smart Matching
- ✅ Manual groups plus explainable, constrained cohort preview/commit workflow
- ✅ Robust therapist and patient mood pages with loading, empty, error, and mutation states
- ⏳ Adaptive care plans and relapse risk monitoring remain future work; see `docs/` for checkpoint details
