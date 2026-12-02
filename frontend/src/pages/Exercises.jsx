import { useCallback, useEffect, useMemo, useState } from "react";
import { useAuth } from "../auth/AuthContext.jsx";
import Badge from "../components/Badge.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";
import { formatApiError } from "../lib/errors.js";

const emptyFeedback = {
  mood_before: "",
  mood_after: "",
  helpfulness_rating: "",
  perceived_difficulty: "",
  feedback_note: "",
  skip_reason: "",
};

const ADAPTIVE_CONSENT_TYPE = "adaptive_care_plan";

export function latestAdaptiveConsent(records) {
  return (Array.isArray(records) ? records : [])
    .filter((record) => String(record?.consent_type).toLowerCase() === ADAPTIVE_CONSENT_TYPE)
    .sort((first, second) => {
      const timeDifference = new Date(second.granted_at).getTime() - new Date(first.granted_at).getTime();
      return timeDifference || Number(second.id || 0) - Number(first.id || 0);
    })[0] || null;
}

function currentCarePlanConsentRecords(records) {
  const byType = new Map();
  for (const record of Array.isArray(records) ? records : []) {
    const type = String(record?.consent_type).toLowerCase();
    if (![ADAPTIVE_CONSENT_TYPE, "data_processing"].includes(type)) continue;
    const current = byType.get(type);
    const recordTime = new Date(record.granted_at).getTime();
    const currentTime = current ? new Date(current.granted_at).getTime() : -Infinity;
    if (!current || recordTime > currentTime || (recordTime === currentTime && Number(record.id || 0) > Number(current.id || 0))) {
      byType.set(type, record);
    }
  }
  return [...byType.values()];
}

