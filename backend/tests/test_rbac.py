from datetime import timedelta

import pytest
from fastapi.routing import APIRoute

from app.core.security import create_access_token
from app.main import app
from app.seed_test_data import PASSWORD


def login_headers(client, email, password=PASSWORD):
    response = client.post("/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}

TEST_ACCOUNTS = [
    "admin1@mindpath.test",
    "admin2@mindpath.test",
    "admin3@mindpath.test",
    "therapist1@mindpath.test",
    "therapist2@mindpath.test",
    "therapist3@mindpath.test",
    "patient1@mindpath.test",
    "patient2@mindpath.test",
    "patient3@mindpath.test",
]


@pytest.mark.parametrize("email", TEST_ACCOUNTS)
def test_all_seeded_accounts_can_log_in(client, email):
    response = client.post("/auth/login", data={"username": email, "password": PASSWORD})
    assert response.status_code == 200
    assert response.json()["access_token"]


def test_invalid_password_is_401(client):
    response = client.post(
        "/auth/login",
        data={"username": "admin1@mindpath.test", "password": "not-the-password"},
    )
    assert response.status_code == 401


@pytest.mark.parametrize(
    "token",
    [
        "malformed-token",
        create_access_token({"sub": "1"}, expires_delta=timedelta(seconds=-1)),
    ],
)
def test_invalid_or_expired_token_is_401(client, token):
    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_auth_me_returns_current_user(client, therapist1_headers):
    response = client.get("/auth/me", headers=therapist1_headers)
    assert response.status_code == 200
    assert response.json()["email"] == "therapist1@mindpath.test"
    assert response.json()["role"] == "THERAPIST"


@pytest.mark.parametrize("role", ["ADMIN", "THERAPIST"])
def test_public_registration_cannot_choose_privileged_role(client, role):
    response = client.post(
        "/auth/register",
        json={
            "email": f"forbidden-{role.lower()}@mindpath.test",
            "password": PASSWORD,
            "full_name": "Forbidden Role",
            "role": role,
            "primary_diagnosis": "ANXIETY",
            "severity": "MILD",
        },
    )
    assert response.status_code == 422


def test_public_registration_creates_only_linked_patient(client, admin_headers):
    response = client.post(
        "/auth/register",
        json={
            "email": "self.registered@mindpath.test",
            "password": PASSWORD,
            "full_name": "Self Registered",
            "intake_responses": {
                "phq9": [1] * 9,
                "gad7": [0] * 7,
                "pc_ptsd5": [0] * 5,
                "ocd_screen": [0] * 5,
                "mania_screen": [0] * 5,
            },
        },
    )
    assert response.status_code == 200
    assert response.json()["role"] == "PATIENT"
    assert response.json()["patient_id"] is not None
    assert client.post(
        "/auth/login",
        data={"username": "self.registered@mindpath.test", "password": PASSWORD},
    ).status_code == 200
    assert client.delete(
        f"/users/{response.json()['id']}", headers=admin_headers
    ).status_code == 200


def test_every_business_operation_requires_authentication(client):
    failures = []
    public = {("GET", "/"), ("POST", "/auth/login"), ("POST", "/auth/register")}
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        path = route.path
        for param in route.param_convertors:
            path = path.replace(f"{{{param}}}", "999999")
        for method in route.methods:
            if (method, route.path) in public:
                continue
            response = client.request(method, path, json={})
            if response.status_code != 401:
                failures.append((method, route.path, response.status_code))
    assert failures == []


def test_admin_can_read_every_practice_area(client, admin_headers):
    endpoints = [
        "/patients/",
        "/therapists/",
        "/appointments/",
        "/groups/",
        "/billing/",
        "/matching/records",
        "/users/",
    ]
    for endpoint in endpoints:
        response = client.get(endpoint, headers=admin_headers)
        assert response.status_code == 200, (endpoint, response.text)


def test_admin_can_create_edit_assign_and_delete_safe_patient(client, admin_headers):
    therapists = client.get("/therapists/", headers=admin_headers).json()
    created = client.post(
        "/patients/",
        headers=admin_headers,
        json={
            "full_name": "Temporary Patient",
            "email": "temporary.patient@mindpath.test",
            "primary_diagnosis": "DEPRESSION",
            "severity": "MILD",
            "preferred_approach": "CBT",
        },
    )
    assert created.status_code == 201
    patient_id = created.json()["id"]
    updated = client.patch(
        f"/patients/{patient_id}",
        headers=admin_headers,
        json={"full_name": "Updated Patient", "therapist_id": therapists[0]["id"]},
    )
    assert updated.status_code == 200
    assert updated.json()["therapist_id"] == therapists[0]["id"]
    deleted = client.delete(f"/patients/{patient_id}", headers=admin_headers)
    assert deleted.status_code == 200


def test_admin_manages_linked_therapist_account(client, admin_headers):
    created = client.post(
        "/users/",
        headers=admin_headers,
        json={
            "email": "temporary.therapist@mindpath.test",
            "password": PASSWORD,
            "full_name": "Temporary Therapist",
            "role": "THERAPIST",
            "therapist": {
                "approaches": "CBT",
                "specialties": "ANXIETY",
                "max_caseload": 5,
            },
        },
    )
    assert created.status_code == 201
    user = created.json()
    assert user["therapist_id"] is not None
    assert client.post(
        "/auth/login",
        data={"username": "temporary.therapist@mindpath.test", "password": PASSWORD},
    ).status_code == 200
    updated = client.patch(
        f"/users/{user['id']}",
        headers=admin_headers,
        json={
            "full_name": "Updated Therapist",
            "therapist": {
                "approaches": "ACT",
                "specialties": "OCD",
                "max_caseload": 7,
            },
        },
    )
    assert updated.status_code == 200
    assert updated.json()["full_name"] == "Updated Therapist"
    assert client.delete(f"/users/{user['id']}", headers=admin_headers).status_code == 200


def test_admin_can_run_matching(client, admin_headers):
    response = client.post("/matching/run", headers=admin_headers)
    assert response.status_code == 200
    assert "matches_made" in response.json()


def test_admin_manages_groups_and_billing(client, admin_headers):
    therapist_id = client.get("/therapists/", headers=admin_headers).json()[0]["id"]
    patient_id = client.get("/patients/", headers=admin_headers).json()[0]["id"]
    group = client.post(
        "/groups/",
        headers=admin_headers,
        json={
            "name": "Temporary Group",
            "diagnosis_focus": "ANXIETY",
            "therapist_id": therapist_id,
            "max_members": 4,
        },
    )
    assert group.status_code == 201
    group_id = group.json()["id"]
    assert client.patch(
        f"/groups/{group_id}", headers=admin_headers, json={"weekly_slot": "FRI_10:00"}
    ).status_code == 200
    assert client.post(
        f"/groups/{group_id}/members", headers=admin_headers, json={"patient_id": patient_id}
    ).status_code == 201
    assert client.delete(
        f"/groups/{group_id}/members/{patient_id}", headers=admin_headers
    ).status_code == 200
    assert client.delete(f"/groups/{group_id}", headers=admin_headers).status_code == 200

    bill = client.post(
        "/billing/",
        headers=admin_headers,
        json={"patient_id": patient_id, "amount": 25.0, "paid": False},
    )
    assert bill.status_code == 201
    paid = client.patch(f"/billing/{bill.json()['id']}/mark-paid", headers=admin_headers)
    assert paid.status_code == 200
    assert paid.json()["paid"] is True


@pytest.mark.parametrize(
    ("email", "expected_patient"),
    [
        ("therapist1@mindpath.test", "Luca Ferri"),
        ("therapist2@mindpath.test", "Giulia Romano"),
    ],
)
def test_therapist_patient_filtering_is_dynamic(client, email, expected_patient):
    headers = login_headers(client, email)
    response = client.get("/patients/", headers=headers)
    assert response.status_code == 200
    returned = response.json()
    assert expected_patient in [patient["full_name"] for patient in returned]
    own_profile = client.get("/therapists/me", headers=headers).json()
    assert all(patient["therapist_id"] == own_profile["id"] for patient in returned)


def test_therapist_isolation_and_permissions(
    client, therapist1_headers, admin_headers
):
    all_patients = client.get("/patients/", headers=admin_headers).json()
    luca = next(patient for patient in all_patients if patient["full_name"] == "Luca Ferri")
    giulia = next(patient for patient in all_patients if patient["full_name"] == "Giulia Romano")

    assert client.get(f"/patients/{giulia['id']}", headers=therapist1_headers).status_code == 404
    appointments = client.get("/appointments/", headers=therapist1_headers)
    assert appointments.status_code == 200
    therapist_patient_ids = {
        patient["id"] for patient in all_patients
        if patient["therapist_id"] == luca["therapist_id"]
    }
    assert {item["patient_id"] for item in appointments.json()} <= therapist_patient_ids
    assert luca["id"] in {item["patient_id"] for item in appointments.json()}
    groups = client.get("/groups/", headers=therapist1_headers)
    assert groups.status_code == 200
    assert len(groups.json()) == 1

    own_note = client.post(
        "/session-notes/",
        headers=therapist1_headers,
        json={"patient_id": luca["id"], "raw_text": "Luca made thoughtful progress today."},
    )
    assert own_note.status_code == 201
    assert own_note.json()["sentiment_score"] is not None
    assert client.post(
        "/session-notes/",
        headers=therapist1_headers,
        json={"patient_id": giulia["id"], "raw_text": "Forbidden note"},
    ).status_code == 404
    assert client.get(
        f"/session-notes/?patient_id={giulia['id']}", headers=therapist1_headers
    ).status_code == 404

    for method, endpoint in [
        ("GET", "/billing/"),
        ("POST", "/matching/run"),
        ("GET", "/therapists/"),
    ]:
        assert client.request(method, endpoint, headers=therapist1_headers).status_code == 403


def test_patient_isolation_and_exercise_completion(
    client, patient1_headers, admin_headers
):
    patients = client.get("/patients/", headers=admin_headers).json()
    luca = next(patient for patient in patients if patient["full_name"] == "Luca Ferri")
    giulia = next(patient for patient in patients if patient["full_name"] == "Giulia Romano")

    appointments = client.get("/appointments/", headers=patient1_headers)
    assert appointments.status_code == 200
    assert {item["patient_id"] for item in appointments.json()} == {luca["id"]}
    assert all(item["video_call_url"] for item in appointments.json())
    mood = client.get("/mood-logs/", headers=patient1_headers)
    assert mood.status_code == 200
    assert {item["patient_id"] for item in mood.json()} == {luca["id"]}
    assert client.post(
        "/mood-logs/",
        headers=patient1_headers,
        json={"patient_id": luca["id"], "mood_score": 8, "note": "Test check-in"},
    ).status_code == 201
    assert client.post(
        "/mood-logs/",
        headers=patient1_headers,
        json={"patient_id": giulia["id"], "mood_score": 8},
    ).status_code == 403

    assignments = client.get("/exercises/assignments", headers=patient1_headers)
    assert assignments.status_code == 200
    assert {item["patient_id"] for item in assignments.json()} == {luca["id"]}
    own_assignment = next(
        item for item in assignments.json() if item["status"] in {"ASSIGNED", "STARTED"}
    )
    assert client.post(
        "/exercises/completions",
        headers=patient1_headers,
        json={
            "assignment_id": own_assignment["id"],
            "completed": True,
            "helpfulness_rating": 5,
            "mood_before": 6,
            "mood_after": 8,
            "perceived_difficulty": 2,
        },
    ).status_code == 201
    refreshed = client.get("/exercises/assignments", headers=patient1_headers).json()
    assert next(item for item in refreshed if item["id"] == own_assignment["id"])["completed"] is True

    patient2_assignments = client.get(
        f"/exercises/assignments?patient_id={giulia['id']}", headers=admin_headers
    ).json()
    assert client.post(
        "/exercises/completions",
        headers=patient1_headers,
        json={
            "assignment_id": patient2_assignments[0]["id"],
            "completed": True,
            "helpfulness_rating": 3,
            "mood_before": 5,
            "mood_after": 5,
            "perceived_difficulty": 3,
        },
    ).status_code == 404

    forbidden = [
        "/session-notes/",
        "/patients/",
        "/therapists/",
        "/matching/records",
        "/groups/",
        "/billing/",
    ]
    for endpoint in forbidden:
        assert client.get(endpoint, headers=patient1_headers).status_code == 403
