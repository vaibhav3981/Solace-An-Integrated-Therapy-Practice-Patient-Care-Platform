"""Pydantic schemas: define the shape of API requests/responses."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .models import (
    AppointmentStatus,
    CarePlanRecommendationStatus,
    DiagnosisCategory,
    ExerciseAssignmentStatus,
    RecommendationConfidence,
    RiskAlertStatus,
    RiskConfidence,
    RiskGenerationSource,
    RiskLevel,
    Severity,
    TherapyApproach,
    UserRole,
)
from .utils.availability import (
    availability_set_slots,
    normalize_optional_availability,
    normalize_slot,
)


class AvailabilityModel(BaseModel):
    @field_validator("weekly_availability", mode="before", check_fields=False)
    @classmethod
    def validate_weekly_availability(cls, value):
        return normalize_optional_availability(value)


# ---------- Authentication ----------
class PatientRegistration(BaseModel):
    primary_diagnosis: DiagnosisCategory
    severity: Severity
    preferred_approach: Optional[TherapyApproach] = None


class TherapistRegistration(AvailabilityModel):
    approaches: str
    specialties: str
    max_caseload: int = Field(default=20, ge=1)
    weekly_availability: Optional[str] = None


class IntakeResponses(BaseModel):
    """Raw answers to the five screening instruments (see algorithms/intake_screening.py)."""

    model_config = ConfigDict(extra="forbid")
    phq9: list[int] = Field(min_length=9, max_length=9)
    gad7: list[int] = Field(min_length=7, max_length=7)
    pc_ptsd5: list[int] = Field(min_length=5, max_length=5)
    ocd_screen: list[int] = Field(min_length=5, max_length=5)
    mania_screen: list[int] = Field(min_length=5, max_length=5)


class UserRegister(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str
    password: str = Field(min_length=8)
    full_name: str
    intake_responses: IntakeResponses


class UserAdminCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str
    password: str = Field(min_length=8)
    full_name: str
    role: UserRole
    patient: Optional[PatientRegistration] = None
    therapist: Optional[TherapistRegistration] = None


class UserAdminUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: Optional[str] = None
    password: Optional[str] = Field(default=None, min_length=8)
    full_name: Optional[str] = None
    patient: Optional[PatientRegistration] = None
    therapist: Optional[TherapistRegistration] = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    full_name: str
    role: UserRole
    therapist_id: Optional[int] = None
    patient_id: Optional[int] = None
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str
    role: UserRole
    user_id: int
    full_name: str
    therapist_id: Optional[int] = None
    patient_id: Optional[int] = None


# ---------- Therapist ----------
class TherapistCreate(AvailabilityModel):
    full_name: str
    email: str
    approaches: str
    specialties: str
    max_caseload: int = 20
    weekly_availability: Optional[str] = None


class TherapistUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    approaches: Optional[str] = None
    specialties: Optional[str] = None
    max_caseload: Optional[int] = Field(default=None, ge=1)
    weekly_availability: Optional[str] = None


class TherapistOut(TherapistCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    current_caseload: int = 0


# ---------- Patient ----------
class PatientCreate(AvailabilityModel):
    full_name: str
    email: str
    date_of_birth: Optional[datetime] = None
    primary_diagnosis: DiagnosisCategory
    severity: Severity
    preferred_approach: Optional[TherapyApproach] = None
    weekly_availability: Optional[str] = None
    group_therapy_opt_in: bool = False
    group_therapy_suitable: bool = False
    is_active: bool = True
    blocked_exercise_ids: Optional[str] = None
    care_plan_notes: Optional[str] = None
    target_approaches: Optional[str] = None


class PatientOut(PatientCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    therapist_id: Optional[int] = None
    created_at: datetime


class PatientUpdate(AvailabilityModel):
    full_name: Optional[str] = None
    primary_diagnosis: Optional[DiagnosisCategory] = None
    severity: Optional[Severity] = None
    preferred_approach: Optional[TherapyApproach] = None
    weekly_availability: Optional[str] = None
    therapist_id: Optional[int] = None
    group_therapy_opt_in: Optional[bool] = None
    group_therapy_suitable: Optional[bool] = None
    is_active: Optional[bool] = None
    blocked_exercise_ids: Optional[str] = None
    care_plan_notes: Optional[str] = None
    target_approaches: Optional[str] = None


class AvailabilitySetOut(BaseModel):
    key: str
    label: str
    slots: list[str]


class PatientAvailabilityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    availability_sets: list[str] = Field(min_length=1)

    @field_validator("availability_sets")
    @classmethod
    def validate_availability_sets(cls, values):
        keys = []
        for value in values:
            key = value.strip().upper()
            availability_set_slots(key)  # raises ValueError -> 422 for unknown keys
            if key not in keys:
                keys.append(key)
        return keys


class PatientAvailabilityOut(BaseModel):
    availability_sets: list[str]
    slots: list[str]


# ---------- Appointment ----------
class AppointmentCreate(BaseModel):
    patient_id: int
    therapist_id: int
    scheduled_at: datetime


class AppointmentOut(AppointmentCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: AppointmentStatus
    video_call_url: Optional[str] = None
    created_at: datetime


class AppointmentUpdate(BaseModel):
    status: Optional[AppointmentStatus] = None
    scheduled_at: Optional[datetime] = None


# ---------- Session Note ----------
class SessionNoteCreate(BaseModel):
    patient_id: int
    appointment_id: Optional[int] = None
    raw_text: str


class SessionNoteOut(SessionNoteCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    sentiment_score: Optional[float] = None
    created_at: datetime


# ---------- Mood Log ----------
class MoodLogCreate(BaseModel):
    patient_id: Optional[int] = None
    mood_score: int = Field(ge=1, le=10)
    note: Optional[str] = None


class MoodLogOut(MoodLogCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    patient_id: int
    logged_at: datetime


# ---------- Exercise ----------
class ExerciseCreate(BaseModel):
    title: str
    description: str
    approach: TherapyApproach
    difficulty: int = Field(default=1, ge=1, le=5)
    is_active: bool = True
    supported_diagnoses: Optional[str] = None
    minimum_severity: Optional[Severity] = None
    maximum_severity: Optional[Severity] = None
    contraindication_tags: Optional[str] = None
    minimum_days_before_repeat: Optional[int] = Field(default=None, ge=0, le=365)
    is_introductory: bool = False

    @model_validator(mode="after")
    def validate_severity_range(self):
        order = {Severity.MILD: 1, Severity.MODERATE: 2, Severity.SEVERE: 3}
        if self.minimum_severity and self.maximum_severity:
            if order[self.minimum_severity] > order[self.maximum_severity]:
                raise ValueError("Minimum severity cannot exceed maximum severity")
        return self


class ExerciseUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    approach: Optional[TherapyApproach] = None
    difficulty: Optional[int] = Field(default=None, ge=1, le=5)
    is_active: Optional[bool] = None
    supported_diagnoses: Optional[str] = None
    minimum_severity: Optional[Severity] = None
    maximum_severity: Optional[Severity] = None
    contraindication_tags: Optional[str] = None
    minimum_days_before_repeat: Optional[int] = Field(default=None, ge=0, le=365)
    is_introductory: Optional[bool] = None


class ExerciseOut(ExerciseCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ExerciseAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    patient_id: int
    exercise_id: int
    assigned_at: datetime
    selection_reason: Optional[str] = None
    status: ExerciseAssignmentStatus = ExerciseAssignmentStatus.ASSIGNED
    started_at: Optional[datetime] = None
    skipped_at: Optional[datetime] = None
    skip_reason: Optional[str] = None
    recommendation_id: Optional[int] = None
    completed: bool = False
    completed_at: Optional[datetime] = None
    helpfulness_rating: Optional[int] = None
    mood_before: Optional[int] = None
    mood_after: Optional[int] = None
    perceived_difficulty: Optional[int] = None
    feedback_note: Optional[str] = None


class ExerciseAssignmentCreate(BaseModel):
    patient_id: int
    exercise_id: int
    selection_reason: Optional[str] = None


class ExerciseCompletionCreate(BaseModel):
    assignment_id: int
    status: Optional[ExerciseAssignmentStatus] = None
    completed: Optional[bool] = None
    helpfulness_rating: Optional[int] = Field(default=None, ge=1, le=5)
    mood_before: Optional[int] = Field(default=None, ge=1, le=10)
    mood_after: Optional[int] = Field(default=None, ge=1, le=10)
    perceived_difficulty: Optional[int] = Field(default=None, ge=1, le=5)
    feedback_note: Optional[str] = Field(default=None, max_length=2000)
    skip_reason: Optional[str] = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_feedback(self):
        resolved = self.status
        if resolved is None:
            resolved = (
                ExerciseAssignmentStatus.SKIPPED
                if self.completed is False
                else ExerciseAssignmentStatus.COMPLETED
            )
            self.status = resolved
        if resolved not in {ExerciseAssignmentStatus.COMPLETED, ExerciseAssignmentStatus.SKIPPED}:
            raise ValueError("Feedback status must be COMPLETED or SKIPPED")
        self.completed = resolved == ExerciseAssignmentStatus.COMPLETED
        if self.completed:
            missing = [
                name
                for name in (
                    "helpfulness_rating",
                    "mood_before",
                    "mood_after",
                    "perceived_difficulty",
                )
                if getattr(self, name) is None
            ]
            if missing:
                raise ValueError(
                    "Completed exercises require helpfulness, mood before/after, and perceived difficulty"
                )
        return self


class ExerciseCompletionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    assignment_id: int
    completed: bool
    helpfulness_rating: Optional[int] = None
    mood_before: Optional[int] = None
    mood_after: Optional[int] = None
    perceived_difficulty: Optional[int] = None
    feedback_note: Optional[str] = None
    completed_at: Optional[datetime] = None


class ExerciseAssignmentStartOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: ExerciseAssignmentStatus
    started_at: Optional[datetime] = None


# ---------- Adaptive care plan ----------
class CarePlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    top_n: int = Field(default=5, ge=1, le=20)


class CarePlanApproachOptionsOut(BaseModel):
    patient_id: int
    preferred_approach: Optional[TherapyApproach] = None
    target_approaches: list[TherapyApproach]
    available_approaches: list[TherapyApproach]
    assigned_therapist_id: Optional[int] = None


class CarePlanEvidenceOut(BaseModel):
    same_exercise_trials: int
    same_approach_trials: int
    average_helpfulness: Optional[float] = None
    average_mood_change: Optional[float] = None
    completion_rate: float
    difficulty_history: list[dict]
    last_assigned_at: Optional[datetime] = None
    feedback_completeness: float
    cold_start: bool
    used_global_fallback: bool


class CarePlanCandidateOut(BaseModel):
    recommendation_id: Optional[int] = None
    exercise_id: int
    exercise_title: str
    rank: int
    final_score: float
    confidence: RecommendationConfidence
    components: dict[str, float]
    evidence: CarePlanEvidenceOut
    reason: str
    status: CarePlanRecommendationStatus = CarePlanRecommendationStatus.PROPOSED


class CarePlanRunOut(BaseModel):
    run_id: Optional[int] = None
    patient_id: int
    algorithm_version: str
    generated_at: datetime
    status: str
    configuration: dict
    candidates_considered: int
    candidates_excluded: int
    excluded: list[dict]
    recommendations: list[CarePlanCandidateOut]
    history_summary: dict


class CarePlanRecommendationDetail(CarePlanCandidateOut):
    run_id: int
    patient_id: int
    approved_by_user_id: Optional[int] = None
    approved_at: Optional[datetime] = None
    rejected_by_user_id: Optional[int] = None
    rejected_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    linked_assignment_id: Optional[int] = None
    created_at: datetime


class CarePlanRejectRequest(BaseModel):
    reason: str = Field(min_length=2, max_length=1000)


class CarePlanHistorySummary(BaseModel):
    total_assignments: int
    completed: int
    skipped: int
    active: int
    completion_rate: float
    average_helpfulness: Optional[float] = None
    average_mood_change: Optional[float] = None


# ---------- Groups ----------
class TherapyGroupCreate(BaseModel):
    name: str
    diagnosis_focus: DiagnosisCategory
    therapist_id: Optional[int] = None
    weekly_slot: Optional[str] = None
    max_members: int = 8

    @field_validator("weekly_slot", mode="before")
    @classmethod
    def validate_weekly_slot(cls, value):
        if value is None or value == "":
            return None
        return normalize_slot(value)


class TherapyGroupOut(TherapyGroupCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int


class TherapyGroupUpdate(BaseModel):
    name: Optional[str] = None
    diagnosis_focus: Optional[DiagnosisCategory] = None
    therapist_id: Optional[int] = None
    weekly_slot: Optional[str] = None
    max_members: Optional[int] = Field(default=None, ge=1)

    @field_validator("weekly_slot", mode="before")
    @classmethod
    def validate_weekly_slot(cls, value):
        if value is None or value == "":
            return None
        return normalize_slot(value)


class GroupMembershipCreate(BaseModel):
    patient_id: int


class GroupMembershipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    group_id: int
    patient_id: int
    joined_at: datetime


# ---------- Consent ----------
class ConsentRecordCreate(BaseModel):
    patient_id: int
    consent_type: str
    granted: bool = True


class ConsentRecordOut(ConsentRecordCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    granted_at: datetime


class ConsentRecordUpdate(BaseModel):
    granted: bool


# ---------- Billing ----------
class BillingRecordCreate(BaseModel):
    patient_id: int
    appointment_id: Optional[int] = None
    amount: float
    paid: bool = False


class BillingRecordOut(BillingRecordCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    issued_at: datetime


# ---------- Relapse early-warning ----------
class RiskCalculationOut(BaseModel):
    risk_score_id: Optional[int] = None
    patient_id: int
    algorithm_version: str
    risk_score: Optional[float] = None
    risk_level: RiskLevel
    confidence: RiskConfidence
    windows: dict
    requirements: dict
    signals: dict[str, dict]
    effective_weights: dict[str, float]
    data_quality: list[str]
    summary: str
    computed_at: datetime
    generation_source: Optional[RiskGenerationSource] = None


class RiskAlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    patient_id: int
    risk_score_id: int
    alert_level: RiskLevel
    status: RiskAlertStatus
    created_at: datetime
    acknowledged_at: Optional[datetime] = None
    acknowledged_by_user_id: Optional[int] = None
    acknowledgement_note: Optional[str] = None
    resolved_at: Optional[datetime] = None
    resolved_by_user_id: Optional[int] = None
    resolution_note: Optional[str] = None
    previous_risk_level: Optional[RiskLevel] = None
    trigger_reason: str


class RiskComputeOut(BaseModel):
    risk: RiskCalculationOut
    alert: Optional[RiskAlertOut] = None
    alert_created: bool = False


class RiskAlertNote(BaseModel):
    note: Optional[str] = Field(default=None, max_length=1000)


class RiskAlertResolution(BaseModel):
    note: str = Field(min_length=2, max_length=1000)


class RiskOverviewPatient(BaseModel):
    patient_id: int
    patient_name: str
    therapist_id: Optional[int] = None
    risk: Optional[RiskCalculationOut] = None


class RiskOverviewOut(BaseModel):
    patients: list[RiskOverviewPatient]
    alerts: list[RiskAlertOut]
    last_background_run: Optional[datetime] = None
    counts: dict[str, int]


class RiskRecomputeAllOut(BaseModel):
    processed: int
    succeeded: int
    failed: int
    alerts_created: int
    failures: list[dict]


# ---------- Matching ----------
class MatchRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    patient_id: int
    therapist_id: int
    score: float
    reasoning: Optional[str] = None
    matched_at: datetime


class RunMatchingResponse(BaseModel):
    matches_made: int
    records: list[MatchRecordOut]


# ---------- Cohort formation ----------
class CohortFormationParameters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minimum_group_size: int = Field(default=2, ge=2, le=20)
    maximum_group_size: int = Field(default=8, ge=2, le=20)
    allowed_severity_distance: int = Field(default=1, ge=0, le=2)
    max_therapist_groups: int = Field(default=4, ge=1, le=20)
    required_availability_set: Optional[str] = None

    @field_validator("required_availability_set")
    @classmethod
    def validate_availability_set(cls, value):
        if value is None or value == "":
            return None
        key = value.strip().upper()
        availability_set_slots(key)  # raises ValueError -> 422 for unknown keys
        return key

    @field_validator("maximum_group_size")
    @classmethod
    def validate_size_range(cls, value, info):
        minimum = info.data.get("minimum_group_size", 2)
        if value < minimum:
            raise ValueError("Maximum group size must be at least the minimum group size")
        return value


class CohortScoreBreakdown(BaseModel):
    diagnosis: float
    availability: float
    severity: float
    care_approach: float
    weighted_total: float


class CohortMemberResult(BaseModel):
    patient_id: int
    patient_name: str
    compatibility_contribution: float
    inclusion_explanation: str


class CohortProposalResult(BaseModel):
    proposal_id: Optional[int] = None
    proposed_group_name: str
    diagnosis_focus: DiagnosisCategory
    minimum_severity: Severity
    maximum_severity: Severity
    selected_weekly_slot: str
    common_availability: list[str]
    proposed_therapist_id: Optional[int] = None
    proposed_therapist_name: Optional[str] = None
    target_group_id: Optional[int] = None
    capacity: int
    quality_score: float
    component_summary: CohortScoreBreakdown
    pairwise_breakdowns: list[dict]
    explanation: str
    final_action: str
    members: list[CohortMemberResult]


class UnmatchedPatientResult(BaseModel):
    patient_id: int
    patient_name: str
    reasons: list[str]


class CohortFormationResponse(BaseModel):
    run_id: int
    run_type: str
    algorithm_version: str
    status: str
    parameters: CohortFormationParameters
    overall_quality_score: float
    proposals: list[CohortProposalResult]
    unmatched: list[UnmatchedPatientResult]
    existing_group_actions: list[dict]
    summary: dict


class CohortRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    preview_run_id: int
    proposal_ids: list[int] = Field(min_length=1)


class CohortRunListItem(BaseModel):
    id: int
    run_type: str
    algorithm_version: str
    created_by_user_id: int
    created_at: datetime
    overall_quality_score: float
    status: str
    summary: dict


# ---------- Intake Screening ----------
class IntakeInstrumentScore(BaseModel):
    instrument: str
    category: str
    raw_score: int
    max_score: int
    severity_band: Optional[str] = None


class IntakeResult(BaseModel):
    """Stateless preview result -- not yet persisted, used by the sign-up wizard."""

    instrument_scores: list[IntakeInstrumentScore]
    suggested_diagnosis: DiagnosisCategory
    suggested_severity: Severity
    suggested_approach: Optional[TherapyApproach] = None
    reasoning: dict


class IntakeAssessmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    patient_id: int
    suggested_diagnosis: DiagnosisCategory
    suggested_severity: Severity
    suggested_approach: Optional[TherapyApproach] = None
    reasoning: Optional[str] = None
    questionnaire_responses: Optional[IntakeResponses] = None
    instrument_results: list[IntakeInstrumentScore] = Field(default_factory=list)
    reasoning_details: Optional[dict] = None
    reviewed: bool
    reviewed_by_user_id: Optional[int] = None
    reviewed_by_name: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    created_at: datetime


class IntakeReview(BaseModel):
    """A clinician confirming (fields omitted) or overriding the suggestion."""

    model_config = ConfigDict(extra="forbid")
    primary_diagnosis: Optional[DiagnosisCategory] = None
    severity: Optional[Severity] = None
    preferred_approach: Optional[TherapyApproach] = None