export default function Exercises() {
  const { user, isAuthLoading } = useAuth();
  const [assignments, setAssignments] = useState([]);
  const [exercises, setExercises] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [activeForm, setActiveForm] = useState(null);
  const [mode, setMode] = useState("complete");
  const [feedback, setFeedback] = useState(emptyFeedback);
  const [submitting, setSubmitting] = useState(false);
  const [validationError, setValidationError] = useState("");
  const [consentRecords, setConsentRecords] = useState([]);
  const [consentWorking, setConsentWorking] = useState(false);

  const load = useCallback(async () => {
    if (!user?.patientId) {
      setLoading(false);
      setError("This account is not linked to a patient profile.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const [nextAssignments, nextExercises, nextConsent] = await Promise.all([
        api.listExerciseAssignments(user.patientId),
        api.listExercises(),
        api.listConsent(),
      ]);
      setAssignments(Array.isArray(nextAssignments) ? nextAssignments : []);
      setExercises(Array.isArray(nextExercises) ? nextExercises : []);
      setConsentRecords(Array.isArray(nextConsent) ? nextConsent : []);
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to load your exercises."));
    } finally {
      setLoading(false);
    }
  }, [user?.patientId]);

  useEffect(() => { if (!isAuthLoading) load(); }, [isAuthLoading, load]);

  const exerciseById = useMemo(
    () => Object.fromEntries(exercises.map((exercise) => [exercise.id, exercise])),
    [exercises],
  );

  async function start(assignmentId) {
    setSubmitting(true); setError(""); setSuccess("");
    try {
      await api.startExerciseAssignment(assignmentId);
      setSuccess("Exercise marked as started.");
      await load();
    } catch (requestError) { setError(formatApiError(requestError)); }
    finally { setSubmitting(false); }
  }

  async function setAdaptiveConsent(granted) {
    setConsentWorking(true); setError(""); setSuccess("");
    try {
      if (granted) {
        await api.createConsent({
          patient_id: user.patientId,
          consent_type: ADAPTIVE_CONSENT_TYPE,
          granted: true,
        });
      } else {
        await Promise.all(
          currentCarePlanConsentRecords(consentRecords)
            .filter((record) => record.granted)
            .map((record) => api.updateConsent(record.id, { granted: false })),
        );
      }
      setSuccess(granted
        ? "Personalized exercise recommendations are now enabled for clinician review."
        : "Your consent was withdrawn. Existing manual assignments are unchanged.");
      await load();
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to update personalized recommendation consent."));
    } finally { setConsentWorking(false); }
  }

  function openFeedback(assignmentId, nextMode) {
    setActiveForm(assignmentId);
    setMode(nextMode);
    setFeedback(emptyFeedback);
    setValidationError("");
  }

  async function submitFeedback(event) {
    event.preventDefault();
    const completed = mode === "complete";
    if (completed) {
      const values = [feedback.mood_before, feedback.mood_after, feedback.helpfulness_rating, feedback.perceived_difficulty].map(Number);
      if (values.some((value) => !Number.isInteger(value)) || values[0] < 1 || values[0] > 10 || values[1] < 1 || values[1] > 10) {
        setValidationError("Mood before and mood after must be whole numbers from 1 to 10.");
        return;
      }
      if (values[2] < 1 || values[2] > 5 || values[3] < 1 || values[3] > 5) {
        setValidationError("Helpfulness and perceived difficulty are required from 1 to 5.");
        return;
      }
    }
    setSubmitting(true); setValidationError(""); setError(""); setSuccess("");
    try {
      await api.logExerciseCompletion({
        assignment_id: activeForm,
        status: completed ? "COMPLETED" : "SKIPPED",
        ...(completed ? {
          mood_before: Number(feedback.mood_before),
          mood_after: Number(feedback.mood_after),
          helpfulness_rating: Number(feedback.helpfulness_rating),
          perceived_difficulty: Number(feedback.perceived_difficulty),
          feedback_note: feedback.feedback_note.trim() || null,
        } : {
          skip_reason: feedback.skip_reason.trim() || null,
          feedback_note: feedback.feedback_note.trim() || null,
        }),
      });
      setSuccess(completed ? "Exercise completed. Your feedback will inform future recommendations." : "Exercise skipped. Your therapist can review this status.");
      setActiveForm(null);
      await load();
    } catch (requestError) {
      setValidationError(formatApiError(requestError, "Unable to save exercise feedback."));
    } finally { setSubmitting(false); }
  }

  if (isAuthLoading) return <><TopBar title="My exercises" /><div className="content"><p className="muted" role="status">Checking your patient account…</p></div></>;

  const active = assignments.filter((assignment) => ["ASSIGNED", "STARTED"].includes(assignment.status));
  const previous = assignments.filter((assignment) => ["COMPLETED", "SKIPPED", "EXPIRED"].includes(assignment.status));
  const adaptiveConsent = latestAdaptiveConsent(consentRecords);
  const acceptedConsentRecords = currentCarePlanConsentRecords(consentRecords);
  const adaptiveConsentGranted = acceptedConsentRecords.some((record) => record.granted === true);

  return <><TopBar title="My exercises" /><div className="content">
    {error && <div className="form-error page-error" role="alert">{error} <button className="btn btn-ghost btn-small" type="button" onClick={load}>Retry</button></div>}
    {success && <div className="success-panel" role="status">{success}</div>}
    <section className="card adaptive-consent-card" aria-labelledby="adaptive-consent-title">
      <div>
        <span className="eyebrow">Your choice</span>
        <h2 id="adaptive-consent-title">Personalized exercise recommendations</h2>
        <p>With your permission, your therapist can use your exercise outcomes to generate personalized exercise suggestions for clinical review. Manual assignments continue either way.</p>
        <p className="muted">Current status: <strong>{adaptiveConsentGranted ? "Consent granted" : adaptiveConsent ? "Consent withdrawn" : "Not granted"}</strong></p>
      </div>
      <button className={adaptiveConsentGranted ? "btn btn-ghost" : "btn btn-primary"} type="button" disabled={loading || consentWorking || !user?.patientId} onClick={() => setAdaptiveConsent(!adaptiveConsentGranted)}>
        {consentWorking ? "Saving…" : adaptiveConsentGranted ? "Withdraw consent" : "Grant consent"}
      </button>
    </section>
    {loading ? <div className="card"><p className="muted" role="status">Loading assigned exercises…</p></div> : assignments.length === 0 ? <div className="card empty-state"><h3>No exercises assigned</h3><p>Your therapist’s approved care activities will appear here.</p></div> : <>
      <section><div className="section-heading"><h2>Active assignments</h2><span>{active.length}</span></div>{active.length === 0 ? <div className="card empty-state compact"><h3>No active assignments</h3><p>Your previous work remains available below.</p></div> : <div className="exercise-grid">{active.map((assignment) => <AssignmentCard key={assignment.id} assignment={assignment} exercise={exerciseById[assignment.exercise_id]} submitting={submitting} activeForm={activeForm} mode={mode} feedback={feedback} setFeedback={setFeedback} validationError={validationError} onStart={start} onOpen={openFeedback} onSubmit={submitFeedback} onCancel={() => setActiveForm(null)} />)}</div>}</section>
      <section className="exercise-history"><div className="section-heading"><h2>Previous exercises</h2><span>{previous.length}</span></div>{previous.length === 0 ? <div className="card empty-state compact"><h3>No previous exercise results</h3><p>Completed and skipped activities will appear here.</p></div> : <div className="exercise-grid">{previous.map((assignment) => <AssignmentCard key={assignment.id} assignment={assignment} exercise={exerciseById[assignment.exercise_id]} />)}</div>}</section>
    </>}
  </div></>;
}

