import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router";
import Badge from "../components/Badge.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";
import { formatApiError } from "../lib/errors.js";

const confidenceTone = { LOW: "clay", MODERATE: "teal", HIGH: "sage" };

export default function CarePlan() {
  const { id } = useParams();
  const patientId = Number(id);
  const [patient, setPatient] = useState(null);
  const [assignments, setAssignments] = useState([]);
  const [exercises, setExercises] = useState([]);
  const [history, setHistory] = useState([]);
  const [preview, setPreview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [manual, setManual] = useState({ exercise_id: "", selection_reason: "Clinician-selected exercise" });
  const [approachOptions, setApproachOptions] = useState(null);
  const [selectedApproaches, setSelectedApproaches] = useState([]);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [nextPatient, nextAssignments, nextExercises, nextHistory, nextApproaches] = await Promise.all([
        api.getPatient(patientId), api.listExerciseAssignments(patientId), api.listExercises(), api.listCarePlanRecommendations(patientId), api.getCarePlanApproachOptions(patientId),
      ]);
      setPatient(nextPatient);
      setAssignments(Array.isArray(nextAssignments) ? nextAssignments : []);
      setExercises(Array.isArray(nextExercises) ? nextExercises : []);
      setHistory(Array.isArray(nextHistory) ? nextHistory : []);
      setApproachOptions(nextApproaches);
      setSelectedApproaches(Array.isArray(nextApproaches?.target_approaches) ? nextApproaches.target_approaches : []);
    } catch (requestError) { setError(formatApiError(requestError, "Unable to load this adaptive care plan.")); }
    finally { setLoading(false); }
  }, [patientId]);

  useEffect(() => { load(); }, [load]);

  const exerciseById = useMemo(() => Object.fromEntries(exercises.map((item) => [item.id, item])), [exercises]);
  const activeIds = new Set(assignments.filter((item) => ["ASSIGNED", "STARTED"].includes(item.status)).map((item) => item.exercise_id));
  const summary = useMemo(() => {
    const final = assignments.filter((item) => ["COMPLETED", "SKIPPED", "EXPIRED"].includes(item.status));
    const completed = assignments.filter((item) => item.status === "COMPLETED");
    const helpful = completed.map((item) => Number(item.helpfulness_rating)).filter(Number.isFinite);
    const changes = completed.map((item) => Number(item.mood_after) - Number(item.mood_before)).filter(Number.isFinite);
    return {
      completion: final.length ? `${Math.round(completed.length / final.length * 100)}%` : "No evidence",
      helpfulness: helpful.length ? (helpful.reduce((a, b) => a + b, 0) / helpful.length).toFixed(1) : "—",
      mood: changes.length ? (changes.reduce((a, b) => a + b, 0) / changes.length).toFixed(1) : "—",
      active: assignments.filter((item) => ["ASSIGNED", "STARTED"].includes(item.status)).length,
    };
  }, [assignments]);

  async function calculate(persist) {
    setWorking(persist ? "generate" : "preview"); setError(""); setSuccess("");
    try {
      const result = persist ? await api.generateCarePlan(patientId) : await api.previewCarePlan(patientId);
      setPreview(result);
      if (persist) { setSuccess("Recommendations generated for clinician review. No exercise has been assigned yet."); await load(); }
    } catch (requestError) { setError(formatApiError(requestError, "Unable to calculate recommendations.")); }
    finally { setWorking(""); }
  }

  async function action(kind, recommendation, reason = "") {
    setWorking(`${kind}-${recommendation.recommendation_id}`); setError(""); setSuccess("");
    try {
      if (kind === "approve") await api.approveCarePlanRecommendation(recommendation.recommendation_id);
      if (kind === "reject") await api.rejectCarePlanRecommendation(recommendation.recommendation_id, reason);
      if (kind === "assign") await api.assignCarePlanRecommendation(recommendation.recommendation_id);
      setSuccess(kind === "approve" ? "Recommendation approved. Assignment still requires a separate action." : kind === "reject" ? "Recommendation rejected and retained in the audit history." : "Approved recommendation assigned to the patient.");
      await load();
    } catch (requestError) { setError(formatApiError(requestError, `Unable to ${kind} this recommendation.`)); }
    finally { setWorking(""); }
  }

  async function manualAssign(event) {
    event.preventDefault(); setWorking("manual"); setError("");
    try {
      await api.createExerciseAssignment({ patient_id: patientId, exercise_id: Number(manual.exercise_id), selection_reason: manual.selection_reason.trim() || "Clinician-selected exercise" });
      setSuccess("Exercise assigned manually. The adaptive workflow remains optional decision support.");
      setManual({ exercise_id: "", selection_reason: "Clinician-selected exercise" });
      await load();
    } catch (requestError) { setError(formatApiError(requestError, "Unable to create the manual assignment.")); }
    finally { setWorking(""); }
  }

  function toggleApproach(approach) {
    setSelectedApproaches((current) => current.includes(approach)
      ? current.filter((item) => item !== approach)
      : [...current, approach].sort());
  }

  async function saveApproaches(event) {
    event.preventDefault(); setWorking("approaches"); setError(""); setSuccess("");
    try {
      const updated = await api.updatePatient(patientId, {
        target_approaches: selectedApproaches.length ? selectedApproaches.join(",") : null,
      });
      setPatient(updated);
      setSuccess("Additional care-plan approaches saved. Recommendations are still generated only on request.");
      await load();
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to save care-plan approaches."));
    } finally { setWorking(""); }
  }

  const currentRecommendations = preview?.recommendations || [];
  if (loading && !patient) return <><TopBar title="Adaptive care plan" /><div className="content"><div className="card"><p className="muted" role="status">Loading patient care-plan evidence…</p></div></div></>;

  return <><TopBar title={patient ? `${patient.full_name} · Adaptive care plan` : "Adaptive care plan"} action={<Link className="btn btn-ghost" to={`/patients/${id}`}>Back to patient</Link>} /><div className="content">
    {error && <div className="form-error page-error" role="alert">{error} <button className="btn btn-ghost btn-small" type="button" onClick={load}>Retry</button></div>}
    {success && <div className="success-panel" role="status">{success}</div>}
    {patient && <><div className="clinical-boundary">Personalized adaptive scoring is clinician decision support—not an automatic prescription. Recommendations require approval and a separate assignment action.</div><section className="care-profile card"><div><span className="eyebrow">Care profile</span><h2>{patient.primary_diagnosis} · {patient.severity}</h2><p>Preferred approach: {patient.preferred_approach || "No preference recorded"}</p></div><div className="care-metrics"><Metric value={summary.completion} label="Completion rate" /><Metric value={summary.helpfulness} label="Avg helpfulness" /><Metric value={summary.mood} label="Avg mood change" /><Metric value={summary.active} label="Active assignments" /></div></section>
    <form className="card care-approaches-card" onSubmit={saveApproaches}><div><span className="eyebrow">Clinical configuration</span><h2>Care-plan approaches</h2><p>Primary/preferred approach: <strong>{approachOptions?.preferred_approach || "No preference recorded"}</strong></p><p className="muted">Choose additional approaches explicitly. Only approaches provided by the assigned therapist are available.</p></div><fieldset><legend>Additional clinician-approved approaches</legend><div className="approach-choice-list">{(approachOptions?.available_approaches || []).filter((approach) => approach !== approachOptions?.preferred_approach).map((approach) => <label className={`approach-choice${selectedApproaches.includes(approach) ? " selected" : ""}`} key={approach}><input type="checkbox" checked={selectedApproaches.includes(approach)} onChange={() => toggleApproach(approach)} />{approach}</label>)}</div>{(approachOptions?.available_approaches || []).filter((approach) => approach !== approachOptions?.preferred_approach).length === 0 && <p className="muted">The assigned therapist has no additional configured approaches.</p>}</fieldset><button className="btn btn-primary" type="submit" disabled={Boolean(working)}>{working === "approaches" ? "Saving…" : "Save approach choices"}</button></form></>}
    <div className="button-row left care-actions"><button className="btn btn-ghost" type="button" disabled={Boolean(working)} onClick={() => calculate(false)}>{working === "preview" ? "Calculating…" : "Preview recommendations"}</button><button className="btn btn-primary" type="button" disabled={Boolean(working)} onClick={() => calculate(true)}>{working === "generate" ? "Generating…" : "Generate for review"}</button></div>
    {preview && <section><div className="section-heading"><h2>Ranked recommendation preview</h2><span>{preview.candidates_excluded} excluded by hard rules</span></div>{currentRecommendations.length === 0 ? <div className="card empty-state"><h3>No eligible recommendations</h3><p>Review the eligibility blockers below before generating a stored recommendation run.</p></div> : <div className="care-recommendation-grid">{currentRecommendations.map((row) => <RecommendationCard key={row.recommendation_id || row.exercise_id} row={row} previewOnly={!row.recommendation_id} working={working} onAction={action} />)}</div>}<EligibilityReview excluded={preview.excluded} /></section>}
    <section className="grid grid-2 care-lower"><form className="card" onSubmit={manualAssign}><div className="card-title">Manual exercise assignment</div><p className="muted">Preserved alongside adaptive recommendations.</p><div className="field"><label>Exercise</label><select required value={manual.exercise_id} onChange={(event) => setManual({ ...manual, exercise_id: event.target.value })}><option value="">Select exercise…</option>{exercises.filter((item) => item.is_active !== false && !activeIds.has(item.id)).map((item) => <option key={item.id} value={item.id}>{item.title} · {item.approach} · difficulty {item.difficulty}</option>)}</select></div><div className="field"><label>Therapist assignment reason</label><textarea required value={manual.selection_reason} onChange={(event) => setManual({ ...manual, selection_reason: event.target.value })} /></div><button className="btn btn-primary" type="submit" disabled={Boolean(working)}>{working === "manual" ? "Assigning…" : "Assign manually"}</button></form><div className="card"><div className="card-title">Current assignments</div>{assignments.length === 0 ? <div className="empty-state compact"><h3>No exercise history</h3><p>This patient has no assignments yet.</p></div> : <ul className="member-list">{assignments.slice().reverse().map((assignment) => <li key={assignment.id}><span>{exerciseById[assignment.exercise_id]?.title || `Exercise #${assignment.exercise_id}`}</span><Badge tone={assignment.status === "COMPLETED" ? "sage" : assignment.status === "SKIPPED" ? "clay" : "teal"}>{assignment.status}</Badge></li>)}</ul>}</div></section>
    <section><div className="section-heading"><h2>Recommendation history</h2><span>{history.length}</span></div>{history.length === 0 ? <div className="card empty-state"><h3>No generated recommendations yet</h3><p>Preview is read-only. Generate a run to create auditable review records.</p></div> : <div className="care-recommendation-grid">{history.map((row) => <RecommendationCard key={row.recommendation_id} row={row} working={working} onAction={action} />)}</div>}</section>
  </div></>;
}

