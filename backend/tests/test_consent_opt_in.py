"""Patient group-therapy consent drives group_therapy_opt_in for that patient only."""

from tests.conftest import login_headers


def _by_name(client, admin_headers):
    return {p["full_name"]: p for p in client.get("/patients/", headers=admin_headers).json()}


def _opt_in(client, admin_headers, patient_id):
    return client.get(f"/patients/{patient_id}", headers=admin_headers).json()["group_therapy_opt_in"]


def test_group_consent_grant_and_withdraw_drive_own_opt_in(
    client, admin_headers, patient1_headers
):
    patients = _by_name(client, admin_headers)
    luca, giulia = patients["Luca Ferri"], patients["Giulia Romano"]
    originals = {p["id"]: p["group_therapy_opt_in"] for p in (luca, giulia)}
    try:
        client.patch(f"/patients/{luca['id']}", headers=admin_headers, json={"group_therapy_opt_in": False})
        client.patch(f"/patients/{giulia['id']}", headers=admin_headers, json={"group_therapy_opt_in": True})

        granted = client.post(
            "/consent/", headers=patient1_headers,
            json={"patient_id": luca["id"], "consent_type": "group_therapy", "granted": True},
        )
        assert granted.status_code == 201, granted.text
        assert _opt_in(client, admin_headers, luca["id"]) is True
        assert _opt_in(client, admin_headers, giulia["id"]) is True

        withdrawn = client.patch(f"/consent/{granted.json()['id']}", headers=patient1_headers, json={"granted": False})
        assert withdrawn.status_code == 200
        assert _opt_in(client, admin_headers, luca["id"]) is False
        assert _opt_in(client, admin_headers, giulia["id"]) is True

        regranted = client.patch(f"/consent/{granted.json()['id']}", headers=patient1_headers, json={"granted": True})
        assert regranted.status_code == 200
        assert _opt_in(client, admin_headers, luca["id"]) is True

        # A newer withdrawal record wins over the older granted one (latest by granted_at, then id).
        newer = client.post(
            "/consent/", headers=patient1_headers,
            json={"patient_id": luca["id"], "consent_type": "group_therapy", "granted": False},
        )
        assert newer.status_code == 201
        assert _opt_in(client, admin_headers, luca["id"]) is False
    finally:
        for patient_id, value in originals.items():
            client.patch(f"/patients/{patient_id}", headers=admin_headers, json={"group_therapy_opt_in": value})


def test_other_consent_types_leave_opt_in_unchanged(client, admin_headers, patient1_headers):
    luca = _by_name(client, admin_headers)["Luca Ferri"]
    original = luca["group_therapy_opt_in"]
    try:
        for value in (True, False):
            client.patch(f"/patients/{luca['id']}", headers=admin_headers, json={"group_therapy_opt_in": value})
            record = client.post(
                "/consent/", headers=patient1_headers,
                json={"patient_id": luca["id"], "consent_type": "data_processing", "granted": not value},
            )
            assert record.status_code == 201
            assert _opt_in(client, admin_headers, luca["id"]) is value
            assert client.patch(
                f"/consent/{record.json()['id']}", headers=patient1_headers, json={"granted": value}
            ).status_code == 200
            assert _opt_in(client, admin_headers, luca["id"]) is value
    finally:
        client.patch(f"/patients/{luca['id']}", headers=admin_headers, json={"group_therapy_opt_in": original})


def test_cannot_touch_another_patients_consent_or_flag(
    client, admin_headers, patient1_headers
):
    patients = _by_name(client, admin_headers)
    luca, giulia = patients["Luca Ferri"], patients["Giulia Romano"]
    giulia_headers = login_headers(client, "patient2@mindpath.test")
    original = giulia["group_therapy_opt_in"]
    record = client.post(
        "/consent/", headers=giulia_headers,
        json={"patient_id": giulia["id"], "consent_type": "group_therapy", "granted": True},
    )
    assert record.status_code == 201
    try:
        assert _opt_in(client, admin_headers, giulia["id"]) is True
        assert client.post(
            "/consent/", headers=patient1_headers,
            json={"patient_id": giulia["id"], "consent_type": "group_therapy", "granted": False},
        ).status_code == 403
        assert client.patch(
            f"/consent/{record.json()['id']}", headers=patient1_headers, json={"granted": False}
        ).status_code == 404
        assert _opt_in(client, admin_headers, giulia["id"]) is True
        for headers in (admin_headers, login_headers(client, "therapist2@mindpath.test")):
            assert client.post(
                "/consent/", headers=headers,
                json={"patient_id": giulia["id"], "consent_type": "group_therapy", "granted": False},
            ).status_code == 403
        assert _opt_in(client, admin_headers, giulia["id"]) is True
    finally:
        client.patch(f"/consent/{record.json()['id']}", headers=giulia_headers, json={"granted": False})
        client.patch(f"/patients/{giulia['id']}", headers=admin_headers, json={"group_therapy_opt_in": original})
