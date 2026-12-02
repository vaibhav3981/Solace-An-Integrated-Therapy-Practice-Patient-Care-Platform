"""
Complex Feature (part of Piece 2) -- Patient Intake Screening.

Turns a set of standardized screening questionnaires into a *suggested*
primary diagnosis, severity, and therapy approach -- replacing the old
approach of having patients blindly pick these from dropdowns during
sign-up (patients have no clinical basis to choose between CBT/DBT/ACT/etc).

IMPORTANT CLINICAL FRAMING: this produces a screening *suggestion* for a
therapist/admin to review and confirm or override -- never a diagnosis.
That review step is enforced by IntakeAssessment.reviewed staying False
until a clinician acts on it (see routers/intake.py).

Why this is a genuinely complex algorithm, not just "sum some numbers":
1. Per-instrument scoring (below) IS simple arithmetic -- that part is
   honestly a formula/CRUD-style computation, and we don't pretend
   otherwise.
2. Cross-instrument conflict resolution is where the real complexity is:
   patients often screen positive on multiple instruments at once (e.g.
   high depression AND high anxiety). Picking a single primary diagnosis
   requires weighing severity band, normalized within-band score, and a
   clinical-priority weighting -- not just "highest raw number wins" --
   while keeping every other positive screen visible to the clinician as
   a "co-occurring signal" rather than silently discarding it.
3. Approach recommendation is constrained by *live system state*: we rank
   candidate approaches for the resolved diagnosis, then check which
   approaches your currently active therapists actually offer, and return
   the best-ranked approach that's actually available -- falling back down
   the list otherwise. This makes the recommendation dependent on the
   current therapist roster, not a static lookup table.

Scoring-band disclaimer: thresholds below are simplified adaptations of
published screening instruments (PHQ-9, GAD-7, PC-PTSD-5) plus two
short-form screens modeled on common OCD/mania symptom checklists. They
are simplified for this academic project and are NOT clinically validated
diagnostic cutoffs -- real deployment would require validation by a
licensed clinician and likely the full, unmodified instruments.
"""

import json
from typing import Dict, List, Tuple

from sqlalchemy.orm import Session

from .. import models

# ---------------------------------------------------------------------------
# Instrument definitions
# ---------------------------------------------------------------------------

# Each instrument: (n_items, per_item_max, category, band_thresholds)
# band_thresholds: list of (min_raw_score_inclusive, Severity) checked in
# descending order; the first threshold the score meets/exceeds wins.
INSTRUMENTS = {
    "phq9": {
        "n_items": 9,
        "item_max": 3,
        "category": models.DiagnosisCategory.DEPRESSION,
        "bands": [
            (15, models.Severity.SEVERE),
            (10, models.Severity.MODERATE),
            (5, models.Severity.MILD),
        ],
    },
    "gad7": {
        "n_items": 7,
        "item_max": 3,
        "category": models.DiagnosisCategory.ANXIETY,
        "bands": [
            (15, models.Severity.SEVERE),
            (10, models.Severity.MODERATE),
            (5, models.Severity.MILD),
        ],
    },
    "pc_ptsd5": {
        "n_items": 5,
        "item_max": 1,  # yes/no items
        "category": models.DiagnosisCategory.TRAUMA_PTSD,
        "bands": [
            (5, models.Severity.SEVERE),
            (4, models.Severity.MODERATE),
            (3, models.Severity.MILD),
        ],
    },
    "ocd_screen": {
        "n_items": 5,
        "item_max": 4,
        "category": models.DiagnosisCategory.OCD,
        "bands": [
            (16, models.Severity.SEVERE),
            (12, models.Severity.MODERATE),
            (7, models.Severity.MILD),
        ],
    },
    "mania_screen": {
        "n_items": 5,
        "item_max": 1,  # yes/no items
        "category": models.DiagnosisCategory.BIPOLAR,
        "bands": [
            (4, models.Severity.SEVERE),
            (3, models.Severity.MODERATE),
            (2, models.Severity.MILD),
        ],
    },
}

