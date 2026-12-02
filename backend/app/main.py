from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import models
from .database import Base, engine
from .migrations import run_safe_migrations
from .routers import (
    appointments,
    auth,
    availability,
    billing,
    care_plan,
    cohort_formation,
    consent,
    exercises,
    groups,
    matching,
    mood,
    patients,
    risk_monitoring,
    sessions,
    therapists,
    users,
    intake,
)

Base.metadata.create_all(bind=engine)
run_safe_migrations(engine)


@asynccontextmanager
async def lifespan(_app):
    from .services.risk_monitoring_service import start_scheduler, stop_scheduler
    start_scheduler()
    try:
        yield
    finally:
        await stop_scheduler()

app = FastAPI(
    title="MindPath API",
    description="Integrated Therapy Practice & Patient Care Platform",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(patients.router)
app.include_router(therapists.router)
app.include_router(appointments.router)
app.include_router(sessions.router)
app.include_router(mood.router)
app.include_router(exercises.router)
app.include_router(groups.router)
app.include_router(consent.router)
app.include_router(billing.router)
app.include_router(matching.router)
app.include_router(intake.router)
app.include_router(cohort_formation.router)
app.include_router(care_plan.router)
app.include_router(risk_monitoring.router)
app.include_router(availability.router)


@app.get("/")
def root():
    return {"status": "MindPath API is running", "docs": "/docs"}