function Metric({ value, label }) { return <div><strong>{value}</strong><span>{label}</span></div>; }

function EligibilityReview({ excluded }) {
  const rows = Array.isArray(excluded) ? excluded : [];
  if (rows.length === 0) return null;
  const blockers = [...new Set(rows.flatMap((row) => row.reasons || []))];
  return <aside className="card eligibility-review"><span className="eyebrow">Hard eligibility rules</span><h3>Eligibility review</h3><ul>{blockers.slice(0, 6).map((reason) => <li key={reason}>{reason}</li>)}</ul><details><summary>See exclusions by exercise ({rows.length})</summary><div className="eligibility-exclusion-list">{rows.map((row) => <div key={row.exercise_id}><strong>{row.exercise_title}</strong><ul>{(row.reasons || []).map((reason) => <li key={reason}>{reason}</li>)}</ul></div>)}</div></details></aside>;
}

function RecommendationCard({ row, previewOnly = false, working, onAction }) {
  const [expanded, setExpanded] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const busy = working.endsWith(`-${row.recommendation_id}`);
  return <article className="card recommendation-card"><header><div><span className="eyebrow">Rank {row.rank}</span><h3>{row.exercise_title}</h3></div><strong>{Math.round(row.final_score * 100)}%</strong></header><div className="tag-list"><Badge tone={confidenceTone[row.confidence] || "teal"}>{row.confidence} confidence</Badge><Badge tone={row.status === "REJECTED" ? "clay" : row.status === "ASSIGNED" ? "sage" : "teal"}>{previewOnly ? "PREVIEW" : row.status}</Badge></div><p>{row.reason}</p><button className="btn btn-ghost btn-small" type="button" onClick={() => setExpanded((value) => !value)}>{expanded ? "Hide score breakdown" : "Show score breakdown"}</button>{expanded && <div className="score-breakdown">{Object.entries(row.components).map(([name, value]) => <div key={name}><span>{name.replaceAll("_", " ")}</span><strong>{(value * 100).toFixed(0)}%</strong></div>)}<p className="muted">Evidence: {row.evidence.same_exercise_trials} same-exercise and {row.evidence.same_approach_trials} same-approach completed trials.</p></div>}{!previewOnly && row.status === "PROPOSED" && <div className="button-row left"><button className="btn btn-primary btn-small" disabled={busy} type="button" onClick={() => onAction("approve", row)}>Approve</button><button className="btn btn-ghost btn-small" disabled={busy} type="button" onClick={() => setRejecting(true)}>Reject</button></div>}{!previewOnly && row.status === "APPROVED" && <div className="button-row left"><button className="btn btn-primary btn-small" disabled={busy} type="button" onClick={() => onAction("assign", row)}>Assign exercise</button><button className="btn btn-ghost btn-small" disabled={busy} type="button" onClick={() => setRejecting(true)}>Reject</button></div>}{rejecting && <form className="reject-form" onSubmit={(event) => { event.preventDefault(); if (reason.trim()) onAction("reject", row, reason); }}><div className="field"><label>Clinical rejection reason</label><textarea required minLength="2" value={reason} onChange={(event) => setReason(event.target.value)} /></div><div className="button-row left"><button className="btn btn-primary btn-small" type="submit">Confirm rejection</button><button className="btn btn-ghost btn-small" type="button" onClick={() => setRejecting(false)}>Cancel</button></div></form>}</article>;
}
