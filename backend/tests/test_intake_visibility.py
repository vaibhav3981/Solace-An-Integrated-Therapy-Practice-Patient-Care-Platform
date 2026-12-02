"""Focused clinician visibility tests for stored intake screening details."""

import json

from app import models
from app.database import SessionLocal


def test_intake_details_are_parsed_and_preserve_clinician_ownership(
    client,
    admin_headers,
    therapist1_headers,
    therapist2_headers,
    patient1_headers,
):
    db = SessionLocal()
    therapist_user = db.query(models.User).filter_by(email="therapist1@mindpath.test").one()
    patient = models.Patient(
        full_name="Intake Visibility Fixture",
        email="intake.visibility@mindpath.test",
        primary_diagnosis=models.DiagnosisCategory.DEPRESSION,
        severity=models.Severity.MODERATE,
        preferred_approach=models.TherapyApproach.CBT,
        therapist_id=therapist_user.therapist_id,
    )
    db.add(patient)
    db.flush()
    assessment = models.IntakeAssessment(
        patient_id=patient.id,
        raw_responses=json.dumps(
            {
                "phq9": [1] * 9,
                "gad7": [1] * 7,
                "pc_ptsd5": [0] * 5,
                "ocd_screen": [0] * 5,
                "mania_screen": [0] * 5,
            }
        ),
        instrument_scores=json.dumps(
            [
                {
                    "instrument": "phq9",
                    "category": "DEPRESSION",
                    "raw_score": 9,
                    "max_score": 27,
                    "severity_band": "MILD",
                },
                {
                    "instrument": "gad7",
                    "category": "ANXIETY",
                    "raw_score": 7,
                    "max_score": 21,
                    "severity_band": "MILD",
                },
            ]
        ),
        suggested_diagnosis=models.DiagnosisCategory.DEPRESSION,
        suggested_severity=models.Severity.MILD,
        suggested_approach=models.TherapyApproach.CBT,
        reasoning=json.dumps(
            {
                "diagnosis_resolution": {
                    "positive_screens": [
                        {"instrument": "phq9", "category": "DEPRESSION", "severity_band": "MILD"},
                        {"instrument": "gad7", "category": "ANXIETY", "severity_band": "MILD"},
                    ],
                    "decision": "PHQ-9 had the highest weighted priority.",
                },
                "approach_recommendation": {"decision": "CBT is the highest-ranked available approach."},
            }
        ),
        reviewed=False,
    )
    db.add(assessment)
    db.commit()
    patient_id = patient.id

    try:
        own = client.get(f"/intake/{patient_id}", headers=therapist1_headers)
        assert own.status_code == 200
        body = own.json()
        assert body["questionnaire_responses"]["phq9"] == [1] * 9
        assert body["instrument_results"][0] == {
            "instrument": "phq9",
            "category": "DEPRESSION",
            "raw_score": 9,
            "max_score": 27,
            "severity_band": "MILD",
        }
        assert body["reasoning_details"]["diagnosis_resolution"]["positive_screens"][1]["category"] == "ANXIETY"
        # The legacy serialized reasoning field remains present for compatibility.
        assert isinstance(body["reasoning"], str)

        assert client.get(f"/intake/{patient_id}", headers=admin_headers).status_code == 200
        assert client.get(f"/intake/{patient_id}", headers=therapist2_headers).status_code == 404
        assert client.patch(
            f"/intake/{patient_id}/review", headers=therapist2_headers, json={}
        ).status_code == 404
        assert client.get(f"/intake/{patient_id}", headers=patient1_headers).status_code == 403
        assert client.patch(
            f"/intake/{patient_id}/review", headers=patient1_headers, json={}
        ).status_code == 403
        assert client.get(f"/intake/{patient_id}").status_code == 401

        original_responses = assessment.raw_responses
        original_scores = assessment.instrument_scores
        confirmed = client.patch(
            f"/intake/{patient_id}/review", headers=therapist1_headers, json={}
        )
        assert confirmed.status_code == 200
        confirmed_body = confirmed.json()
        assert confirmed_body["reviewed"] is True
        assert confirmed_body["reviewed_by_user_id"] == therapist_user.id
        assert confirmed_body["reviewed_by_name"] == therapist_user.full_name
        assert confirmed_body["reviewed_at"] is not None
        db.refresh(patient)
        db.refresh(assessment)
        assert patient.primary_diagnosis == assessment.suggested_diagnosis
        assert patient.severity == assessment.suggested_severity
        assert patient.preferred_approach == assessment.suggested_approach
        assert assessment.raw_responses == original_responses
        assert assessment.instrument_scores == original_scores

        adjusted = client.patch(
            f"/intake/{patient_id}/review",
            headers=therapist1_headers,
            json={
                "primary_diagnosis": "ANXIETY",
                "severity": "MODERATE",
                "preferred_approach": "DBT",
            },
        )
        assert adjusted.status_code == 200
        db.refresh(patient)
        db.refresh(assessment)
        assert patient.primary_diagnosis == models.DiagnosisCategory.ANXIETY
        assert patient.severity == models.Severity.MODERATE
        assert patient.preferred_approach == models.TherapyApproach.DBT
        assert assessment.suggested_diagnosis == models.DiagnosisCategory.DEPRESSION
        assert assessment.suggested_severity == models.Severity.MILD
        assert assessment.suggested_approach == models.TherapyApproach.CBT
        assert assessment.raw_responses == original_responses
        assert assessment.instrument_scores == original_scores
    finally:
        db.delete(assessment)
        db.delete(patient)
        db.commit()
        db.close()
