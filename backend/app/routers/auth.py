import json
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from .. import models, schemas
from ..algorithms import intake_screening
from ..core.security import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    create_access_token,
    hash_password,
    verify_password,
)
from ..database import get_db
from ..deps import get_current_user
from ..services.account_service import account_is_linked, create_account

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=schemas.UserOut)
def register(payload: schemas.UserRegister, db: Session = Depends(get_db)):
    """
    Patient-only self-registration; privileged accounts are admin-created.

    The patient's primary_diagnosis/severity/preferred_approach are never
    taken directly from the client -- they're computed server-side by the
    intake screening algorithm from the raw questionnaire answers, so the
    result can't be spoofed or bypassed by the frontend. The full
    IntakeAssessment (scores + reasoning) is persisted for clinician review.
    """
    screening_result = intake_screening.run_intake_screening(
        payload.intake_responses.model_dump(), db
    )

    account_payload = schemas.UserAdminCreate(
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        role=models.UserRole.PATIENT,
        patient=schemas.PatientRegistration(
            primary_diagnosis=screening_result["suggested_diagnosis"],
            severity=screening_result["suggested_severity"],
            preferred_approach=screening_result["suggested_approach"],
        ),
    )
    user = create_account(account_payload, db)

    db.add(
        models.IntakeAssessment(
            patient_id=user.patient_id,
            raw_responses=json.dumps(payload.intake_responses.model_dump()),
            instrument_scores=json.dumps(screening_result["instrument_scores"]),
            suggested_diagnosis=screening_result["suggested_diagnosis"],
            suggested_severity=screening_result["suggested_severity"],
            suggested_approach=screening_result["suggested_approach"],
            reasoning=json.dumps(screening_result["reasoning"]),
        )
    )
    db.commit()

    return user


@router.post("/login", response_model=schemas.Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """
    OAuth2-password-flow shaped so it also works directly from the
    Swagger UI's "Authorize" button. `username` field = email.
    """
    user = db.query(models.User).filter(models.User.email == form_data.username).first()
    if (
        not user
        or not verify_password(form_data.password, user.hashed_password)
        or not account_is_linked(user, db)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(
        data={"sub": str(user.id)},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return schemas.Token(
        access_token=access_token,
        token_type="bearer",
        role=user.role,
        user_id=user.id,
        full_name=user.full_name,
        therapist_id=user.therapist_id,
        patient_id=user.patient_id,
    )


@router.get("/me", response_model=schemas.UserOut)
def me(current_user: models.User = Depends(get_current_user)):
    return current_user