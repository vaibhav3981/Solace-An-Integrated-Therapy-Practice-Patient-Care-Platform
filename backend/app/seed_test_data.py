"""Idempotent development data seed. Run with: python -m app.seed_test_data"""

from datetime import datetime, timedelta, timezone

from . import models
from .core.security import hash_password
from .database import Base, SessionLocal, engine
from .migrations import run_safe_migrations
from .services import sentiment_service, video_service
from .utils.availability import serialize_availability

PASSWORD = "MindPath123!"

ADMIN_ACCOUNTS = [
    ("Ava Admin", "admin1@mindpath.test"),
    ("Noah Admin", "admin2@mindpath.test"),
    ("Mia Admin", "admin3@mindpath.test"),
]

THERAPIST_ACCOUNTS = [
    ("Dr. Elena Rossi", "therapist1@mindpath.test", "CBT,HUMANISTIC", "ANXIETY,DEPRESSION"),
    ("Dr. Marco Bianchi", "therapist2@mindpath.test", "DBT,PSYCHODYNAMIC", "TRAUMA_PTSD,BIPOLAR"),
    ("Dr. Sofia Conti", "therapist3@mindpath.test", "ACT,CBT", "OCD,OTHER"),
]

PATIENT_ACCOUNTS = [
    ("Luca Ferri", "patient1@mindpath.test", models.DiagnosisCategory.ANXIETY, models.Severity.MODERATE, models.TherapyApproach.CBT),
    ("Giulia Romano", "patient2@mindpath.test", models.DiagnosisCategory.TRAUMA_PTSD, models.Severity.MODERATE, models.TherapyApproach.DBT),
    ("Matteo Esposito", "patient3@mindpath.test", models.DiagnosisCategory.OCD, models.Severity.MILD, models.TherapyApproach.ACT),
]

EXERCISES = [
    ("Thought reframing", "Notice one difficult thought and write a balanced alternative.", models.TherapyApproach.CBT, 2, "ANXIETY,DEPRESSION", False),
    ("Grounding practice", "Use the 5-4-3-2-1 senses exercise to reconnect with the present.", models.TherapyApproach.DBT, 2, "TRAUMA_PTSD,ANXIETY", True),
    ("Values check-in", "Choose one small action that reflects an important personal value.", models.TherapyApproach.ACT, 1, "OCD,ANXIETY,DEPRESSION,OTHER", True),
    ("CBT breathing reset", "Practice a paced two-minute breathing reset and note the change in tension.", models.TherapyApproach.CBT, 1, "ANXIETY,DEPRESSION", True),
    ("Behavioral activation step", "Plan and complete one small meaningful activity, then record its effect.", models.TherapyApproach.CBT, 2, "ANXIETY,DEPRESSION", False),
    ("Graduated worry exposure", "Take one carefully graded step toward a manageable worry trigger.", models.TherapyApproach.CBT, 3, "ANXIETY,OCD", False),
    ("Advanced distress tolerance", "Apply a multi-step distress-tolerance sequence during a challenging moment.", models.TherapyApproach.DBT, 4, "TRAUMA_PTSD,BIPOLAR", False),
    ("DBT chain analysis", "Map the links between a prompting event, thoughts, emotions, and actions.", models.TherapyApproach.DBT, 3, "TRAUMA_PTSD,BIPOLAR", False),
    ("Simple sensory grounding", "Name three things you can see, hear, and feel in the present moment.", models.TherapyApproach.DBT, 1, "TRAUMA_PTSD,ANXIETY", True),
    ("Values micro-action", "Choose a five-minute action connected to one personal value.", models.TherapyApproach.ACT, 1, "OCD,ANXIETY,DEPRESSION,OTHER", True),
]

