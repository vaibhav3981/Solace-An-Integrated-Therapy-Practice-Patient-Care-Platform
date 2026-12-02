"""
Core data models (the Data/Repository/CRUD layer of MindPath).

These tables form the backbone that every other feature reads from and
writes to: the matching algorithm reads Patient + Therapist, the risk
engine reads MoodLog + SessionNote + Appointment, the care-plan engine
reads ExerciseAssignment + ExerciseCompletion, etc.
"""

import enum
from datetime import datetime, timezone


from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from .database import Base


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TherapyApproach(str, enum.Enum):
    CBT = "CBT"
    PSYCHODYNAMIC = "PSYCHODYNAMIC"
    DBT = "DBT"
    HUMANISTIC = "HUMANISTIC"
    ACT = "ACT"


class DiagnosisCategory(str, enum.Enum):
    ANXIETY = "ANXIETY"
    DEPRESSION = "DEPRESSION"
    TRAUMA_PTSD = "TRAUMA_PTSD"
    OCD = "OCD"
    BIPOLAR = "BIPOLAR"
    OTHER = "OTHER"


class Severity(str, enum.Enum):
    MILD = "MILD"
    MODERATE = "MODERATE"
    SEVERE = "SEVERE"


class AppointmentStatus(str, enum.Enum):
    SCHEDULED = "SCHEDULED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    NO_SHOW = "NO_SHOW"


class UserRole(str, enum.Enum):
    ADMIN = "ADMIN"
    THERAPIST = "THERAPIST"
    PATIENT = "PATIENT"


class ExerciseAssignmentStatus(str, enum.Enum):
    ASSIGNED = "ASSIGNED"
    STARTED = "STARTED"
    COMPLETED = "COMPLETED"
    SKIPPED = "SKIPPED"
    EXPIRED = "EXPIRED"


class CarePlanRecommendationStatus(str, enum.Enum):
    PROPOSED = "PROPOSED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    ASSIGNED = "ASSIGNED"
    EXPIRED = "EXPIRED"


class RecommendationConfidence(str, enum.Enum):
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"


class RiskLevel(str, enum.Enum):
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    LOW = "LOW"
    ELEVATED = "ELEVATED"
    HIGH = "HIGH"


class RiskConfidence(str, enum.Enum):
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"


class RiskGenerationSource(str, enum.Enum):
    MANUAL = "MANUAL"
    EVENT_TRIGGER = "EVENT_TRIGGER"
    SCHEDULED = "SCHEDULED"
    BACKFILL = "BACKFILL"


class RiskAlertStatus(str, enum.Enum):
    OPEN = "OPEN"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    RESOLVED = "RESOLVED"
    DISMISSED = "DISMISSED"


class User(Base):
    """
    Login/identity record, separate from the clinical Patient/Therapist
    tables. Kept separate so clinical data can exist (e.g. admin-entered
    intake records) even before -- or without -- a login being created.
    """

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, nullable=False, index=True)
    hashed_password = Column(String, nullable=False)
    role = Column(Enum(UserRole), nullable=False)
    full_name = Column(String, nullable=False)
    therapist_id = Column(Integer, ForeignKey("therapists.id"), nullable=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=True)
    created_at = Column(DateTime, default=utc_now)


class Therapist(Base):
    __tablename__ = "therapists"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False)
    approaches = Column(String, nullable=False)  # comma-separated TherapyApproach values
    specialties = Column(String, nullable=False)  # comma-separated DiagnosisCategory values
    max_caseload = Column(Integer, default=20)
    weekly_availability = Column(Text, nullable=True)  # JSON-encoded free slots
    created_at = Column(DateTime, default=utc_now)

    patients = relationship("Patient", back_populates="therapist")

    @property
    def current_caseload(self):
        return len(self.patients)


