"""Cohort-formation tests use a fresh in-memory database, never mindpath.db."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.algorithms.cohort_formation import form_cohorts
from app.algorithms import matching as matching_algorithm
from app.core.security import create_access_token
from app.database import Base, get_db
from app.main import app


DEFAULT_PARAMETERS = {
    "minimum_group_size": 2,
    "maximum_group_size": 8,
    "allowed_severity_distance": 1,
    "max_therapist_groups": 4,
}


@pytest.fixture
def cohort_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    Base.metadata.create_all(engine)
    db = testing_session()

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    admin = models.User(
        email="cohort-admin@test.local",
        hashed_password="unused",
        role=models.UserRole.ADMIN,
        full_name="Cohort Admin",
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    headers = {"Authorization": f"Bearer {create_access_token({'sub': str(admin.id)})}"}
    with TestClient(app) as client:
        yield db, client, headers
    app.dependency_overrides.pop(get_db, None)
    db.close()
    Base.metadata.drop_all(engine)


def add_therapist(
    db,
    *,
    name="Dr. Cohort",
    email="cohort-therapist@test.local",
    specialties="ANXIETY",
    approaches="CBT",
    availability='["MON_10:00"]',
):
    therapist = models.Therapist(
        full_name=name,
        email=email,
        specialties=specialties,
        approaches=approaches,
        max_caseload=20,
        weekly_availability=availability,
    )
    db.add(therapist)
    db.commit()
    db.refresh(therapist)
    return therapist


def add_patient(
    db,
    index,
    *,
    diagnosis=models.DiagnosisCategory.ANXIETY,
    severity=models.Severity.MODERATE,
    approach=models.TherapyApproach.CBT,
    availability='["MON_10:00"]',
    opted_in=True,
    suitable=True,
    consent=True,
):
    patient = models.Patient(
        full_name=f"Cohort Patient {index}",
        email=f"cohort-patient-{index}@test.local",
        primary_diagnosis=diagnosis,
        severity=severity,
        preferred_approach=approach,
        weekly_availability=availability,
        group_therapy_opt_in=opted_in,
        group_therapy_suitable=suitable,
        is_active=True,
    )
    db.add(patient)
    db.flush()
    if consent is not None:
        db.add(
            models.ConsentRecord(
                patient_id=patient.id,
                consent_type="group_therapy",
                granted=consent,
            )
        )
    db.commit()
    db.refresh(patient)
    return patient


def preview(client, headers, **overrides):
    parameters = {**DEFAULT_PARAMETERS, **overrides}
    response = client.post("/cohort-formation/preview", headers=headers, json=parameters)
    assert response.status_code == 200, response.text
    return response.json()


def test_compatible_patients_with_common_slot_form_cohort(cohort_env):
    db, _, _ = cohort_env
    add_therapist(db)
    patients = [add_patient(db, index) for index in range(3)]
    result = form_cohorts(db, DEFAULT_PARAMETERS)
    assert len(result["proposals"]) == 1
    assert {row["patient_id"] for row in result["proposals"][0]["members"]} == {p.id for p in patients}


def test_no_shared_slot_prevents_grouping(cohort_env):
    db, _, _ = cohort_env
    add_therapist(db, availability='["MON_10:00","TUE_10:00"]')
    add_patient(db, 1, availability='["MON_10:00"]')
    add_patient(db, 2, availability='["TUE_10:00"]')
    result = form_cohorts(db, DEFAULT_PARAMETERS)
    assert result["proposals"] == []
    assert all("shared availability" in row["reasons"][0] for row in result["unmatched"])


@pytest.mark.parametrize(
    ("field", "reason"),
    [("opted_in", "opted"), ("suitable", "suitable")],
)
def test_opt_out_and_clinical_unsuitability_are_excluded(cohort_env, field, reason):
    db, _, _ = cohort_env
    add_therapist(db)
    add_patient(db, 1)
    excluded = add_patient(db, 2, **{field: False})
    result = form_cohorts(db, DEFAULT_PARAMETERS)
    row = next(item for item in result["unmatched"] if item["patient_id"] == excluded.id)
    assert any(reason in message.lower() for message in row["reasons"])


def test_incompatible_diagnoses_are_not_grouped(cohort_env):
    db, _, _ = cohort_env
    add_therapist(db)
    add_patient(db, 1)
    add_patient(db, 2, diagnosis=models.DiagnosisCategory.TRAUMA_PTSD)
    assert form_cohorts(db, DEFAULT_PARAMETERS)["proposals"] == []


def test_severity_distance_limit_is_enforced(cohort_env):
    db, _, _ = cohort_env
    add_therapist(db)
    add_patient(db, 1, severity=models.Severity.MILD)
    add_patient(db, 2, severity=models.Severity.SEVERE)
    assert form_cohorts(db, DEFAULT_PARAMETERS)["proposals"] == []


def test_maximum_capacity_and_minimum_size_are_respected(cohort_env):
    db, _, _ = cohort_env
    add_therapist(db)
    [add_patient(db, index) for index in range(3)]
    result = form_cohorts(db, {**DEFAULT_PARAMETERS, "maximum_group_size": 2})
    assert len(result["proposals"][0]["members"]) == 2
    assert any("minimum" in row["reasons"][0].lower() or "compatible" in row["reasons"][0].lower() for row in result["unmatched"])

    result = form_cohorts(db, {**DEFAULT_PARAMETERS, "minimum_group_size": 4})
    assert result["proposals"] == []
    assert len(result["unmatched"]) == 3


def test_every_proposed_member_shares_selected_slot(cohort_env):
    db, _, _ = cohort_env
    add_therapist(db, availability='["MON_10:00","WED_18:00"]')
    add_patient(db, 1, availability='["MON_10:00","WED_18:00"]')
    add_patient(db, 2, availability='["MON_10:00","THU_18:00"]')
    proposal = form_cohorts(db, DEFAULT_PARAMETERS)["proposals"][0]
    assert proposal["selected_weekly_slot"] == "MON_10:00"
    assert proposal["common_availability"] == ["MON_10:00"]


@pytest.mark.parametrize(
    ("specialties", "availability"),
    [("DEPRESSION", '["MON_10:00"]'), ("ANXIETY", '["TUE_10:00"]')],
)
def test_therapist_specialty_and_availability_are_hard_constraints(cohort_env, specialties, availability):
    db, _, _ = cohort_env
    add_therapist(db, specialties=specialties, availability=availability)
    add_patient(db, 1)
    add_patient(db, 2)
    proposal = form_cohorts(db, DEFAULT_PARAMETERS)["proposals"][0]
    assert proposal["proposed_therapist_id"] is None
    assert proposal["final_action"] == "UNASSIGNED"


def test_therapist_group_load_tie_break_is_deterministic(cohort_env):
    db, _, _ = cohort_env
    busy = add_therapist(db, name="Busy", email="busy@test.local")
    free = add_therapist(db, name="Free", email="free@test.local")
    db.add(models.TherapyGroup(name="Existing", diagnosis_focus=models.DiagnosisCategory.ANXIETY, therapist_id=busy.id, weekly_slot="WED_10:00", max_members=8))
    db.commit()
    add_patient(db, 1)
    add_patient(db, 2)
    first = form_cohorts(db, DEFAULT_PARAMETERS)["proposals"][0]
    second = form_cohorts(db, DEFAULT_PARAMETERS)["proposals"][0]
    assert first["proposed_therapist_id"] == free.id == second["proposed_therapist_id"]


def test_preview_is_read_only_for_groups_and_is_deterministic(cohort_env):
    db, client, headers = cohort_env
    add_therapist(db)
    add_patient(db, 1)
    add_patient(db, 2)
    existing = models.TherapyGroup(name="Manual group", diagnosis_focus=models.DiagnosisCategory.ANXIETY, max_members=8)
    db.add(existing)
    db.commit()
    group_count = db.query(models.TherapyGroup).count()
    membership_count = db.query(models.GroupMembership).count()
    first = preview(client, headers)
    second = preview(client, headers)
    assert db.query(models.TherapyGroup).count() == group_count
    assert db.query(models.GroupMembership).count() == membership_count
    assert db.get(models.TherapyGroup, existing.id).name == "Manual group"
    comparable = lambda result: [
        (proposal["selected_weekly_slot"], proposal["quality_score"], [m["patient_id"] for m in proposal["members"]])
        for proposal in result["proposals"]
    ]
    assert comparable(first) == comparable(second)


def test_run_creates_groups_and_memberships_without_patient_assignment_changes(cohort_env):
    db, client, headers = cohort_env
    add_therapist(db)
    patients = [add_patient(db, index) for index in range(2)]
    before_assignments = [patient.therapist_id for patient in patients]
    result = preview(client, headers)
    response = client.post(
        "/cohort-formation/run",
        headers=headers,
        json={"preview_run_id": result["run_id"], "proposal_ids": [result["proposals"][0]["proposal_id"]]},
    )
    assert response.status_code == 200, response.text
    assert db.query(models.TherapyGroup).count() == 1
    assert db.query(models.GroupMembership).count() == 2
    assert [db.get(models.Patient, patient.id).therapist_id for patient in patients] == before_assignments


def test_preview_can_add_patient_to_existing_compatible_group(cohort_env):
    db, client, headers = cohort_env
    therapist = add_therapist(db)
    patient = add_patient(db, 1)
    group = models.TherapyGroup(
        name="Existing anxiety group",
        diagnosis_focus=models.DiagnosisCategory.ANXIETY,
        therapist_id=therapist.id,
        weekly_slot="MON_10:00",
        max_members=4,
    )
    db.add(group)
    db.commit()
    result = preview(client, headers)
    proposal = next(item for item in result["proposals"] if item["final_action"] == "ADD_TO_EXISTING")
    assert proposal["target_group_id"] == group.id
    assert proposal["members"][0]["patient_id"] == patient.id
    response = client.post(
        "/cohort-formation/run",
        headers=headers,
        json={"preview_run_id": result["run_id"], "proposal_ids": [proposal["proposal_id"]]},
    )
    assert response.status_code == 200, response.text
    assert db.query(models.TherapyGroup).count() == 1
    assert db.query(models.GroupMembership).filter_by(group_id=group.id, patient_id=patient.id).count() == 1


def test_stale_failed_run_rolls_back_all_writes(cohort_env):
    db, client, headers = cohort_env
    add_therapist(db)
    first = add_patient(db, 1)
    add_patient(db, 2)
    result = preview(client, headers)
    first.weekly_availability = '["FRI_19:00"]'
    db.commit()
    before_groups = db.query(models.TherapyGroup).count()
    before_committed_runs = db.query(models.CohortFormationRun).filter(models.CohortFormationRun.run_type == "COMMITTED").count()
    response = client.post(
        "/cohort-formation/run",
        headers=headers,
        json={"preview_run_id": result["run_id"], "proposal_ids": [result["proposals"][0]["proposal_id"]]},
    )
    assert response.status_code == 409
    assert db.query(models.TherapyGroup).count() == before_groups
    assert db.query(models.CohortFormationRun).filter(models.CohortFormationRun.run_type == "COMMITTED").count() == before_committed_runs


def test_cohort_endpoints_enforce_admin_rbac_and_history(cohort_env):
    db, client, admin_headers = cohort_env
    therapist = add_therapist(db)
    user = models.User(email="nonadmin@test.local", hashed_password="unused", role=models.UserRole.THERAPIST, full_name="Non Admin", therapist_id=therapist.id)
    db.add(user)
    db.commit()
    db.refresh(user)
    therapist_headers = {"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"}
    assert client.post("/cohort-formation/preview", json=DEFAULT_PARAMETERS).status_code == 401
    assert client.post("/cohort-formation/preview", headers=therapist_headers, json=DEFAULT_PARAMETERS).status_code == 403
    created = preview(client, admin_headers)
    history = client.get("/cohort-formation/runs", headers=admin_headers)
    detail = client.get(f"/cohort-formation/runs/{created['run_id']}", headers=admin_headers)
    assert history.status_code == 200 and history.json()[0]["id"] == created["run_id"]
    assert detail.status_code == 200 and detail.json()["algorithm_version"]


def test_individual_smart_matching_behavior_and_persistence_are_unchanged(cohort_env):
    db, client, headers = cohort_env
    first = add_therapist(db, name="First", email="first@test.local", specialties="DEPRESSION")
    add_therapist(db, name="Second", email="second@test.local", specialties="DEPRESSION")
    patient = add_patient(
        db,
        1,
        diagnosis=models.DiagnosisCategory.DEPRESSION,
        severity=models.Severity.SEVERE,
        opted_in=False,
    )
    direct = matching_algorithm.run_matching(db)
    assert len(direct) == 1
    assert direct[0].patient_id == patient.id
    assert direct[0].therapist_id == first.id
    assert direct[0].score == 1.0
    assert direct[0].reasoning == "diagnosis specialty match, preferred approach match"

    response = client.post("/matching/run", headers=headers)
    assert response.status_code == 200
    assert response.json()["matches_made"] == 1
    assert db.query(models.MatchRecord).filter(models.MatchRecord.patient_id == patient.id).count() == 1
    assert client.post("/matching/run").status_code == 401


def test_cohort_formation_never_calls_individual_matching(monkeypatch, cohort_env):
    db, client, headers = cohort_env
    add_therapist(db)
    add_patient(db, 1)
    add_patient(db, 2)

    def forbidden_call(_db):
        raise AssertionError("individual matching must not run during cohort formation")

    monkeypatch.setattr(matching_algorithm, "run_matching", forbidden_call)
    assert client.post(
        "/cohort-formation/preview", headers=headers, json=DEFAULT_PARAMETERS
    ).status_code == 200


def test_required_availability_set_restricts_candidates_and_slot(cohort_env):
    db, client, headers = cohort_env
    add_therapist(db, availability='["MON_10:00","MON_17:00","WED_17:00","SAT_10:00","SUN_10:00"]')
    inside = [
        add_patient(db, 1, availability='["MON_10:00","MON_17:00"]'),
        add_patient(db, 2, availability='["MON_10:00","MON_17:00","WED_17:00"]'),
    ]
    outside = add_patient(db, 3, availability='["MON_10:00","SAT_10:00"]')

    unrestricted = form_cohorts(db, DEFAULT_PARAMETERS)
    assert {m["patient_id"] for m in unrestricted["proposals"][0]["members"]} == {
        inside[0].id, inside[1].id, outside.id,
    }

    result = preview(client, headers, required_availability_set="MON_WED_FRI")
    assert result["parameters"]["required_availability_set"] == "MON_WED_FRI"
    assert len(result["proposals"]) == 1
    proposal = result["proposals"][0]
    assert {m["patient_id"] for m in proposal["members"]} == {p.id for p in inside}
    assert proposal["selected_weekly_slot"] == "MON_17:00"
    assert set(proposal["common_availability"]) <= {"MON_17:00", "WED_17:00", "FRI_17:00"}
    excluded = next(row for row in result["unmatched"] if row["patient_id"] == outside.id)
    assert "MON_WED_FRI" in excluded["reasons"][0]


def test_required_availability_set_rejects_unknown_key(cohort_env):
    _, client, headers = cohort_env
    response = client.post(
        "/cohort-formation/preview",
        headers=headers,
        json={**DEFAULT_PARAMETERS, "required_availability_set": "EVERY_DAY"},
    )
    assert response.status_code == 422