COHORT_PATIENTS = [
    ("Ari Anxiety", "cohort.anxiety1@mindpath.test", models.DiagnosisCategory.ANXIETY, models.Severity.MILD, models.TherapyApproach.CBT, ["MON_10:00", "WED_18:00"], True, True),
    ("Bea Anxiety", "cohort.anxiety2@mindpath.test", models.DiagnosisCategory.ANXIETY, models.Severity.MODERATE, models.TherapyApproach.CBT, ["MON_10:00", "THU_17:00"], True, True),
    ("Cora Anxiety", "cohort.anxiety3@mindpath.test", models.DiagnosisCategory.ANXIETY, models.Severity.MODERATE, models.TherapyApproach.HUMANISTIC, ["MON_10:00", "FRI_16:00"], True, True),
    ("Dario Depression", "cohort.depression1@mindpath.test", models.DiagnosisCategory.DEPRESSION, models.Severity.MODERATE, models.TherapyApproach.CBT, ["TUE_14:00", "THU_10:00"], True, True),
    ("Eva Depression", "cohort.depression2@mindpath.test", models.DiagnosisCategory.DEPRESSION, models.Severity.SEVERE, models.TherapyApproach.CBT, ["TUE_14:00", "FRI_11:00"], True, True),
    ("Nico No Shared Slot", "cohort.noslot@mindpath.test", models.DiagnosisCategory.ANXIETY, models.Severity.MODERATE, models.TherapyApproach.CBT, ["SUN_20:00"], True, True),
    ("Oriana Opted Out", "cohort.optedout@mindpath.test", models.DiagnosisCategory.ANXIETY, models.Severity.MODERATE, models.TherapyApproach.CBT, ["MON_10:00"], False, True),
    ("Sam Not Suitable", "cohort.unsuitable@mindpath.test", models.DiagnosisCategory.ANXIETY, models.Severity.MODERATE, models.TherapyApproach.CBT, ["MON_10:00"], True, False),
    ("Tara Trauma", "cohort.incompatible@mindpath.test", models.DiagnosisCategory.TRAUMA_PTSD, models.Severity.MODERATE, models.TherapyApproach.DBT, ["MON_10:00"], True, True),
]

RISK_PATIENTS = [
    ("Rina Stable", "risk.stable@mindpath.test", models.TherapyApproach.CBT),
    ("Dario Mood Change", "risk.mood-change@mindpath.test", models.TherapyApproach.CBT),
    ("Marta Multi Signal", "risk.multi-signal@mindpath.test", models.TherapyApproach.CBT),
    ("Ivo Insufficient Data", "risk.insufficient@mindpath.test", models.TherapyApproach.CBT),
]


def _upsert_user(db, *, email, full_name, role, therapist_id=None, patient_id=None):
    user = db.query(models.User).filter(models.User.email == email).first()
    if user is None:
        user = models.User(email=email)
        db.add(user)
    user.full_name = full_name
    user.hashed_password = hash_password(PASSWORD)
    user.role = role
    user.therapist_id = therapist_id
    user.patient_id = patient_id
    db.flush()
    return user


def _upsert_history(
    db, *, patient, exercise, status, assigned_at, helpfulness=None,
    mood_before=None, mood_after=None, perceived_difficulty=None, skip_reason=None,
):
    """Create one stable demo history row without relying on numeric IDs."""
    reason = f"Adaptive care-plan seed: {exercise.title}"
    assignment = (
        db.query(models.ExerciseAssignment)
        .filter(
            models.ExerciseAssignment.patient_id == patient.id,
            models.ExerciseAssignment.exercise_id == exercise.id,
            models.ExerciseAssignment.selection_reason == reason,
        )
        .first()
    )
    if assignment is None:
        assignment = models.ExerciseAssignment(
            patient_id=patient.id,
            exercise_id=exercise.id,
            selection_reason=reason,
        )
        db.add(assignment)
    assignment.assigned_at = assigned_at
    assignment.status = status
    assignment.started_at = assigned_at + timedelta(hours=2)
    assignment.skip_reason = skip_reason
    assignment.skipped_at = assigned_at + timedelta(days=1) if status == models.ExerciseAssignmentStatus.SKIPPED else None
    db.flush()
    if status == models.ExerciseAssignmentStatus.COMPLETED:
        completion = (
            db.query(models.ExerciseCompletion)
            .filter(models.ExerciseCompletion.assignment_id == assignment.id)
            .first()
        )
        if completion is None:
            completion = models.ExerciseCompletion(assignment_id=assignment.id)
            db.add(completion)
        completion.completed = True
        completion.helpfulness_rating = helpfulness
        completion.mood_before = mood_before
        completion.mood_after = mood_after
        completion.perceived_difficulty = perceived_difficulty
        completion.feedback_note = "Deterministic adaptive care-plan demonstration feedback"
        completion.completed_at = assigned_at + timedelta(days=1)
    return assignment