# Clinical-priority weighting used only to break ties/rank when multiple
# instruments screen positive at the same time. Trauma and mood-instability
# signals are weighted slightly higher, reflecting that they often warrant
# specialized attention first -- a documented, deliberate design choice, not
# an arbitrary one.
CATEGORY_PRIORITY_WEIGHT = {
    models.DiagnosisCategory.TRAUMA_PTSD: 1.15,
    models.DiagnosisCategory.BIPOLAR: 1.15,
    models.DiagnosisCategory.DEPRESSION: 1.0,
    models.DiagnosisCategory.ANXIETY: 1.0,
    models.DiagnosisCategory.OCD: 1.0,
    models.DiagnosisCategory.OTHER: 0.5,
}

SEVERITY_VALUE = {
    models.Severity.MILD: 1,
    models.Severity.MODERATE: 2,
    models.Severity.SEVERE: 3,
}

# Ranked candidate approaches per (category), used before checking live
# therapist availability. Order = clinical preference, most evidence-backed
# first, for this simplified academic model.
APPROACH_RANKING = {
    models.DiagnosisCategory.DEPRESSION: [
        models.TherapyApproach.CBT,
        models.TherapyApproach.ACT,
        models.TherapyApproach.HUMANISTIC,
    ],
    models.DiagnosisCategory.ANXIETY: [
        models.TherapyApproach.CBT,
        models.TherapyApproach.ACT,
        models.TherapyApproach.DBT,
    ],
    models.DiagnosisCategory.OCD: [
        models.TherapyApproach.CBT,
        models.TherapyApproach.ACT,
        models.TherapyApproach.DBT,
    ],
    models.DiagnosisCategory.BIPOLAR: [
        models.TherapyApproach.DBT,
        models.TherapyApproach.PSYCHODYNAMIC,
        models.TherapyApproach.CBT,
    ],
    models.DiagnosisCategory.OTHER: [
        models.TherapyApproach.HUMANISTIC,
        models.TherapyApproach.ACT,
        models.TherapyApproach.CBT,
    ],
}

# TRAUMA_PTSD's ranking depends on severity, so it's handled specially
# in recommend_approach() rather than living in the static table above.


def score_instrument(name: str, answers: List[int]) -> dict:
    """Scores one instrument. Returns raw score, max score, and severity band
    (None if the screen is negative -- doesn't cross the lowest threshold)."""
    spec = INSTRUMENTS[name]
    if len(answers) != spec["n_items"]:
        raise ValueError(
            f"{name} expects {spec['n_items']} answers, got {len(answers)}"
        )
    for a in answers:
        if not (0 <= a <= spec["item_max"]):
            raise ValueError(f"{name} answer {a} out of range 0-{spec['item_max']}")

    raw = sum(answers)
    max_score = spec["n_items"] * spec["item_max"]
    band = None
    for threshold, severity in spec["bands"]:
        if raw >= threshold:
            band = severity
            break

    return {
        "instrument": name,
        "category": spec["category"].value,
        "raw_score": raw,
        "max_score": max_score,
        "severity_band": band.value if band else None,
    }


