"""Named availability sets, patient self-service availability, therapist suitability."""

import json

from app.utils.availability import AVAILABILITY_SETS


def _patients(client, admin_headers):
    patients = client.get("/patients/", headers=admin_headers).json()
    luca = next(p for p in patients if p["full_name"] == "Luca Ferri")
    giulia = next(p for p in patients if p["full_name"] == "Giulia Romano")
    return luca, giulia


def test_availability_sets_shape_for_every_role(
    client, admin_headers, therapist1_headers, patient1_headers
):
    for headers in (admin_headers, therapist1_headers, patient1_headers):
        response = client.get("/availability-sets", headers=headers)
        assert response.status_code == 200
        body = response.json()
        assert [row["key"] for row in body] == list(AVAILABILITY_SETS)
        assert len(body) == 4
        for row in body:
            assert set(row) == {"key", "label", "slots"}
            assert row["slots"] == list(AVAILABILITY_SETS[row["key"]])
            assert row["label"]
    assert client.get("/availability-sets").status_code == 401


def test_patient_sets_only_own_availability(client, admin_headers, patient1_headers):
    luca, giulia = _patients(client, admin_headers)
    giulia_before = giulia["weekly_availability"]
    try:
        response = client.patch(
            "/patients/me/availability",
            headers=patient1_headers,
            json={"availability_sets": ["SAT_SUN"]},
        )
        assert response.status_code == 200, response.text
        assert response.json() == {"availability_sets": ["SAT_SUN"], "slots": ["SAT_10:00", "SUN_10:00"]}
        stored = client.get(f"/patients/{luca['id']}", headers=admin_headers).json()
        assert json.loads(stored["weekly_availability"]) == ["SAT_10:00", "SUN_10:00"]
        assert client.get("/patients/me/availability", headers=patient1_headers).json()["availability_sets"] == ["SAT_SUN"]
        refreshed_giulia = client.get(f"/patients/{giulia['id']}", headers=admin_headers).json()
        assert refreshed_giulia["weekly_availability"] == giulia_before
        for body in (
            {"availability_sets": ["NOPE"]},
            {"availability_sets": ["SAT_SUN", "NOPE"]},
            {"availability_sets": []},
            {"availability_set": "SAT_SUN"},
            {"availability_sets": ["SAT_SUN"], "patient_id": giulia["id"]},
        ):
            assert client.patch(
                "/patients/me/availability", headers=patient1_headers, json=body
            ).status_code == 422, body
        assert client.get("/patients/me/availability", headers=patient1_headers).json()["slots"] == ["SAT_10:00", "SUN_10:00"]
    finally:
        client.patch(
            f"/patients/{luca['id']}",
            headers=admin_headers,
            json={"weekly_availability": luca["weekly_availability"]},
        )


def test_patient_multi_select_stores_union_and_reports_contained_sets(
    client, admin_headers, patient1_headers
):
    luca, _ = _patients(client, admin_headers)
    try:
        response = client.patch(
            "/patients/me/availability",
            headers=patient1_headers,
            json={"availability_sets": ["MON_WED_FRI", "SAT_SUN", "mon_wed_fri"]},
        )
        assert response.status_code == 200, response.text
        union = ["MON_17:00", "WED_17:00", "FRI_17:00", "SAT_10:00", "SUN_10:00"]
        assert response.json() == {"availability_sets": ["MON_WED_FRI", "SAT_SUN"], "slots": union}
        stored = client.get(f"/patients/{luca['id']}", headers=admin_headers).json()
        assert json.loads(stored["weekly_availability"]) == union

        # Union of MON_WED_FRI and TUE_THU_SAT also fully contains MON_TUE_WED.
        client.patch(
            "/patients/me/availability",
            headers=patient1_headers,
            json={"availability_sets": ["MON_WED_FRI", "TUE_THU_SAT"]},
        )
        current = client.get("/patients/me/availability", headers=patient1_headers).json()
        assert current["availability_sets"] == ["MON_WED_FRI", "MON_TUE_WED", "TUE_THU_SAT"]
        assert current["slots"] == ["MON_17:00", "TUE_17:00", "WED_17:00", "THU_17:00", "FRI_17:00", "SAT_17:00"]
    finally:
        client.patch(
            f"/patients/{luca['id']}",
            headers=admin_headers,
            json={"weekly_availability": luca["weekly_availability"]},
        )


def test_non_patients_cannot_use_self_service_availability(
    client, admin_headers, therapist1_headers
):
    for headers in (admin_headers, therapist1_headers):
        assert client.patch(
            "/patients/me/availability", headers=headers, json={"availability_sets": ["SAT_SUN"]}
        ).status_code == 403
        assert client.get("/patients/me/availability", headers=headers).status_code == 403