def _upsert_risk_mood(db, patient, marker, score, logged_at):
    row = db.query(models.MoodLog).filter(
        models.MoodLog.patient_id == patient.id, models.MoodLog.note == marker
    ).first()
    if row is None:
        row = models.MoodLog(patient_id=patient.id, note=marker)
        db.add(row)
    row.mood_score = score
    row.logged_at = logged_at


def _upsert_risk_note(db, patient, marker, sentiment, created_at):
    row = db.query(models.SessionNote).filter(
        models.SessionNote.patient_id == patient.id, models.SessionNote.raw_text == marker
    ).first()
    if row is None:
        row = models.SessionNote(patient_id=patient.id, raw_text=marker)
        db.add(row)
    row.sentiment_score = sentiment
    row.created_at = created_at


def _upsert_risk_appointment(db, patient, therapist, marker, status, scheduled_at):
    url = f"https://video.mindpath.local/risk-seed/{patient.email}/{marker}"
    row = db.query(models.Appointment).filter(models.Appointment.video_call_url == url).first()
    if row is None:
        row = models.Appointment(patient_id=patient.id, therapist_id=therapist.id, video_call_url=url)
        db.add(row)
    row.status = status
    row.scheduled_at = scheduled_at


def seed_test_data(db):
    for full_name, email in ADMIN_ACCOUNTS:
        _upsert_user(db, email=email, full_name=full_name, role=models.UserRole.ADMIN)

    therapists = []
    for full_name, email, approaches, specialties in THERAPIST_ACCOUNTS:
        therapist = db.query(models.Therapist).filter(models.Therapist.email == email).first()
        if therapist is None:
            therapist = models.Therapist(email=email)
            db.add(therapist)
        therapist.full_name = full_name
        therapist.approaches = approaches
        therapist.specialties = specialties
        therapist.max_caseload = 20
        availability = {
            "therapist1@mindpath.test": ["MON_09:00", "MON_10:00", "TUE_14:00", "WED_14:00"],
            "therapist2@mindpath.test": ["FRI_09:00", "FRI_15:00"],
            "therapist3@mindpath.test": ["MON_10:00", "WED_14:00"],
        }[email]
        therapist.weekly_availability = serialize_availability(availability)
        db.flush()
        _upsert_user(
            db,
            email=email,
            full_name=full_name,
            role=models.UserRole.THERAPIST,
            therapist_id=therapist.id,
        )
        therapists.append(therapist)

    patients = []
    for index, (full_name, email, diagnosis, severity, approach) in enumerate(PATIENT_ACCOUNTS):
        patient = db.query(models.Patient).filter(models.Patient.email == email).first()
        if patient is None:
            patient = models.Patient(email=email)
            db.add(patient)
        patient.full_name = full_name
        patient.primary_diagnosis = diagnosis
        patient.severity = severity
        patient.preferred_approach = approach
        patient.therapist_id = therapists[index].id
        patient.weekly_availability = serialize_availability(["MON_09:00", "THU_16:00"])
        patient.group_therapy_opt_in = False
        patient.group_therapy_suitable = False
        patient.is_active = True
        db.flush()
        _upsert_user(
            db,
            email=email,
            full_name=full_name,
            role=models.UserRole.PATIENT,
            patient_id=patient.id,
        )
        patients.append(patient)

    exercise_rows = []
    for title, description, approach, difficulty, diagnoses, introductory in EXERCISES:
        exercise = db.query(models.Exercise).filter(models.Exercise.title == title).first()
        if exercise is None:
            exercise = models.Exercise(title=title)
            db.add(exercise)
        exercise.description = description
        exercise.approach = approach
        exercise.difficulty = difficulty
        exercise.is_active = True
        exercise.supported_diagnoses = diagnoses
        exercise.minimum_days_before_repeat = 14
        exercise.is_introductory = introductory
        db.flush()
        exercise_rows.append(exercise)

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for index, patient in enumerate(patients):
        therapist = therapists[index]
        for status, scheduled_at in (
            (models.AppointmentStatus.SCHEDULED, now + timedelta(days=index + 1)),
            (models.AppointmentStatus.COMPLETED, now - timedelta(days=index + 3)),
        ):
            appointment = (
                db.query(models.Appointment)
                .filter(
                    models.Appointment.patient_id == patient.id,
                    models.Appointment.therapist_id == therapist.id,
                    models.Appointment.status == status,
                )
                .first()
            )
            if appointment is None:
                appointment = models.Appointment(
                    patient_id=patient.id,
                    therapist_id=therapist.id,
                    scheduled_at=scheduled_at,
                    status=status,
                    video_call_url=video_service.create_meeting_link(patient.id, therapist.id),
                )
                db.add(appointment)
        db.flush()

        for entry_number, (score, note) in enumerate(((5 + index, "Initial seeded check-in"), (7 + index, "Follow-up seeded check-in")), start=1):
            exists = (
                db.query(models.MoodLog)
                .filter(models.MoodLog.patient_id == patient.id, models.MoodLog.note == note)
                .first()
            )
            if exists is None:
                db.add(
                    models.MoodLog(
                        patient_id=patient.id,
                        mood_score=min(score, 10),
                        note=note,
                        logged_at=now - timedelta(days=3 - entry_number),
                    )
                )

        note_text = "The patient engaged well and described meaningful progress toward their care goals."
        note = (
            db.query(models.SessionNote)
            .filter(models.SessionNote.patient_id == patient.id, models.SessionNote.raw_text == note_text)
            .first()
        )
        if note is None:
            completed_appointment = (
                db.query(models.Appointment)
                .filter(
                    models.Appointment.patient_id == patient.id,
                    models.Appointment.status == models.AppointmentStatus.COMPLETED,
                )
                .first()
            )
            db.add(
                models.SessionNote(
                    patient_id=patient.id,
                    appointment_id=completed_appointment.id,
                    raw_text=note_text,
                    sentiment_score=sentiment_service.analyze_sentiment(note_text),
                )
            )

        exercise = exercise_rows[index]
        assignment = (
            db.query(models.ExerciseAssignment)
            .filter(
                models.ExerciseAssignment.patient_id == patient.id,
                models.ExerciseAssignment.exercise_id == exercise.id,
            )
            .first()
        )
        if assignment is None:
            db.add(
                models.ExerciseAssignment(
                    patient_id=patient.id,
                    exercise_id=exercise.id,
                    selection_reason=f"Supports the current {patient.preferred_approach.value} care plan",
                )
            )

        group_name = f"{therapist.full_name} care group"
        group = db.query(models.TherapyGroup).filter(models.TherapyGroup.name == group_name).first()
        if group is None:
            group = models.TherapyGroup(name=group_name)
            db.add(group)
        group.diagnosis_focus = patient.primary_diagnosis
        group.therapist_id = therapist.id
        group.weekly_slot = "THU_18:00"
        group.max_members = 8
        db.flush()
        membership = (
            db.query(models.GroupMembership)
            .filter(
                models.GroupMembership.group_id == group.id,
                models.GroupMembership.patient_id == patient.id,
            )
            .first()
        )
        if membership is None:
            db.add(models.GroupMembership(group_id=group.id, patient_id=patient.id))

        if db.query(models.BillingRecord).filter(models.BillingRecord.patient_id == patient.id).first() is None:
            db.add(models.BillingRecord(patient_id=patient.id, amount=95.0, paid=index == 0))

        consent = (
            db.query(models.ConsentRecord)
            .filter(
                models.ConsentRecord.patient_id == patient.id,
                models.ConsentRecord.consent_type == "data_processing",
            )
            .first()
        )
        if consent is None:
            consent = models.ConsentRecord(
                patient_id=patient.id,
                consent_type="data_processing",
            )
            db.add(consent)
        consent.granted = True

    exercise_by_title = {exercise.title: exercise for exercise in exercise_rows}
    # Patient A: positive CBT feedback supports a safe difficulty increase.
    for title, days_ago, helpfulness, before, after, perceived in (
        ("Thought reframing", 42, 5, 4, 7, 2),
        ("CBT breathing reset", 35, 4, 5, 7, 1),
        ("Behavioral activation step", 28, 5, 5, 8, 2),
    ):
        _upsert_history(
            db,
            patient=patients[0],
            exercise=exercise_by_title[title],
            status=models.ExerciseAssignmentStatus.COMPLETED,
            assigned_at=now - timedelta(days=days_ago),
            helpfulness=helpfulness,
            mood_before=before,
            mood_after=after,
            perceived_difficulty=perceived,
        )

    # Patient B: simple DBT work succeeds while harder work is skipped.
    _upsert_history(
        db,
        patient=patients[1],
        exercise=exercise_by_title["Grounding practice"],
        status=models.ExerciseAssignmentStatus.COMPLETED,
        assigned_at=now - timedelta(days=30),
        helpfulness=4,
        mood_before=4,
        mood_after=6,
        perceived_difficulty=2,
    )
    for title, days_ago in (("Advanced distress tolerance", 24), ("DBT chain analysis", 16)):
        _upsert_history(
            db,
            patient=patients[1],
            exercise=exercise_by_title[title],
            status=models.ExerciseAssignmentStatus.SKIPPED,
            assigned_at=now - timedelta(days=days_ago),
            skip_reason="Felt too difficult at this stage",
        )

    # Patient C intentionally receives no completed/skipped history. Their
    # other introductory ACT activity demonstrates low-confidence cold start.

    for full_name, email, diagnosis, severity, approach, availability, opted_in, suitable in COHORT_PATIENTS:
        patient = db.query(models.Patient).filter(models.Patient.email == email).first()
        if patient is None:
            patient = models.Patient(email=email)
            db.add(patient)
        patient.full_name = full_name
        patient.primary_diagnosis = diagnosis
        patient.severity = severity
        patient.preferred_approach = approach
        patient.weekly_availability = serialize_availability(availability)
        patient.group_therapy_opt_in = opted_in
        patient.group_therapy_suitable = suitable
        patient.is_active = True
        patient.therapist_id = therapists[0].id
        db.flush()
        consent = (
            db.query(models.ConsentRecord)
            .filter(
                models.ConsentRecord.patient_id == patient.id,
                models.ConsentRecord.consent_type == "group_therapy",
            )
            .first()
        )
        if consent is None:
            consent = models.ConsentRecord(patient_id=patient.id, consent_type="group_therapy")
            db.add(consent)
        consent.granted = True

    risk_now = now.replace(hour=12, minute=0, second=0, microsecond=0)
    risk_patients = []
    for full_name, email, approach in RISK_PATIENTS:
        patient = db.query(models.Patient).filter(models.Patient.email == email).first()
        if patient is None:
            patient = models.Patient(email=email)
            db.add(patient)
        patient.full_name = full_name
        patient.primary_diagnosis = models.DiagnosisCategory.ANXIETY
        patient.severity = models.Severity.MODERATE
        patient.preferred_approach = approach
        patient.therapist_id = therapists[0].id
        patient.is_active = True
        patient.group_therapy_opt_in = False
        patient.group_therapy_suitable = False
        db.flush()
        consent = db.query(models.ConsentRecord).filter(
            models.ConsentRecord.patient_id == patient.id,
            models.ConsentRecord.consent_type == "data_processing",
        ).first()
        if consent is None:
            consent = models.ConsentRecord(patient_id=patient.id, consent_type="data_processing")
            db.add(consent)
        consent.granted = True
        risk_patients.append(patient)

    stable, mood_change, multi_signal, insufficient = risk_patients
    baseline_days = (20, 28, 36, 44, 52, 60)
    recent_days = (3, 9)
    for patient, baseline_scores, recent_scores in (
        (stable, (5, 5, 6, 5, 4, 5), (5, 5)),
        (mood_change, (8, 8, 7, 8, 7, 8), (5, 5)),
        (multi_signal, (7, 7, 8, 7, 6, 7), (3, 3)),
    ):
        for index, (days_ago, score) in enumerate(zip(baseline_days, baseline_scores), start=1):
            _upsert_risk_mood(db, patient, f"risk-seed-baseline-{index}", score, risk_now - timedelta(days=days_ago))
        for index, (days_ago, score) in enumerate(zip(recent_days, recent_scores), start=1):
            _upsert_risk_mood(db, patient, f"risk-seed-recent-{index}", score, risk_now - timedelta(days=days_ago))
    _upsert_risk_mood(db, insufficient, "risk-seed-only-mood", 5, risk_now - timedelta(days=3))

    for patient, baseline_sentiment, recent_sentiment in (
        (stable, 0.25, 0.30),
        (mood_change, 0.20, 0.20),
        (multi_signal, 0.40, -0.40),
    ):
        for index, days_ago in enumerate((20, 29, 38, 47, 56), start=1):
            _upsert_risk_note(db, patient, f"Risk seed {patient.email} baseline {index}", baseline_sentiment, risk_now - timedelta(days=days_ago))
        for index, days_ago in enumerate((4, 10), start=1):
            _upsert_risk_note(db, patient, f"Risk seed {patient.email} recent {index}", recent_sentiment, risk_now - timedelta(days=days_ago))

    for patient in (stable, mood_change, multi_signal):
        for index, days_ago in enumerate((21, 30, 39, 48, 57), start=1):
            _upsert_risk_appointment(db, patient, therapists[0], f"baseline-{index}", models.AppointmentStatus.COMPLETED, risk_now - timedelta(days=days_ago))
    for patient in (stable, mood_change):
        for index, days_ago in enumerate((4, 11), start=1):
            _upsert_risk_appointment(db, patient, therapists[0], f"recent-{index}", models.AppointmentStatus.COMPLETED, risk_now - timedelta(days=days_ago))
    _upsert_risk_appointment(db, multi_signal, therapists[0], "recent-no-show", models.AppointmentStatus.NO_SHOW, risk_now - timedelta(days=4))
    _upsert_risk_appointment(db, multi_signal, therapists[0], "recent-cancelled", models.AppointmentStatus.CANCELLED, risk_now - timedelta(days=10))
    _upsert_risk_appointment(db, insufficient, therapists[0], "only-appointment", models.AppointmentStatus.COMPLETED, risk_now - timedelta(days=4))

    db.flush()
    from .services.risk_monitoring_service import compute_and_persist
    for patient in risk_patients:
        if db.query(models.RiskScore).filter(models.RiskScore.patient_id == patient.id).first() is None:
            compute_and_persist(db, patient, source=models.RiskGenerationSource.BACKFILL, now=risk_now)

    db.commit()
    return {"admins": 3, "therapists": 3, "patients": 3, "cohort_demo_patients": len(COHORT_PATIENTS), "risk_demo_patients": len(RISK_PATIENTS)}


def main():
    Base.metadata.create_all(bind=engine)
    run_safe_migrations(engine)
    db = SessionLocal()
    try:
        counts = seed_test_data(db)
        print(
            "MindPath development seed complete: "
            f"{counts['admins']} admins, {counts['therapists']} therapists, "
            f"{counts['patients']} core patients, and "
            f"{counts['cohort_demo_patients']} cohort demo patients, and "
            f"{counts['risk_demo_patients']} risk-monitoring demo patients."
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