class Patient(Base):
    __tablename__ = "patients"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False)
    date_of_birth = Column(DateTime, nullable=True)
    primary_diagnosis = Column(Enum(DiagnosisCategory), nullable=False)
    severity = Column(Enum(Severity), nullable=False)
    preferred_approach = Column(Enum(TherapyApproach), nullable=True)
    weekly_availability = Column(Text, nullable=True)  # JSON-encoded free slots
    therapist_id = Column(Integer, ForeignKey("therapists.id"), nullable=True)
    group_therapy_opt_in = Column(Boolean, nullable=False, default=False, server_default="0")
    group_therapy_suitable = Column(Boolean, nullable=False, default=False, server_default="0")
    is_active = Column(Boolean, nullable=False, default=True, server_default="1")
    blocked_exercise_ids = Column(Text, nullable=True)  # JSON list, therapist-managed
    care_plan_notes = Column(Text, nullable=True)
    target_approaches = Column(String, nullable=True)  # comma-separated secondary approaches
    created_at = Column(DateTime, default=utc_now)

    therapist = relationship("Therapist", back_populates="patients")
    appointments = relationship("Appointment", back_populates="patient")
    mood_logs = relationship("MoodLog", back_populates="patient")
    session_notes = relationship("SessionNote", back_populates="patient")
    exercise_assignments = relationship("ExerciseAssignment", back_populates="patient")
    consent_records = relationship("ConsentRecord", back_populates="patient")
    risk_scores = relationship("RiskScore", back_populates="patient")
    risk_alerts = relationship("RiskAlert", back_populates="patient")
    group_memberships = relationship("GroupMembership", back_populates="patient")


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    therapist_id = Column(Integer, ForeignKey("therapists.id"), nullable=False)
    scheduled_at = Column(DateTime, nullable=False)
    status = Column(Enum(AppointmentStatus), default=AppointmentStatus.SCHEDULED)
    video_call_url = Column(String, nullable=True)  # populated by video 3rd-party service
    created_at = Column(DateTime, default=utc_now)

    patient = relationship("Patient", back_populates="appointments")


class SessionNote(Base):
    __tablename__ = "session_notes"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    appointment_id = Column(Integer, ForeignKey("appointments.id"), nullable=True)
    raw_text = Column(Text, nullable=False)
    sentiment_score = Column(Float, nullable=True)  # filled by 3rd-party NLP service
    created_at = Column(DateTime, default=utc_now)

    patient = relationship("Patient", back_populates="session_notes")


class MoodLog(Base):
    __tablename__ = "mood_logs"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    mood_score = Column(Integer, nullable=False)  # 1 (very low) to 10 (very high)
    note = Column(String, nullable=True)
    logged_at = Column(DateTime, default=utc_now)

    patient = relationship("Patient", back_populates="mood_logs")


class Exercise(Base):
    __tablename__ = "exercises"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    approach = Column(Enum(TherapyApproach), nullable=False)
    difficulty = Column(Integer, default=1)  # 1-5
    is_active = Column(Boolean, nullable=False, default=True, server_default="1")
    supported_diagnoses = Column(String, nullable=True)  # comma-separated; null = all
    minimum_severity = Column(Enum(Severity), nullable=True)
    maximum_severity = Column(Enum(Severity), nullable=True)
    contraindication_tags = Column(String, nullable=True)  # therapist-managed labels only
    minimum_days_before_repeat = Column(Integer, nullable=True)
    is_introductory = Column(Boolean, nullable=False, default=False, server_default="0")