def test_patient_cannot_use_clinical_patient_patch(client, admin_headers, patient1_headers):
    luca, _ = _patients(client, admin_headers)
    assert client.patch(
        f"/patients/{luca['id']}", headers=patient1_headers, json={"weekly_availability": '["SAT_10:00"]'}
    ).status_code == 403


def test_therapist_sets_suitability_only_for_assigned_patients(
    client, admin_headers, therapist1_headers
):
    luca, giulia = _patients(client, admin_headers)
    original = luca["group_therapy_suitable"]
    try:
        for value in (True, False):
            response = client.patch(
                f"/patients/{luca['id']}", headers=therapist1_headers, json={"group_therapy_suitable": value}
            )
            assert response.status_code == 200, response.text
            assert response.json()["group_therapy_suitable"] is value
        for field, value in [
            ("group_therapy_opt_in", True),
            ("weekly_availability", '["SAT_10:00"]'),
            ("severity", "MILD"),
        ]:
            assert client.patch(
                f"/patients/{luca['id']}", headers=therapist1_headers, json={field: value}
            ).status_code == 403
        assert client.patch(
            f"/patients/{luca['id']}",
            headers=therapist1_headers,
            json={"group_therapy_suitable": True, "group_therapy_opt_in": True},
        ).status_code == 403
        assert client.patch(
            f"/patients/{giulia['id']}", headers=therapist1_headers, json={"group_therapy_suitable": True}
        ).status_code == 404
        assert client.get(f"/patients/{giulia['id']}", headers=admin_headers).json()["group_therapy_suitable"] == giulia["group_therapy_suitable"]
    finally:
        client.patch(
            f"/patients/{luca['id']}", headers=admin_headers, json={"group_therapy_suitable": original}
        )


def test_end_to_end_patient_becomes_groupable(client, admin_headers, patient1_headers):
    from tests.conftest import login_headers

    patients = client.get("/patients/", headers=admin_headers).json()
    luca = next(p for p in patients if p["full_name"] == "Luca Ferri")
    matteo = next(p for p in patients if p["full_name"] == "Matteo Esposito")
    people = [
        (luca, patient1_headers, login_headers(client, "therapist1@mindpath.test")),
        (matteo, login_headers(client, "patient3@mindpath.test"), login_headers(client, "therapist3@mindpath.test")),
    ]
    params = {"minimum_group_size": 2, "maximum_group_size": 8, "allowed_severity_distance": 1, "max_therapist_groups": 4}
    consent_ids = []
    try:
        for patient, patient_headers, therapist_headers in people:
            consent = client.post(
                "/consent/", headers=patient_headers,
                json={"patient_id": patient["id"], "consent_type": "group_therapy", "granted": True},
            )
            assert consent.status_code == 201
            consent_ids.append((consent.json()["id"], patient_headers))
            assert client.patch(
                "/patients/me/availability", headers=patient_headers, json={"availability_sets": ["MON_WED_FRI"]}
            ).status_code == 200
            assert client.patch(
                f"/patients/{patient['id']}", headers=therapist_headers, json={"group_therapy_suitable": True}
            ).status_code == 200
            # Opt-in now follows the patient's own consent; no admin step needed.
            assert client.get(f"/patients/{patient['id']}", headers=admin_headers).json()["group_therapy_opt_in"] is True

        overlapping = client.post(
            "/cohort-formation/preview", headers=admin_headers,
            json={**params, "required_availability_set": "MON_TUE_WED"},
        ).json()
        ids = {luca["id"], matteo["id"]}
        grouped = [
            proposal for proposal in overlapping["proposals"]
            if ids <= {member["patient_id"] for member in proposal["members"]}
        ]
        assert len(grouped) == 1
        assert grouped[0]["selected_weekly_slot"] in {"MON_17:00", "WED_17:00"}
        eligibility_words = ("consent", "opted", "suitable", "availability")
        for row in overlapping["unmatched"]:
            if row["patient_id"] in ids:
                assert not any(word in reason.lower() for reason in row["reasons"] for word in eligibility_words)

        disjoint = client.post(
            "/cohort-formation/preview", headers=admin_headers,
            json={**params, "required_availability_set": "SAT_SUN"},
        ).json()
        assert not any(
            member["patient_id"] in ids for proposal in disjoint["proposals"] for member in proposal["members"]
        )
    finally:
        for consent_id, patient_headers in consent_ids:
            client.patch(f"/consent/{consent_id}", headers=patient_headers, json={"granted": False})
        for patient, _, _ in people:
            client.patch(
                f"/patients/{patient['id']}", headers=admin_headers,
                json={
                    "group_therapy_opt_in": patient["group_therapy_opt_in"],
                    "group_therapy_suitable": patient["group_therapy_suitable"],
                    "weekly_availability": patient["weekly_availability"],
                },
            )
