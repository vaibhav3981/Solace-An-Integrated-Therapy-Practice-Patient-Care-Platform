"""Personalized, explainable multi-signal early-warning algorithm.

This module detects meaningful change from a patient's own baseline. It is
clinical decision support, not a diagnosis, relapse guarantee, crisis score,
or substitute for clinician judgment.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from statistics import mean, pstdev

from .. import models


ALGORITHM_VERSION = "relapse-early-warning-v1"
RELAPSE_WARNING_V1 = {
    "baseline_days": 60,
    "recent_days": 14,
    "weights": {"mood": 0.45, "sentiment": 0.30, "attendance": 0.25},
    "minimum_mood_baseline_records": 4,
    "minimum_mood_recent_records": 2,
    "minimum_sentiment_baseline_records": 3,
    "minimum_sentiment_recent_records": 1,
    "minimum_attendance_baseline_records": 3,
    "minimum_attendance_recent_records": 1,
    "minimum_mood_deviation": 1.0,
    "minimum_sentiment_deviation": 0.15,
    "cancelled_event_value": 0.4,
    "risk_thresholds": {"elevated": 0.30, "high": 0.60},
    "high_increase_alert_delta": 0.15,
    "alert_cooldown_hours": 24,
}

if not math.isclose(sum(RELAPSE_WARNING_V1["weights"].values()), 1.0):
    raise RuntimeError("Relapse early-warning signal weights must sum to 1.0")


def risk_requirements() -> dict:
    """Expose evidence thresholds from the calculation's single configuration."""
    return {
        "windows": {
            "baseline_days": RELAPSE_WARNING_V1["baseline_days"],
            "recent_days": RELAPSE_WARNING_V1["recent_days"],
        },
        "signals": {
            "mood": {
                "baseline_minimum": RELAPSE_WARNING_V1["minimum_mood_baseline_records"],
                "recent_minimum": RELAPSE_WARNING_V1["minimum_mood_recent_records"],
            },
            "sentiment": {
                "baseline_minimum": RELAPSE_WARNING_V1["minimum_sentiment_baseline_records"],
                "recent_minimum": RELAPSE_WARNING_V1["minimum_sentiment_recent_records"],
            },
            "attendance": {
                "baseline_minimum": RELAPSE_WARNING_V1["minimum_attendance_baseline_records"],
                "recent_minimum": RELAPSE_WARNING_V1["minimum_attendance_recent_records"],
            },
        },
    }


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _value(row, name):
    return row.get(name) if isinstance(row, dict) else getattr(row, name)


def _finite_number(value, minimum=None, maximum=None):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if minimum is not None and number < minimum:
        return None
    if maximum is not None and number > maximum:
        return None
    return number


def _normalized_z(baseline, recent, deviation, floor):
    z = max(0.0, (baseline - recent) / max(deviation, floor))
    return z, min(1.0, z / 3.0)


def _period(timestamp, baseline_start, recent_start, now):
    timestamp = _aware(timestamp)
    if timestamp > now or timestamp < baseline_start:
        return None
    return "recent" if timestamp >= recent_start else "baseline"


def _trend_signal(rows, *, timestamp_field, value_field, minimum, maximum,
                  baseline_start, recent_start, now, baseline_min, recent_min,
                  deviation_floor, label):
    values = {"baseline": [], "recent": []}
    invalid = 0
    missing = 0
    seen = set()
    for row in rows:
        timestamp = _value(row, timestamp_field)
        period = _period(timestamp, baseline_start, recent_start, now)
        if period is None:
            continue
        raw = _value(row, value_field)
        value = _finite_number(raw, minimum, maximum)
        if value is None:
            missing += raw is None
            invalid += raw is not None
            continue
        # Exact duplicate observations at the same timestamp are counted once.
        key = (timestamp.isoformat(), value)
        if key in seen:
            continue
        seen.add(key)
        values[period].append(value)
    base = values["baseline"]
    recent = values["recent"]
    available = len(base) >= baseline_min and len(recent) >= recent_min
    result = {
        "available": available,
        "record_count_baseline": len(base),
        "record_count_recent": len(recent),
        "missing_value_count": missing,
        "invalid_value_count": invalid,
        "baseline_mean": round(mean(base), 4) if base else None,
        "baseline_deviation": round(pstdev(base), 4) if len(base) > 1 else (0.0 if base else None),
        "recent_mean": round(mean(recent), 4) if recent else None,
        "raw_change": None,
        "standardized_change": None,
        "normalized_signal": None,
        "reason": None,
    }
    if not available:
        result["reason"] = f"Insufficient {label} history"
        return result
    raw_change = result["baseline_mean"] - result["recent_mean"]
    z, normalized = _normalized_z(
        result["baseline_mean"], result["recent_mean"],
        result["baseline_deviation"], deviation_floor,
    )
    result.update({
        "raw_change": round(raw_change, 4),
        "standardized_change": round(z, 4),
        "normalized_signal": round(normalized, 6),
    })
    return result


