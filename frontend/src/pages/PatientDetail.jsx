import { useEffect, useRef, useState } from "react";
import { useParams, Link } from "react-router";
import { useAuth } from "../auth/AuthContext.jsx";
import TopBar from "../components/TopBar.jsx";
import Tideline from "../components/Tideline.jsx";
import Badge from "../components/Badge.jsx";
import { QUESTIONNAIRES } from "../components/IntakeQuestionnaire.jsx";
import { api } from "../lib/api.js";

const INSTRUMENT_LABELS = {
  phq9: "PHQ-9",
  gad7: "GAD-7",
  pc_ptsd5: "PC-PTSD-5",
  ocd_screen: "OCD screen",
  mania_screen: "Mania screen",
};
const DIAGNOSES = ["ANXIETY", "DEPRESSION", "TRAUMA_PTSD", "OCD", "BIPOLAR", "OTHER"];
const SEVERITIES = ["MILD", "MODERATE", "SEVERE"];
const APPROACHES = ["CBT", "PSYCHODYNAMIC", "DBT", "HUMANISTIC", "ACT"];

export default function PatientDetail() {
  const { user } = useAuth();
  const { id } = useParams();
  const [patient, setPatient] = useState(null);
  const [moodLogs, setMoodLogs] = useState([]);
  const [notes, setNotes] = useState([]);
  const [intake, setIntake] = useState(null);
  const [intakeStatus, setIntakeStatus] = useState("loading");
  const [intakeError, setIntakeError] = useState("");
  const [therapistNames, setTherapistNames] = useState({});
  const [newNote, setNewNote] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [reviewMode, setReviewMode] = useState(null);
  const [reviewForm, setReviewForm] = useState({ primary_diagnosis: "", severity: "", preferred_approach: "" });
  const [reviewError, setReviewError] = useState("");
  const [reviewing, setReviewing] = useState(false);
  const [suitabilitySaving, setSuitabilitySaving] = useState(false);
  const reviewTriggerRef = useRef(null);

  const setGroupSuitability = async (suitable) => {
    setSuitabilitySaving(true); setError(""); setSuccess("");
    try {
      const updated = await api.updatePatient(Number(id), { group_therapy_suitable: suitable });
      setPatient((current) => current ? { ...current, ...(updated || {}), group_therapy_suitable: updated?.group_therapy_suitable ?? suitable } : current);
      setSuccess(suitable ? "Marked clinically suitable for group therapy." : "Marked not clinically suitable for group therapy.");
    } catch (requestError) {
      setError(requestError.message || "Unable to update group therapy suitability.");
    } finally {
      setSuitabilitySaving(false);
    }
  };

  const load = async () => {
    setError("");
    setIntakeError("");
    setIntakeStatus("loading");
    const intakeRequest = api.getIntakeAssessment(id)
      .then((value) => ({ value }))
      .catch((requestError) => ({ requestError }));
    const therapistsRequest = user.role === "ADMIN"
      ? api.listTherapists().catch(() => [])
      : Promise.resolve([]);
    try {
      const [nextPatient, nextMoodLogs, nextNotes] = await Promise.all([
        api.getPatient(id), api.listMoodLogs(id), api.listSessionNotes(id),
      ]);
      setPatient(nextPatient);
      setMoodLogs(nextMoodLogs);
      setNotes(nextNotes);
    } catch (requestError) {
      setError(requestError.message);
      return;
    }
    const intakeResult = await intakeRequest;
    if (intakeResult.requestError) {
      setIntake(null);
      if (intakeResult.requestError.status === 404) {
        setIntakeStatus("missing");
      } else {
        setIntakeStatus("error");
        setIntakeError(intakeResult.requestError.message || "Unable to load intake screening.");
      }
    } else {
      setIntake(intakeResult.value);
      setIntakeStatus("ready");
    }
    const nextTherapists = await therapistsRequest;
    setTherapistNames(Object.fromEntries(nextTherapists.map((therapist) => [therapist.id, therapist.full_name])));
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const latestMood = moodLogs[moodLogs.length - 1];
  const latestSentiment = notes[notes.length - 1];

  async function submitNote(e) {
    e.preventDefault();
    if (!newNote.trim()) return;
    setError("");
    try {
      await api.createSessionNote({ patient_id: Number(id), raw_text: newNote });
      setNewNote("");
      load();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  function openReview(mode, event) {
    reviewTriggerRef.current = event.currentTarget;
    setReviewMode(mode);
    setReviewError("");
    setReviewForm({
      primary_diagnosis: intake.suggested_diagnosis,
      severity: intake.suggested_severity,
      preferred_approach: intake.suggested_approach || "",
    });
  }

  function closeReview() {
    if (reviewing) return;
    setReviewMode(null);
    setReviewError("");
    window.setTimeout(() => reviewTriggerRef.current?.focus(), 0);
  }

  async function submitReview(event) {
    event.preventDefault();
    setReviewing(true);
    setReviewError("");
    setSuccess("");
    const payload = reviewMode === "confirm" ? {} : {
      primary_diagnosis: reviewForm.primary_diagnosis,
      severity: reviewForm.severity,
      preferred_approach: reviewForm.preferred_approach || null,
    };
    try {
      const reviewedAssessment = await api.reviewIntakeAssessment(Number(id), payload);
      const confirmedProfile = reviewMode === "confirm" ? {
        primary_diagnosis: intake.suggested_diagnosis,
        severity: intake.suggested_severity,
        preferred_approach: intake.suggested_approach,
      } : payload;
      setIntake(reviewedAssessment);
      setIntakeStatus("ready");
      setPatient((current) => current ? { ...current, ...confirmedProfile } : current);
      setReviewMode(null);
      setSuccess(reviewMode === "confirm" ? "Screening suggestion confirmed and marked as reviewed." : "Adjusted clinical profile confirmed and marked as reviewed.");
      await load();
      window.setTimeout(() => document.getElementById("intake-screening-title")?.focus(), 0);
    } catch (requestError) {
      setReviewError(requestError.message || "Unable to review this screening assessment.");
    } finally {
      setReviewing(false);
    }
  }

  if (!patient) {
    return (
      <>
        <TopBar title="Patient record" action={<Link to="/patients" className="btn btn-ghost">Back to patients</Link>} />
        <div className="content">
          {error ? (
            <div className="card empty-state"><h3>Record unavailable</h3><p>{error}</p></div>
          ) : <p className="muted">Loading patient record…</p>}
        </div>
      </>
    );
  }

  return (
    <>
      <TopBar title={patient.full_name} action={<div className="button-row"><Link to={`/patients/${id}/risk-monitoring`} className="btn btn-ghost">Risk monitoring</Link><Link to={`/patients/${id}/care-plan`} className="btn btn-primary">Adaptive care plan</Link><Link to="/patients" className="btn btn-ghost">Back to patients</Link></div>} />
      <div className="content">
        {error && <div className="form-error page-error" role="alert">{error}</div>}
        {success && <div className="success-panel" role="status">{success}</div>}
        <div className="grid grid-2">
          <div className="card">
            <div className="card-title">Latest mood</div>
            {latestMood ? (
              <>
                <Tideline value={latestMood.mood_score} min={1} max={10} tone="mood" label={`${latestMood.mood_score} / 10`} />
                <p style={{ color: "var(--ink-soft)", fontSize: 13, marginTop: 8 }}>
                  Logged {new Date(latestMood.logged_at).toLocaleString()}
                </p>
              </>
            ) : (
              <p style={{ color: "var(--ink-soft)" }}>No mood logs yet.</p>
            )}
            <p className="clinical-boundary">Mood entries are patient-authored. Clinicians can view the history but cannot alter it here.</p>
          </div>

          <div className="card">
            <div className="card-title">Latest session sentiment</div>
            {latestSentiment ? (
              <Tideline
                value={latestSentiment.sentiment_score}
                min={-1}
                max={1}
                tone="risk"
                label={latestSentiment.sentiment_score.toFixed(2)}
              />
            ) : (
              <p style={{ color: "var(--ink-soft)" }}>No session notes yet.</p>
            )}
            <p style={{ color: "var(--ink-soft)", fontSize: 12, marginTop: 6 }}>
              Computed automatically via pretrained sentiment model (VADER)
            </p>
          </div>
        </div>

        <IntakeScreening
          assessment={intake}
          intakeStatus={intakeStatus}
          intakeError={intakeError}
          patient={patient}
          user={user}
          assignedTherapistName={patient.therapist_id ? therapistNames[patient.therapist_id] : null}
          onOpenReview={openReview}
          onRetry={load}
        />

        {user.role === "THERAPIST" && (
          <section className="card adaptive-consent-card" style={{ marginTop: 18 }} aria-labelledby="group-suitability-title">
            <div>
              <span className="eyebrow">Clinician decision</span>
              <h2 id="group-suitability-title">Group therapy suitability</h2>
              <p>Record your clinical judgement on whether this patient is suitable for group therapy. This is separate from the patient&apos;s own consent, which only the patient can give or withdraw.</p>
              <label className="checkbox-chip">
                <input type="checkbox" checked={Boolean(patient.group_therapy_suitable)} disabled={suitabilitySaving} onChange={(event) => setGroupSuitability(event.target.checked)} />
                Clinically suitable for group therapy
              </label>
            </div>
          </section>
        )}

        <div className="card" style={{ marginTop: 18 }}>
          <div className="card-title">Session notes</div>
          <form onSubmit={submitNote} style={{ marginBottom: 16 }}>
            <div className="field">
              <label>New session note</label>
              <textarea value={newNote} onChange={(e) => setNewNote(e.target.value)} placeholder="How did the session go?" />
            </div>
            <button className="btn btn-primary" type="submit">Save note</button>
          </form>
          {notes.length === 0 ? (
            <p style={{ color: "var(--ink-soft)" }}>No notes recorded yet.</p>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Note</th>
                  <th>Sentiment</th>
                </tr>
              </thead>
              <tbody>
                {[...notes].reverse().map((n) => (
                  <tr key={n.id}>
                    <td style={{ whiteSpace: "nowrap" }}>{new Date(n.created_at).toLocaleDateString()}</td>
                    <td>{n.raw_text}</td>
                    <td style={{ fontFamily: "var(--font-mono)" }}>{n.sentiment_score?.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
      {reviewMode && <ReviewDialog mode={reviewMode} assessment={intake} form={reviewForm} setForm={setReviewForm} error={reviewError} submitting={reviewing} onClose={closeReview} onSubmit={submitReview} />}
    </>
  );
}

function IntakeScreening({ assessment, intakeStatus, intakeError, patient, user, assignedTherapistName, onOpenReview, onRetry }) {
  const results = Array.isArray(assessment?.instrument_results) ? assessment.instrument_results : [];
  const responses = assessment?.questionnaire_responses || {};
  const reasoning = assessment?.reasoning_details || {};
  const positiveScreens = Array.isArray(reasoning?.diagnosis_resolution?.positive_screens)
    ? reasoning.diagnosis_resolution.positive_screens
    : results.filter((result) => result.severity_band);
  const coOccurring = positiveScreens.slice(1);
  const adjusted = Boolean(assessment?.reviewed && profileDiffers(patient, assessment));
  const canReview = user.role === "THERAPIST"
    && patient.therapist_id === user.therapistId
    && assessment
    && !assessment.reviewed;
  let reviewLabel = "AWAITING THERAPIST REVIEW";
  let reviewTone = "teal";
  if (user.role === "PATIENT") {
    reviewLabel = assessment?.reviewed ? "SCREENING REVIEWED" : "SCREENING PENDING";
  } else if (assessment?.reviewed) {
    reviewLabel = adjusted ? "REVIEWED · ADJUSTED" : "REVIEWED · CONFIRMED";
    reviewTone = "sage";
  } else if (user.role === "ADMIN" && !patient.therapist_id) {
    reviewLabel = "AWAITING THERAPIST ASSIGNMENT";
    reviewTone = "clay";
  }
  const reviewerName = assessment?.reviewed_by_name
    || (assessment?.reviewed_by_user_id === user.id ? user.fullName : null)
    || (assessment?.reviewed_by_user_id ? `User #${assessment.reviewed_by_user_id}` : null);

  return <section className="card" style={{ marginTop: 18 }} aria-labelledby="intake-screening-title">
    <div className="card-title" id="intake-screening-title" tabIndex="-1">Screening Assessment</div>
    {intakeStatus === "loading" ? <p className="muted" role="status">Loading intake screening…</p> : intakeStatus === "error" ? <div className="form-error page-error" role="alert">{intakeError} <button className="btn btn-ghost btn-small" type="button" onClick={onRetry}>Retry</button></div> : !assessment ? <div className="empty-state compact"><h3>No intake screening on file</h3><p>This patient may have been created by an administrator rather than through patient registration.</p></div> : <>
      <div className="button-row left" style={{ margin: "12px 0" }}>
        <Badge tone={reviewTone}>{reviewLabel}</Badge>
        <span className="muted">Completed {new Date(assessment.created_at).toLocaleString()}</span>
      </div>

      <table className="table">
        <thead><tr><th>Instrument</th><th>Clinical category</th><th>Score</th><th>Result</th><th>Status</th></tr></thead>
        <tbody>{results.map((result) => <tr key={result.instrument}><td><strong>{INSTRUMENT_LABELS[result.instrument] || result.instrument}</strong></td><td>{formatClinicalValue(result.category)}</td><td>{result.raw_score} / {result.max_score}</td><td>{result.severity_band || "Below screening threshold"}</td><td><Badge tone={result.severity_band ? "clay" : "sage"}>{result.severity_band ? "POSITIVE" : "NEGATIVE"}</Badge></td></tr>)}</tbody>
      </table>

      <div className="clinical-boundary" style={{ marginTop: 16 }}>
        <strong>Suggested Clinical Profile</strong>
        <p>Primary category: {formatClinicalValue(assessment.suggested_diagnosis)} · Severity: {assessment.suggested_severity} · Suggested approach: {assessment.suggested_approach || "No approach suggested"}</p>
        <p>Co-occurring positive signals: {coOccurring.length ? coOccurring.map((screen) => `${formatClinicalValue(screen.category)} (${screen.severity_band})`).join(", ") : "None"}</p>
        {reasoning?.diagnosis_resolution?.decision && <p>Screening resolution: {reasoning.diagnosis_resolution.decision}</p>}
        {reasoning?.approach_recommendation?.decision && <p>Approach reasoning: {reasoning.approach_recommendation.decision}</p>}
        {assessment.reviewed && <><strong>Therapist-confirmed clinical profile</strong><p>Primary category: {formatClinicalValue(patient.primary_diagnosis)} · Severity: {patient.severity} · Therapy approach: {patient.preferred_approach || "No approach recorded"}</p><p>Reviewed by {reviewerName || "therapist"}{assessment.reviewed_at ? ` · ${new Date(assessment.reviewed_at).toLocaleString()}` : ""}</p></>}
      </div>

      {!assessment.reviewed && user.role === "ADMIN" && <div className="intake-review-panel"><span className="eyebrow">Therapist review</span><p>{patient.therapist_id ? `Awaiting review by ${assignedTherapistName || `Therapist #${patient.therapist_id}`}.` : "Assign a therapist before clinical screening review can take place."}</p></div>}

      {canReview && <div className="intake-review-panel"><span className="eyebrow">Therapist review</span><h3>Review the suggested profile</h3><p>The screening result is a decision-support suggestion. Review it before confirming the patient’s clinical profile.</p><div className="review-profile-summary"><span><small>Suggested category</small><strong>{formatClinicalValue(assessment.suggested_diagnosis)}</strong></span><span><small>Suggested severity</small><strong>{assessment.suggested_severity}</strong></span><span><small>Suggested approach</small><strong>{assessment.suggested_approach || "None"}</strong></span></div><div className="button-row left"><button className="btn btn-primary" type="button" onClick={(event) => onOpenReview("confirm", event)}>Confirm suggestion</button><button className="btn btn-ghost" type="button" onClick={(event) => onOpenReview("adjust", event)}>Adjust clinical profile</button></div></div>}

      <details style={{ marginTop: 16 }}>
        <summary>View questionnaire responses</summary>
        <div style={{ marginTop: 14 }}>{QUESTIONNAIRES.map((questionnaire) => <div className="intake-item" key={questionnaire.key}><h3 className="intake-section-title">{INSTRUMENT_LABELS[questionnaire.key] || questionnaire.title} · {questionnaire.title}</h3><p className="intake-instructions">{questionnaire.instructions}</p><table className="table"><thead><tr><th>Question</th><th>Selected answer</th></tr></thead><tbody>{questionnaire.items.map((question, index) => { const answer = responses?.[questionnaire.key]?.[index]; const label = Number.isInteger(answer) ? questionnaire.scale[answer] : null; return <tr key={question}><td>{question}</td><td>{label ? `${label} (${answer})` : "Not recorded"}</td></tr>; })}</tbody></table></div>)}</div>
      </details>
    </>}
  </section>;
}

function ReviewDialog({ mode, assessment, form, setForm, error, submitting, onClose, onSubmit }) {
  const dialogRef = useRef(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;

  useEffect(() => {
    const dialog = dialogRef.current;
    dialog?.focus();
    function handleKeyDown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeRef.current();
        return;
      }
      if (event.key !== "Tab" || !dialog) return;
      const focusable = [...dialog.querySelectorAll("button:not([disabled]), select:not([disabled]), input:not([disabled]), textarea:not([disabled])")];
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, []);

  return <div className="modal-backdrop" role="presentation"><section className="modal-panel" role="dialog" aria-modal="true" aria-labelledby="review-dialog-title" tabIndex="-1" ref={dialogRef}><form onSubmit={onSubmit}><span className="eyebrow">Therapist review</span><h2 id="review-dialog-title">{mode === "confirm" ? "Confirm screening profile?" : "Adjust clinical profile"}</h2><p className="muted">Screening suggestion</p><div className="review-profile-summary"><span><small>Category</small><strong>{formatClinicalValue(assessment.suggested_diagnosis)}</strong></span><span><small>Severity</small><strong>{assessment.suggested_severity}</strong></span><span><small>Approach</small><strong>{assessment.suggested_approach || "None"}</strong></span></div>{mode === "confirm" ? <p>This will mark the screening assessment as reviewed and use the suggested values as the patient’s clinical profile.</p> : <><div className="card-title" style={{ marginTop: 18 }}>Therapist-confirmed clinical profile</div><div className="field"><label htmlFor="review-category">Clinical category</label><select id="review-category" value={form.primary_diagnosis} onChange={(event) => setForm({ ...form, primary_diagnosis: event.target.value })}>{DIAGNOSES.map((value) => <option key={value} value={value}>{formatClinicalValue(value)}</option>)}</select></div><div className="field"><label htmlFor="review-severity">Severity</label><select id="review-severity" value={form.severity} onChange={(event) => setForm({ ...form, severity: event.target.value })}>{SEVERITIES.map((value) => <option key={value} value={value}>{formatClinicalValue(value)}</option>)}</select></div><div className="field"><label htmlFor="review-approach">Therapy approach</label><select id="review-approach" value={form.preferred_approach} onChange={(event) => setForm({ ...form, preferred_approach: event.target.value })}>{!assessment.suggested_approach && <option value="">No approach suggested</option>}{APPROACHES.map((value) => <option key={value} value={value}>{formatClinicalValue(value)}</option>)}</select></div></>}{error && <div className="form-error" role="alert">{error}</div>}<div className="button-row"><button className="btn btn-ghost" type="button" disabled={submitting} onClick={onClose}>Cancel</button><button className="btn btn-primary" type="submit" disabled={submitting}>{submitting ? "Saving…" : mode === "confirm" ? "Confirm" : "Confirm adjustment"}</button></div></form></section></div>;
}

function profileDiffers(patient, assessment) {
  return patient.primary_diagnosis !== assessment.suggested_diagnosis
    || patient.severity !== assessment.suggested_severity
    || (patient.preferred_approach || null) !== (assessment.suggested_approach || null);
}

function formatClinicalValue(value) {
  return value ? String(value).replaceAll("_", " ") : "Not available";
}
