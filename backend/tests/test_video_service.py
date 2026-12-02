"""Focused integration coverage for the academic Jitsi meeting provider."""

from uuid import UUID
from urllib.parse import urlparse

from app.services import video_service


def test_video_service_room_name_does_not_interpolate_identity(monkeypatch):
    fixed_uuid = UUID("12345678-1234-4234-8234-123456789abc")
    monkeypatch.setattr(video_service.uuid, "uuid4", lambda: fixed_uuid)
    assert video_service.create_meeting_link(987654, 456789) == (
        "https://meet.jit.si/Solace-12345678-1234-4234-8234-123456789abc"
    )


def test_created_appointments_receive_unique_identity_free_jitsi_urls(
    client, admin_headers
):
    patient = client.get("/patients/", headers=admin_headers).json()[0]
    therapist = client.get("/therapists/", headers=admin_headers).json()[0]
    appointment_ids = []
    try:
        responses = [
            client.post(
                "/appointments/",
                headers=admin_headers,
                json={
                    "patient_id": patient["id"],
                    "therapist_id": therapist["id"],
                    "scheduled_at": scheduled_at,
                },
            )
            for scheduled_at in (
                "2030-01-15T10:00:00Z",
                "2030-01-16T10:00:00Z",
            )
        ]
        assert all(response.status_code == 201 for response in responses)
        bodies = [response.json() for response in responses]
        appointment_ids.extend(body["id"] for body in bodies)
        urls = [body["video_call_url"] for body in bodies]

        assert urls[0] != urls[1]
        for body, url in zip(bodies, urls):
            assert "video_call_url" in body
            parsed = urlparse(url)
            assert parsed.scheme == "https"
            assert parsed.netloc == "meet.jit.si"
            assert parsed.query == "" and parsed.fragment == ""
            room_name = parsed.path.removeprefix("/")
            assert room_name.startswith("Solace-")
            UUID(room_name.removeprefix("Solace-"))
            # The strict room format proves no supplied identity is embedded.
            assert parsed.path == f"/Solace-{room_name.removeprefix('Solace-')}"

            fetched = client.get(f"/appointments/{body['id']}", headers=admin_headers)
            assert fetched.status_code == 200
            assert fetched.json()["video_call_url"] == url
    finally:
        for appointment_id in appointment_ids:
            client.delete(f"/appointments/{appointment_id}", headers=admin_headers)