def _attendance_signal(appointments, *, baseline_start, recent_start, now):
    values = {"baseline": [], "recent": []}
    recent_counts = {"no_shows": 0, "cancellations": 0, "completed": 0}
    past_scheduled = 0
    event_values = {
        models.AppointmentStatus.COMPLETED.value: 0.0,
        models.AppointmentStatus.CANCELLED.value: RELAPSE_WARNING_V1["cancelled_event_value"],
        models.AppointmentStatus.NO_SHOW.value: 1.0,
    }
    for row in appointments:
        timestamp = _aware(_value(row, "scheduled_at"))
        status = _value(row, "status")
        status = status.value if hasattr(status, "value") else str(status)
        if timestamp > now:
            continue
        if status == models.AppointmentStatus.SCHEDULED.value:
            if timestamp < now:
                past_scheduled += 1
            continue
        period = _period(timestamp, baseline_start, recent_start, now)
        if period is None or status not in event_values:
            continue
        values[period].append(event_values[status])
        if period == "recent":
            if status == models.AppointmentStatus.NO_SHOW.value:
                recent_counts["no_shows"] += 1
            elif status == models.AppointmentStatus.CANCELLED.value:
                recent_counts["cancellations"] += 1
            elif status == models.AppointmentStatus.COMPLETED.value:
                recent_counts["completed"] += 1
    base, recent = values["baseline"], values["recent"]
    available = (
        len(base) >= RELAPSE_WARNING_V1["minimum_attendance_baseline_records"]
        and len(recent) >= RELAPSE_WARNING_V1["minimum_attendance_recent_records"]
    )
    baseline_rate = mean(base) if base else None
    recent_rate = mean(recent) if recent else None
    signal = max(0.0, recent_rate - baseline_rate) if available else None
    return {
        "available": available,
        "record_count_baseline": len(base),
        "record_count_recent": len(recent),
        "baseline_event_rate": round(baseline_rate, 4) if baseline_rate is not None else None,
        "recent_event_rate": round(recent_rate, 4) if recent_rate is not None else None,
        "raw_change": round(recent_rate - baseline_rate, 4) if available else None,
        "normalized_signal": round(min(1.0, signal), 6) if signal is not None else None,
        "recent_no_shows": recent_counts["no_shows"],
        "recent_cancellations": recent_counts["cancellations"],
        "recent_completed": recent_counts["completed"],
        "past_scheduled_count": past_scheduled,
        "reason": None if available else "Insufficient attendance history",
    }


