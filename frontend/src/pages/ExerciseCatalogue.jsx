import { useCallback, useEffect, useState } from "react";
import Badge from "../components/Badge.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";
import { formatApiError } from "../lib/errors.js";

const APPROACHES = ["CBT", "PSYCHODYNAMIC", "DBT", "HUMANISTIC", "ACT"];
const DIAGNOSES = ["ANXIETY", "DEPRESSION", "TRAUMA_PTSD", "OCD", "BIPOLAR", "OTHER"];
const SEVERITIES = ["MILD", "MODERATE", "SEVERE"];
const emptyForm = { title: "", description: "", approach: "CBT", difficulty: 1, is_active: true, supported_diagnoses: [], minimum_severity: "", maximum_severity: "", minimum_days_before_repeat: "", contraindication_tags: "", is_introductory: false };

function list(value) {
  if (Array.isArray(value)) return value;
  return typeof value === "string" ? value.split(",").map((item) => item.trim()).filter(Boolean) : [];
}

export default function ExerciseCatalogue() {
  const [exercises, setExercises] = useState([]);
  const [loading, setLoading] = useState(true);
  const [editingId, setEditingId] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try { const rows = await api.listExercises(); setExercises(Array.isArray(rows) ? rows : []); }
    catch (requestError) { setError(formatApiError(requestError, "Unable to load the exercise catalogue.")); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { load(); }, [load]);

  function openCreate() { setEditingId(null); setForm(emptyForm); setShowForm(true); setError(""); }
  function openEdit(exercise) {
    setEditingId(exercise.id);
    setForm({
      title: exercise.title || "", description: exercise.description || "", approach: exercise.approach || "CBT",
      difficulty: exercise.difficulty ?? 1, is_active: exercise.is_active !== false,
      supported_diagnoses: list(exercise.supported_diagnoses), minimum_severity: exercise.minimum_severity || "",
      maximum_severity: exercise.maximum_severity || "", minimum_days_before_repeat: exercise.minimum_days_before_repeat ?? "",
      contraindication_tags: exercise.contraindication_tags || "", is_introductory: Boolean(exercise.is_introductory),
    });
    setShowForm(true);
  }
  function toggleDiagnosis(value) { setForm((current) => ({ ...current, supported_diagnoses: current.supported_diagnoses.includes(value) ? current.supported_diagnoses.filter((item) => item !== value) : [...current.supported_diagnoses, value] })); }
  async function save(event) {
    event.preventDefault();
    const difficulty = Number(form.difficulty);
    if (!Number.isInteger(difficulty) || difficulty < 1 || difficulty > 5) { setError("Difficulty must be a whole number from 1 to 5."); return; }
    setSaving(true); setError(""); setSuccess("");
    const payload = { ...form, difficulty, supported_diagnoses: form.supported_diagnoses.length ? form.supported_diagnoses.join(",") : null, minimum_severity: form.minimum_severity || null, maximum_severity: form.maximum_severity || null, minimum_days_before_repeat: form.minimum_days_before_repeat === "" ? null : Number(form.minimum_days_before_repeat), contraindication_tags: form.contraindication_tags.trim() || null };
    try {
      if (editingId) await api.updateExercise(editingId, payload); else await api.createExercise(payload);
      setSuccess(editingId ? "Exercise configuration updated." : "Exercise added to the catalogue.");
      setShowForm(false); setForm(emptyForm); setEditingId(null); await load();
    } catch (requestError) { setError(formatApiError(requestError, "Unable to save this exercise.")); }
    finally { setSaving(false); }
  }

  return <><TopBar title="Exercise catalogue" action={<button className="btn btn-primary" type="button" onClick={showForm ? () => setShowForm(false) : openCreate}>{showForm ? "Cancel" : "+ Add exercise"}</button>} /><div className="content">
    {error && <div className="form-error page-error" role="alert">{error}</div>}{success && <div className="success-panel" role="status">{success}</div>}
    {showForm && <form className="card catalogue-form" onSubmit={save}><div className="card-title">{editingId ? "Edit exercise configuration" : "New exercise"}</div><div className="control-grid"><div className="field"><label>Title</label><input required value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} /></div><div className="field"><label>Approach</label><select value={form.approach} onChange={(event) => setForm({ ...form, approach: event.target.value })}>{APPROACHES.map((value) => <option key={value}>{value}</option>)}</select></div><div className="field"><label>Difficulty (1–5)</label><input required type="number" min="1" max="5" value={form.difficulty} onChange={(event) => setForm({ ...form, difficulty: event.target.value })} /></div></div><div className="field"><label>Description</label><textarea required value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></div><div className="field"><label>Supported diagnoses (none means all)</label><div className="checkbox-grid">{DIAGNOSES.map((value) => <label className="checkbox-chip" key={value}><input type="checkbox" checked={form.supported_diagnoses.includes(value)} onChange={() => toggleDiagnosis(value)} />{value}</label>)}</div></div><div className="control-grid"><div className="field"><label>Minimum severity</label><select value={form.minimum_severity} onChange={(event) => setForm({ ...form, minimum_severity: event.target.value })}><option value="">Any</option>{SEVERITIES.map((value) => <option key={value}>{value}</option>)}</select></div><div className="field"><label>Maximum severity</label><select value={form.maximum_severity} onChange={(event) => setForm({ ...form, maximum_severity: event.target.value })}><option value="">Any</option>{SEVERITIES.map((value) => <option key={value}>{value}</option>)}</select></div><div className="field"><label>Repeat interval (days)</label><input type="number" min="0" max="365" value={form.minimum_days_before_repeat} onChange={(event) => setForm({ ...form, minimum_days_before_repeat: event.target.value })} /></div></div><div className="field"><label>Therapist-managed contraindication tags (documentation only)</label><input value={form.contraindication_tags} onChange={(event) => setForm({ ...form, contraindication_tags: event.target.value })} /></div><div className="checkbox-grid"><label className="checkbox-chip"><input type="checkbox" checked={form.is_active} onChange={(event) => setForm({ ...form, is_active: event.target.checked })} />Active</label><label className="checkbox-chip"><input type="checkbox" checked={form.is_introductory} onChange={(event) => setForm({ ...form, is_introductory: event.target.checked })} />Introductory exercise</label></div><button className="btn btn-primary" type="submit" disabled={saving}>{saving ? "Saving…" : "Save exercise"}</button></form>}
    <div className="card">{loading ? <p className="muted" role="status">Loading exercise catalogue…</p> : exercises.length === 0 ? <div className="empty-state"><h3>No exercises configured</h3><p>Add an introductory exercise to begin.</p></div> : <div className="table-scroll"><table className="table"><thead><tr><th>Exercise</th><th>Approach</th><th>Difficulty</th><th>Diagnoses</th><th>Severity</th><th>Status</th><th></th></tr></thead><tbody>{exercises.map((exercise) => <tr key={exercise.id}><td><strong>{exercise.title}</strong><br /><span className="muted">{exercise.is_introductory ? "Introductory" : "Standard"}</span></td><td>{exercise.approach}</td><td>{exercise.difficulty}/5</td><td>{list(exercise.supported_diagnoses).join(", ") || "All"}</td><td>{exercise.minimum_severity || "Any"}–{exercise.maximum_severity || "Any"}</td><td><Badge tone={exercise.is_active === false ? "clay" : "sage"}>{exercise.is_active === false ? "Inactive" : "Active"}</Badge></td><td><button className="btn btn-ghost btn-small" type="button" onClick={() => openEdit(exercise)}>Edit</button></td></tr>)}</tbody></table></div>}</div>
  </div></>;
}