class ExerciseAssignment(Base):
    __tablename__ = "exercise_assignments"
    __table_args__ = (
        Index(
            "ux_exercise_assignments_active_patient_exercise",
            "patient_id",
            "exercise_id",
            unique=True,
            sqlite_where=(Column("status") == ExerciseAssignmentStatus.ASSIGNED.value)
            | (Column("status") == ExerciseAssignmentStatus.STARTED.value),
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    exercise_id = Column(Integer, ForeignKey("exercises.id"), nullable=False)
    assigned_at = Column(DateTime, default=utc_now)
    # Filled in by the adaptive care-plan algorithm's decision process:
    selection_reason = Column(String, nullable=True)
    status = Column(
        Enum(ExerciseAssignmentStatus),
        nullable=False,
        default=ExerciseAssignmentStatus.ASSIGNED,
        server_default=ExerciseAssignmentStatus.ASSIGNED.value,
    )
    started_at = Column(DateTime, nullable=True)
    skipped_at = Column(DateTime, nullable=True)
    skip_reason = Column(Text, nullable=True)
    # One recommendation can produce at most one assignment. The nullable
    # unique constraint also closes the race between repeated assign requests.
    recommendation_id = Column(
        Integer, ForeignKey("care_plan_recommendations.id"), nullable=True, unique=True
    )

    patient = relationship("Patient", back_populates="exercise_assignments")
    completions = relationship("ExerciseCompletion", back_populates="assignment")
    exercise = relationship("Exercise")

    @property
    def latest_completion(self):
        return max(self.completions, key=lambda item: item.id, default=None)

    @property
    def completed(self):
        return self.status == ExerciseAssignmentStatus.COMPLETED

    @property
    def completed_at(self):
        return self.latest_completion.completed_at if self.latest_completion else None

    @property
    def helpfulness_rating(self):
        return self.latest_completion.helpfulness_rating if self.latest_completion else None

    @property
    def mood_before(self):
        return self.latest_completion.mood_before if self.latest_completion else None

    @property
    def mood_after(self):
        return self.latest_completion.mood_after if self.latest_completion else None

    @property
    def perceived_difficulty(self):
        return self.latest_completion.perceived_difficulty if self.latest_completion else None

    @property
    def feedback_note(self):
        return self.latest_completion.feedback_note if self.latest_completion else None


class ExerciseCompletion(Base):
    __tablename__ = "exercise_completions"

    id = Column(Integer, primary_key=True, index=True)
    assignment_id = Column(Integer, ForeignKey("exercise_assignments.id"), nullable=False)
    completed = Column(Boolean, default=False)
    helpfulness_rating = Column(Integer, nullable=True)  # 1-5, self-reported
    mood_before = Column(Integer, nullable=True)
    mood_after = Column(Integer, nullable=True)
    perceived_difficulty = Column(Integer, nullable=True)
    feedback_note = Column(Text, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    assignment = relationship("ExerciseAssignment", back_populates="completions")


class CarePlanRecommendationRun(Base):
    __tablename__ = "care_plan_recommendation_runs"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    generated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    algorithm_version = Column(String, nullable=False)
    configuration = Column(Text, nullable=False)
    generated_at = Column(DateTime, default=utc_now, nullable=False)
    status = Column(String, nullable=False)
    total_candidates_considered = Column(Integer, nullable=False)
    total_candidates_excluded = Column(Integer, nullable=False)
    summary = Column(Text, nullable=False)

    recommendations = relationship("CarePlanRecommendation", back_populates="run")


class CarePlanRecommendation(Base):
    __tablename__ = "care_plan_recommendations"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("care_plan_recommendation_runs.id"), nullable=False)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    exercise_id = Column(Integer, ForeignKey("exercises.id"), nullable=False)
    rank = Column(Integer, nullable=False)
    final_score = Column(Float, nullable=False)
    confidence = Column(Enum(RecommendationConfidence), nullable=False)
    component_scores = Column(Text, nullable=False)
    explanation = Column(Text, nullable=False)
    status = Column(
        Enum(CarePlanRecommendationStatus),
        nullable=False,
        default=CarePlanRecommendationStatus.PROPOSED,
    )
    approved_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    rejected_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    rejected_at = Column(DateTime, nullable=True)
    rejection_reason = Column(Text, nullable=True)
    # Audit reference kept as an integer to avoid a circular FK with
    # ExerciseAssignment.recommendation_id; assignment creation validates it.
    linked_assignment_id = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    run = relationship("CarePlanRecommendationRun", back_populates="recommendations")
    evidence = relationship("CarePlanRecommendationEvidence", back_populates="recommendation", uselist=False)
    exercise = relationship("Exercise")


class CarePlanRecommendationEvidence(Base):
    __tablename__ = "care_plan_recommendation_evidence"

    id = Column(Integer, primary_key=True, index=True)
    recommendation_id = Column(Integer, ForeignKey("care_plan_recommendations.id"), nullable=False, unique=True)
    same_exercise_trials = Column(Integer, nullable=False, default=0)
    same_approach_trials = Column(Integer, nullable=False, default=0)
    average_helpfulness = Column(Float, nullable=True)
    average_mood_change = Column(Float, nullable=True)
    completion_rate = Column(Float, nullable=False, default=0.0)
    difficulty_history = Column(Text, nullable=False)
    last_assigned_at = Column(DateTime, nullable=True)
    feedback_completeness = Column(Float, nullable=False, default=0.0)
    cold_start = Column(Boolean, nullable=False, default=False)
    used_global_fallback = Column(Boolean, nullable=False, default=False)

    recommendation = relationship("CarePlanRecommendation", back_populates="evidence")


class TherapyGroup(Base):
    __tablename__ = "therapy_groups"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    diagnosis_focus = Column(Enum(DiagnosisCategory), nullable=False)
    therapist_id = Column(Integer, ForeignKey("therapists.id"), nullable=True)
    weekly_slot = Column(String, nullable=True)  # e.g. "MON_18:00"
    max_members = Column(Integer, default=8)

    memberships = relationship("GroupMembership", back_populates="group")


class GroupMembership(Base):
    __tablename__ = "group_memberships"

    id = Column(Integer, primary_key=True, index=True)
    group_id = Column(Integer, ForeignKey("therapy_groups.id"), nullable=False)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    joined_at = Column(DateTime, default=utc_now)

    group = relationship("TherapyGroup", back_populates="memberships")
    patient = relationship("Patient", back_populates="group_memberships")


class CohortFormationRun(Base):
    __tablename__ = "cohort_formation_runs"

    id = Column(Integer, primary_key=True, index=True)
    run_type = Column(String, nullable=False)  # PREVIEW or COMMITTED
    algorithm_version = Column(String, nullable=False)
    parameters = Column(Text, nullable=False)  # JSON
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    overall_quality_score = Column(Float, nullable=False, default=0.0)
    status = Column(String, nullable=False)
    summary = Column(Text, nullable=False)  # JSON

    proposals = relationship("CohortProposal", back_populates="run")


class CohortProposal(Base):
    __tablename__ = "cohort_proposals"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("cohort_formation_runs.id"), nullable=False)
    proposed_group_name = Column(String, nullable=False)
    diagnosis_focus = Column(Enum(DiagnosisCategory), nullable=False)
    minimum_severity = Column(Enum(Severity), nullable=False)
    maximum_severity = Column(Enum(Severity), nullable=False)
    selected_weekly_slot = Column(String, nullable=False)
    proposed_therapist_id = Column(Integer, ForeignKey("therapists.id"), nullable=True)
    target_group_id = Column(Integer, ForeignKey("therapy_groups.id"), nullable=True)
    capacity = Column(Integer, nullable=False)
    quality_score = Column(Float, nullable=False)
    score_breakdown = Column(Text, nullable=False)  # JSON
    explanation = Column(Text, nullable=False)
    final_action = Column(String, nullable=False)
    created_group_id = Column(Integer, ForeignKey("therapy_groups.id"), nullable=True)

    run = relationship("CohortFormationRun", back_populates="proposals")
    members = relationship("CohortProposalMember", back_populates="proposal")


class CohortProposalMember(Base):
    __tablename__ = "cohort_proposal_members"

    id = Column(Integer, primary_key=True, index=True)
    proposal_id = Column(Integer, ForeignKey("cohort_proposals.id"), nullable=False)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    compatibility_contribution = Column(Float, nullable=False, default=0.0)
    inclusion_explanation = Column(Text, nullable=True)
    rejection_reason = Column(Text, nullable=True)

    proposal = relationship("CohortProposal", back_populates="members")
    patient = relationship("Patient")


class ConsentRecord(Base):
    __tablename__ = "consent_records"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    consent_type = Column(String, nullable=False)  # e.g. "data_processing", "recording"
    granted = Column(Boolean, default=False)
    granted_at = Column(DateTime, default=utc_now)

    patient = relationship("Patient", back_populates="consent_records")


class BillingRecord(Base):
    __tablename__ = "billing_records"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    appointment_id = Column(Integer, ForeignKey("appointments.id"), nullable=True)
    amount = Column(Float, nullable=False)
    paid = Column(Boolean, default=False)
    issued_at = Column(DateTime, default=utc_now)


class MatchRecord(Base):
    """
    Audit trail of the Smart Matching algorithm's decisions -- kept
    separate from Patient so we retain full history even if a patient is
    later reassigned, and so the reasoning is inspectable/explainable.
    """

    __tablename__ = "match_records"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    therapist_id = Column(Integer, ForeignKey("therapists.id"), nullable=False)
    score = Column(Float, nullable=False)
    reasoning = Column(Text, nullable=True)
    matched_at = Column(DateTime, default=utc_now)


class RiskScore(Base):
    """
    Output of the Relapse Early-Warning complex algorithm.
    Stored historically so the risk *trend* can be plotted, not just the
    latest value.
    """

    __tablename__ = "risk_scores"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    score = Column(Float, nullable=False)  # 0.0 (no risk) to 1.0 (high risk)
    contributing_factors = Column(Text, nullable=True)  # JSON breakdown, for explainability
    risk_level = Column(Enum(RiskLevel), nullable=True)
    confidence = Column(Enum(RiskConfidence), nullable=True)
    algorithm_version = Column(String, nullable=True)
    baseline_start = Column(DateTime, nullable=True)
    baseline_end = Column(DateTime, nullable=True)
    recent_start = Column(DateTime, nullable=True)
    recent_end = Column(DateTime, nullable=True)
    summary = Column(Text, nullable=True)
    generated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    generation_source = Column(Enum(RiskGenerationSource), nullable=True)
    computed_at = Column(DateTime, default=utc_now)

    patient = relationship("Patient", back_populates="risk_scores")


class RiskAlert(Base):
    __tablename__ = "risk_alerts"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False, index=True)
    risk_score_id = Column(Integer, ForeignKey("risk_scores.id"), nullable=False)
    alert_level = Column(Enum(RiskLevel), nullable=False)
    status = Column(Enum(RiskAlertStatus), nullable=False, default=RiskAlertStatus.OPEN)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    acknowledged_at = Column(DateTime, nullable=True)
    acknowledged_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    acknowledgement_note = Column(Text, nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    resolved_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    resolution_note = Column(Text, nullable=True)
    previous_risk_level = Column(Enum(RiskLevel), nullable=True)
    trigger_reason = Column(Text, nullable=False)

    patient = relationship("Patient", back_populates="risk_alerts")
    risk_score = relationship("RiskScore")

class IntakeAssessment(Base):
    """
    Output of the patient intake screening algorithm (Piece 2: multi-instrument
    screening -> resolved diagnosis/severity/approach suggestion).

    Stores the raw questionnaire responses, the per-instrument scores, and the
    full reasoning trail behind the resolved suggestion, so a therapist/admin
    can review -- and override -- what the algorithm proposed. `reviewed`
    tracks whether a clinician has actually looked at it yet.
    """

    __tablename__ = "intake_assessments"

    id = Column(Integer, primary_key=True, index=True)
    patient_id = Column(Integer, ForeignKey("patients.id"), nullable=False)
    raw_responses = Column(Text, nullable=False)  # JSON: {instrument: [answers]}
    instrument_scores = Column(Text, nullable=False)  # JSON: per-instrument score/band
    suggested_diagnosis = Column(Enum(DiagnosisCategory), nullable=False)
    suggested_severity = Column(Enum(Severity), nullable=False)
    suggested_approach = Column(Enum(TherapyApproach), nullable=True)
    reasoning = Column(Text, nullable=True)  # JSON: resolution + approach reasoning
    reviewed = Column(Boolean, default=False)
    reviewed_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    patient = relationship("Patient")