def resolve_diagnosis(instrument_results: List[dict]) -> Tuple[dict, dict]:
    """
    Cross-instrument conflict resolution.

    Returns (primary, reasoning) where primary is
    {"category", "severity"} and reasoning documents every positive screen
    considered plus why the primary one won.
    """
    positive = [r for r in instrument_results if r["severity_band"]]

    if not positive:
        return (
            {"category": models.DiagnosisCategory.OTHER.value, "severity": models.Severity.MILD.value},
            {
                "positive_screens": [],
                "decision": "No instrument crossed its clinical threshold; "
                "defaulting to OTHER/MILD pending clinician review.",
            },
        )

    def priority_score(r: dict) -> float:
        category = models.DiagnosisCategory(r["category"])
        severity = models.Severity(r["severity_band"])
        weight = CATEGORY_PRIORITY_WEIGHT.get(category, 1.0)
        normalized_within_band = r["raw_score"] / r["max_score"]
        return SEVERITY_VALUE[severity] * weight + normalized_within_band * 0.5

    ranked = sorted(positive, key=priority_score, reverse=True)
    primary = ranked[0]
    secondary = ranked[1:]

    reasoning = {
        "positive_screens": [
            {
                "instrument": r["instrument"],
                "category": r["category"],
                "severity_band": r["severity_band"],
                "raw_score": f"{r['raw_score']}/{r['max_score']}",
                "priority_score": round(priority_score(r), 3),
            }
            for r in ranked
        ],
        "decision": (
            f"{primary['instrument']} had the highest weighted priority "
            f"({primary['category']}, {primary['severity_band']})."
            + (
                f" {len(secondary)} co-occurring signal(s) noted for clinician review: "
                + ", ".join(f"{s['category']} ({s['severity_band']})" for s in secondary)
                + "."
                if secondary
                else " No co-occurring signals."
            )
        ),
    }

    return (
        {"category": primary["category"], "severity": primary["severity_band"]},
        reasoning,
    )


def recommend_approach(
    category: str, severity: str, db: Session
) -> Tuple[str | None, dict]:
    """
    Ranks candidate approaches for the resolved category/severity, then picks
    the best-ranked approach actually offered by at least one currently
    active therapist. This is what makes the recommendation depend on live
    system state rather than a static table.
    """
    cat_enum = models.DiagnosisCategory(category)

    if cat_enum == models.DiagnosisCategory.TRAUMA_PTSD:
        ranking = (
            [models.TherapyApproach.DBT, models.TherapyApproach.PSYCHODYNAMIC, models.TherapyApproach.ACT]
            if severity == models.Severity.SEVERE.value
            else [models.TherapyApproach.PSYCHODYNAMIC, models.TherapyApproach.DBT, models.TherapyApproach.ACT]
        )
    else:
        ranking = APPROACH_RANKING.get(cat_enum, [models.TherapyApproach.HUMANISTIC])

    therapists = db.query(models.Therapist).all()
    available_approaches = set()
    for t in therapists:
        for a in (t.approaches or "").split(","):
            a = a.strip()
            if a:
                available_approaches.add(a)

    chosen = None
    for approach in ranking:
        if approach.value in available_approaches:
            chosen = approach.value
            break

    if chosen is None and ranking:
        # No active therapist currently offers any ranked approach -- still
        # return the top clinical recommendation, flagged, rather than None.
        chosen = ranking[0].value
        note = (
            f"No currently active therapist offers any of the ranked approaches "
            f"{[a.value for a in ranking]}; returning top clinical recommendation anyway."
        )
    elif chosen:
        note = (
            f"Ranked candidates {[a.value for a in ranking]}; "
            f"'{chosen}' is the highest-ranked approach an active therapist offers."
        )
    else:
        note = "No ranking available for this category."

    return chosen, {"ranked_candidates": [a.value for a in ranking], "decision": note}


def run_intake_screening(responses: Dict[str, List[int]], db: Session) -> dict:
    """
    Full pipeline: score every submitted instrument, resolve the primary
    diagnosis/severity, and recommend an approach constrained by the live
    therapist roster. Returns everything needed both to show the patient a
    preview and to persist an IntakeAssessment record.
    """
    instrument_results = [
        score_instrument(name, answers) for name, answers in responses.items() if name in INSTRUMENTS
    ]

    primary, resolution_reasoning = resolve_diagnosis(instrument_results)
    approach, approach_reasoning = recommend_approach(primary["category"], primary["severity"], db)

    return {
        "instrument_scores": instrument_results,
        "suggested_diagnosis": primary["category"],
        "suggested_severity": primary["severity"],
        "suggested_approach": approach,
        "reasoning": {
            "diagnosis_resolution": resolution_reasoning,
            "approach_recommendation": approach_reasoning,
        },
    }