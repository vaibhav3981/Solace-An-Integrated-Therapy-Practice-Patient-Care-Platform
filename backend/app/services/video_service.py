"""
3rd-party service wrapper: video conferencing.

For this academic prototype, Jitsi Meet is the lightweight demonstration
provider: a unique room URL can be created without an SDK, API key, or network
request. A production deployment can replace this implementation with an
approved provider while preserving the `create_meeting_link` abstraction and
the existing appointment workflow.
"""

import uuid


def create_meeting_link(patient_id: int, therapist_id: int) -> str:
    """Return a unique, identity-free Jitsi room URL for a new appointment."""
    room_name = f"Solace-{uuid.uuid4()}"
    return f"https://meet.jit.si/{room_name}"
