"""Validation and normalization for weekly availability slots."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable


WEEKDAY_ORDER = {
    "MON": 0,
    "TUE": 1,
    "WED": 2,
    "THU": 3,
    "FRI": 4,
    "SAT": 5,
    "SUN": 6,
}
SLOT_PATTERN = re.compile(r"^(MON|TUE|WED|THU|FRI|SAT|SUN)_(\d{2}):(\d{2})$")


def normalize_slot(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Availability slots must be strings")
    slot = value.strip().upper()
    match = SLOT_PATTERN.fullmatch(slot)
    if not match:
        raise ValueError(f"Invalid availability slot '{value}'. Use a value like MON_09:00")
    hour, minute = int(match.group(2)), int(match.group(3))
    if hour > 23 or minute > 59:
        raise ValueError(f"Invalid time in availability slot '{value}'")
    return f"{match.group(1)}_{hour:02d}:{minute:02d}"


def slot_sort_key(slot: str) -> tuple[int, int, int]:
    normalized = normalize_slot(slot)
    weekday, clock = normalized.split("_", 1)
    hour, minute = (int(part) for part in clock.split(":"))
    return WEEKDAY_ORDER[weekday], hour, minute


def parse_availability(value: str | Iterable[str] | None) -> set[str]:
    """Parse JSON/list input into a validated set of canonical weekly slots."""
    if value is None or value == "":
        return set()
    raw = value
    if isinstance(value, str):
        try:
            raw = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError("Availability must be a JSON array of weekly slots") from exc
    if isinstance(raw, (str, bytes)) or not isinstance(raw, Iterable):
        raise ValueError("Availability must be a JSON array of weekly slots")
    return {normalize_slot(slot) for slot in raw}


def serialize_availability(value: str | Iterable[str] | None) -> str | None:
    slots = parse_availability(value)
    if not slots:
        return None
    return json.dumps(sorted(slots, key=slot_sort_key), separators=(",", ":"))


def normalize_optional_availability(value: str | Iterable[str] | None) -> str | None:
    return serialize_availability(value)


# Single source of truth for the named weekly availability bundles offered to
# patients (self-service picker) and admins (cohort-formation filter).
# Keys are stable API identifiers; values are canonical "DAY_HH:MM" slots.
AVAILABILITY_SETS: dict[str, tuple[str, ...]] = {
    "MON_WED_FRI": ("MON_17:00", "WED_17:00", "FRI_17:00"),
    "MON_TUE_WED": ("MON_17:00", "TUE_17:00", "WED_17:00"),
    "TUE_THU_SAT": ("TUE_17:00", "THU_17:00", "SAT_17:00"),
    "SAT_SUN": ("SAT_10:00", "SUN_10:00"),
}
for _key, _slots in AVAILABILITY_SETS.items():
    assert all(normalize_slot(slot) == slot for slot in _slots), _key


def availability_set_slots(key: str) -> list[str]:
    """Return the canonical slots for a set key, or raise ValueError."""
    normalized = key.strip().upper() if isinstance(key, str) else key
    if normalized not in AVAILABILITY_SETS:
        raise ValueError(
            f"Unknown availability set '{key}'. Use one of: {', '.join(AVAILABILITY_SETS)}"
        )
    return list(AVAILABILITY_SETS[normalized])


def availability_set_label(key: str) -> str:
    slots = AVAILABILITY_SETS[key]
    days = ", ".join(slot.split("_", 1)[0].title() for slot in slots)
    times = sorted({slot.split("_", 1)[1] for slot in slots})
    return f"{days} at {' / '.join(times)}"


def matching_availability_set(value: str | Iterable[str] | None) -> str | None:
    """Return the set key whose slots exactly equal the stored availability, if any."""
    try:
        slots = parse_availability(value)
    except ValueError:
        return None
    for key, set_slots in AVAILABILITY_SETS.items():
        if slots == set(set_slots):
            return key
    return None


def matching_availability_sets(value: str | Iterable[str] | None) -> list[str]:
    """Return every set key whose slots are all contained in the stored availability."""
    try:
        slots = parse_availability(value)
    except ValueError:
        return []
    return [key for key, set_slots in AVAILABILITY_SETS.items() if slots and set(set_slots) <= slots]