def calculate_risk(patient_id, mood_logs, session_notes, appointments, *, now=None):
    """Calculate one deterministic personalized risk explanation."""
    now = _aware(now or datetime.now(timezone.utc))
    recent_start = now - timedelta(days=RELAPSE_WARNING_V1["recent_days"])
    baseline_start = recent_start - timedelta(days=RELAPSE_WARNING_V1["baseline_days"])
    mood = _trend_signal(
        mood_logs, timestamp_field="logged_at", value_field="mood_score", minimum=1, maximum=10,
        baseline_start=baseline_start, recent_start=recent_start, now=now,
        baseline_min=RELAPSE_WARNING_V1["minimum_mood_baseline_records"],
        recent_min=RELAPSE_WARNING_V1["minimum_mood_recent_records"],
        deviation_floor=RELAPSE_WARNING_V1["minimum_mood_deviation"], label="mood",
    )
    sentiment = _trend_signal(
        session_notes, timestamp_field="created_at", value_field="sentiment_score", minimum=-1, maximum=1,
        baseline_start=baseline_start, recent_start=recent_start, now=now,
        baseline_min=RELAPSE_WARNING_V1["minimum_sentiment_baseline_records"],
        recent_min=RELAPSE_WARNING_V1["minimum_sentiment_recent_records"],
        deviation_floor=RELAPSE_WARNING_V1["minimum_sentiment_deviation"], label="session-note sentiment",
    )
    attendance = _attendance_signal(
        appointments, baseline_start=baseline_start, recent_start=recent_start, now=now
    )
    signals = {"mood": mood, "sentiment": sentiment, "attendance": attendance}
    available = [name for name, signal in signals.items() if signal["available"]]
    available_weight = sum(RELAPSE_WARNING_V1["weights"][name] for name in available)
    effective_weights = {
        name: round(RELAPSE_WARNING_V1["weights"][name] / available_weight, 6)
        for name in available
    } if available_weight else {}
    for name, signal in signals.items():
        weight = effective_weights.get(name, 0.0)
        signal["effective_weight"] = weight
        signal["contribution"] = (
            round(signal["normalized_signal"] * weight, 6) if signal["available"] else None
        )
    if not available:
        score = None
        level = models.RiskLevel.INSUFFICIENT_DATA
    else:
        score = min(1.0, max(0.0, sum(signals[name]["contribution"] for name in available)))
        high = RELAPSE_WARNING_V1["risk_thresholds"]["high"]
        elevated = RELAPSE_WARNING_V1["risk_thresholds"]["elevated"]
        level = models.RiskLevel.HIGH if score >= high else models.RiskLevel.ELEVATED if score >= elevated else models.RiskLevel.LOW
    evidence_ratios = []
    if mood["available"]:
        evidence_ratios.append(mood["record_count_baseline"] / RELAPSE_WARNING_V1["minimum_mood_baseline_records"])
    if sentiment["available"]:
        evidence_ratios.append(sentiment["record_count_baseline"] / RELAPSE_WARNING_V1["minimum_sentiment_baseline_records"])
    if attendance["available"]:
        evidence_ratios.append(attendance["record_count_baseline"] / RELAPSE_WARNING_V1["minimum_attendance_baseline_records"])
    if len(available) == 3 and min(evidence_ratios, default=0) >= 1.5:
        confidence = models.RiskConfidence.HIGH
    elif len(available) >= 2:
        confidence = models.RiskConfidence.MODERATE
    else:
        confidence = models.RiskConfidence.LOW
    quality = []
    if mood["invalid_value_count"]:
        quality.append(f"Ignored {mood['invalid_value_count']} invalid mood value(s)")
    if sentiment["missing_value_count"]:
        quality.append(f"Excluded {sentiment['missing_value_count']} session note(s) without sentiment")
    if attendance["past_scheduled_count"]:
        quality.append(f"Found {attendance['past_scheduled_count']} past appointment(s) still marked scheduled")
    missing = [signal["reason"] for signal in signals.values() if not signal["available"]]
    if level == models.RiskLevel.INSUFFICIENT_DATA:
        summary = "Insufficient data for a personalized risk signal. " + "; ".join(missing) + "."
    else:
        contributors = [name for name in available if signals[name]["normalized_signal"] >= 0.3]
        if contributors:
            labels = {"mood": "mood", "sentiment": "session-note sentiment", "attendance": "attendance"}
            summary = "Meaningful change from personal baseline is present in " + ", ".join(labels[name] for name in contributors) + ". Requires clinician review."
        else:
            summary = "Available signals are stable relative to this patient's personal baseline. Continue routine clinician review."
        if missing:
            summary += " Confidence is limited by: " + "; ".join(missing) + "."
    return {
        "risk_score_id": None,
        "patient_id": patient_id,
        "algorithm_version": ALGORITHM_VERSION,
        "risk_score": round(score, 6) if score is not None else None,
        "risk_level": level.value,
        "confidence": confidence.value,
        "windows": {
            "baseline_start": baseline_start,
            "baseline_end": recent_start,
            "recent_start": recent_start,
            "recent_end": now,
        },
        "requirements": risk_requirements(),
        "signals": signals,
        "effective_weights": effective_weights,
        "data_quality": quality,
        "summary": summary,
        "computed_at": now,
        "generation_source": None,
    }