function AssignmentCard({ assignment, exercise, submitting, activeForm, mode, feedback, setFeedback, validationError, onStart, onOpen, onSubmit, onCancel }) {
  const status = assignment.status || (assignment.completed ? "COMPLETED" : "ASSIGNED");
  const final = ["COMPLETED", "SKIPPED", "EXPIRED"].includes(status);
  const tone = status === "COMPLETED" ? "sage" : status === "SKIPPED" ? "clay" : "teal";
  return <article className="card exercise-card">
    <div className="exercise-card-head"><Badge tone={tone}>{status}</Badge><span className="muted">{new Date(assignment.assigned_at).toLocaleDateString()}</span></div>
    <h2>{exercise?.title || `Exercise #${assignment.exercise_id}`}</h2>
    <p>{exercise?.description || "Open this activity when you are ready."}</p>
    <div className="tag-list"><span className="badge badge-teal">{exercise?.approach || "Care activity"}</span><span className="badge badge-sage">Difficulty {exercise?.difficulty ?? "—"}/5</span></div>
    {assignment.selection_reason && <p className="selection-reason">Why your therapist selected this: {assignment.selection_reason}</p>}
    {status === "COMPLETED" && <div className="feedback-summary"><span>Mood {assignment.mood_before} → {assignment.mood_after}</span><span>Helpful {assignment.helpfulness_rating}/5</span><span>Felt like {assignment.perceived_difficulty}/5</span>{assignment.feedback_note && <p>{assignment.feedback_note}</p>}</div>}
    {status === "SKIPPED" && <p className="form-error">Skipped{assignment.skip_reason ? `: ${assignment.skip_reason}` : ""}</p>}
    {!final && activeForm !== assignment.id && <div className="button-row left">{status === "ASSIGNED" && <button className="btn btn-ghost" type="button" disabled={submitting} onClick={() => onStart(assignment.id)}>Mark started</button>}<button className="btn btn-primary" type="button" disabled={submitting} onClick={() => onOpen(assignment.id, "complete")}>Complete</button><button className="btn btn-ghost" type="button" disabled={submitting} onClick={() => onOpen(assignment.id, "skip")}>Skip</button></div>}
    {activeForm === assignment.id && <form className="exercise-feedback-form" onSubmit={onSubmit}><div className="card-title">{mode === "complete" ? "Exercise feedback" : "Skip exercise"}</div>{mode === "complete" ? <div className="feedback-grid"><NumberInput label="Mood before" field="mood_before" max="10" feedback={feedback} setFeedback={setFeedback} /><NumberInput label="Mood after" field="mood_after" max="10" feedback={feedback} setFeedback={setFeedback} /><NumberInput label="Helpfulness" field="helpfulness_rating" max="5" feedback={feedback} setFeedback={setFeedback} /><NumberInput label="Perceived difficulty" field="perceived_difficulty" max="5" feedback={feedback} setFeedback={setFeedback} /></div> : <div className="field"><label>Reason for skipping (optional)</label><textarea value={feedback.skip_reason} onChange={(event) => setFeedback({ ...feedback, skip_reason: event.target.value })} /></div>}<div className="field"><label>Optional feedback note</label><textarea value={feedback.feedback_note} onChange={(event) => setFeedback({ ...feedback, feedback_note: event.target.value })} /></div>{validationError && <div className="form-error" role="alert">{validationError}</div>}<div className="button-row left"><button className="btn btn-primary" type="submit" disabled={submitting}>{submitting ? "Saving…" : mode === "complete" ? "Save completion" : "Save skipped status"}</button><button className="btn btn-ghost" type="button" disabled={submitting} onClick={onCancel}>Cancel</button></div></form>}
  </article>;
}

function NumberInput({ label, field, max, feedback, setFeedback }) {
  return <div className="field"><label>{label} (1–{max})</label><input required type="number" min="1" max={max} step="1" value={feedback[field]} onChange={(event) => setFeedback({ ...feedback, [field]: event.target.value })} /></div>;
}
