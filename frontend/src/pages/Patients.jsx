import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { useAuth } from "../auth/AuthContext.jsx";
import Badge from "../components/Badge.jsx";
import AvailabilityEditor from "../components/AvailabilityEditor.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";

const DIAGNOSES = ["ANXIETY", "DEPRESSION", "TRAUMA_PTSD", "OCD", "BIPOLAR", "OTHER"];
const SEVERITIES = ["MILD", "MODERATE", "SEVERE"];
const APPROACHES = ["CBT", "PSYCHODYNAMIC", "DBT", "HUMANISTIC", "ACT"];
const severityTone = { MILD: "sage", MODERATE: "teal", SEVERE: "clay" };
const emptyForm = {
  full_name: "",
  email: "",
  primary_diagnosis: "ANXIETY",
  severity: "MILD",
  preferred_approach: "CBT",
  therapist_id: "",
  weekly_availability: "",
  group_therapy_opt_in: false,
  group_therapy_suitable: false,
  is_active: true,
};

export default function Patients() {
  const { user } = useAuth();
  const [patients, setPatients] = useState([]);
  const [therapists, setTherapists] = useState([]);
  const [form, setForm] = useState(emptyForm);
  const [editingId, setEditingId] = useState(null);
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState("");

  const load = () => api.listPatients().then(setPatients).catch((requestError) => setError(requestError.message));

  useEffect(() => {
    load();
    if (user.role === "ADMIN") {
      api.listTherapists().then(setTherapists).catch((requestError) => setError(requestError.message));
    }
  }, [user.role]);

  const therapistNames = useMemo(
    () => Object.fromEntries(therapists.map((therapist) => [therapist.id, therapist.full_name])),
    [therapists],
  );

  function openCreate() {
    setEditingId(null);
    setForm(emptyForm);
    setShowForm(true);
  }

  function openEdit(patient) {
    setEditingId(patient.id);
    setForm({
      full_name: patient.full_name,
      email: patient.email,
      primary_diagnosis: patient.primary_diagnosis,
      severity: patient.severity,
      preferred_approach: patient.preferred_approach || "",
      therapist_id: patient.therapist_id || "",
      weekly_availability: patient.weekly_availability || "",
      group_therapy_opt_in: Boolean(patient.group_therapy_opt_in),
      group_therapy_suitable: Boolean(patient.group_therapy_suitable),
      is_active: patient.is_active !== false,
    });
    setShowForm(true);
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    try {
      if (editingId) {
        await api.updatePatient(editingId, {
          full_name: form.full_name,
          primary_diagnosis: form.primary_diagnosis,
          severity: form.severity,
          preferred_approach: form.preferred_approach || null,
          therapist_id: form.therapist_id ? Number(form.therapist_id) : null,
          weekly_availability: form.weekly_availability || null,
          group_therapy_opt_in: form.group_therapy_opt_in,
          group_therapy_suitable: form.group_therapy_suitable,
          is_active: form.is_active,
        });
      } else {
        const patient = await api.createPatient({
          full_name: form.full_name,
          email: form.email,
          primary_diagnosis: form.primary_diagnosis,
          severity: form.severity,
          preferred_approach: form.preferred_approach || null,
          weekly_availability: form.weekly_availability || null,
          group_therapy_opt_in: form.group_therapy_opt_in,
          group_therapy_suitable: form.group_therapy_suitable,
          is_active: form.is_active,
        });
        if (form.therapist_id) {
          await api.updatePatient(patient.id, { therapist_id: Number(form.therapist_id) });
        }
      }
      setShowForm(false);
      setForm(emptyForm);
      load();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  return (
    <>
      <TopBar
        title={user.role === "THERAPIST" ? "My caseload" : "Patients"}
        action={user.role === "ADMIN" && (
          <button className="btn btn-primary" onClick={showForm ? () => setShowForm(false) : openCreate}>
            {showForm ? "Cancel" : "+ Add patient"}
          </button>
        )}
      />
      <div className="content">
        {error && <div className="form-error page-error" role="alert">{error}</div>}
        {showForm && (
          <form className="card form-card" onSubmit={handleSubmit}>
            <div className="card-title">{editingId ? "Edit patient" : "New patient"}</div>
            <div className="field"><label>Full name</label><input required value={form.full_name} onChange={(event) => setForm({ ...form, full_name: event.target.value })} /></div>
            <div className="field"><label>Email</label><input required disabled={Boolean(editingId)} type="email" value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} /></div>
            <div className="field"><label>Primary diagnosis</label><select value={form.primary_diagnosis} onChange={(event) => setForm({ ...form, primary_diagnosis: event.target.value })}>{DIAGNOSES.map((value) => <option key={value}>{value}</option>)}</select></div>
            <div className="field"><label>Severity</label><select value={form.severity} onChange={(event) => setForm({ ...form, severity: event.target.value })}>{SEVERITIES.map((value) => <option key={value}>{value}</option>)}</select></div>
            <div className="field"><label>Preferred approach</label><select value={form.preferred_approach} onChange={(event) => setForm({ ...form, preferred_approach: event.target.value })}><option value="">No preference</option>{APPROACHES.map((value) => <option key={value}>{value}</option>)}</select></div>
            <div className="field"><label>Assigned therapist</label><select value={form.therapist_id} onChange={(event) => setForm({ ...form, therapist_id: event.target.value })}><option value="">Unassigned</option>{therapists.map((therapist) => <option key={therapist.id} value={therapist.id}>{therapist.full_name}</option>)}</select></div>
            <AvailabilityEditor value={form.weekly_availability} onChange={(value) => setForm({ ...form, weekly_availability: value })} />
            <div className="checkbox-grid">
              <label className="checkbox-chip"><input type="checkbox" checked={form.group_therapy_opt_in} onChange={(event) => setForm({ ...form, group_therapy_opt_in: event.target.checked })} />Patient opted into group therapy</label>
              <label className="checkbox-chip"><input type="checkbox" checked={form.group_therapy_suitable} onChange={(event) => setForm({ ...form, group_therapy_suitable: event.target.checked })} />Clinician marked suitable</label>
              <label className="checkbox-chip"><input type="checkbox" checked={form.is_active} onChange={(event) => setForm({ ...form, is_active: event.target.checked })} />Active patient</label>
            </div>
            <p className="clinical-boundary">Opt-in does not replace a valid patient-authored group-therapy consent record. Both are required for cohort formation.</p>
            <button className="btn btn-primary" type="submit">{editingId ? "Save changes" : "Save patient"}</button>
          </form>
        )}

        <div className="card">
          {patients.length === 0 ? (
            <div className="empty-state"><h3>No patients yet</h3><p>{user.role === "THERAPIST" ? "No patients are currently assigned to you." : "Add your first patient to get started."}</p></div>
          ) : (
            <table className="table">
              <thead><tr><th>Name</th><th>Diagnosis</th><th>Severity</th><th>Approach</th><th>Therapist</th>{user.role === "ADMIN" && <th></th>}</tr></thead>
              <tbody>
                {patients.map((patient) => (
                  <tr key={patient.id}>
                    <td><Link className="table-link" to={`/patients/${patient.id}`}>{patient.full_name}</Link></td>
                    <td>{patient.primary_diagnosis}</td>
                    <td><Badge tone={severityTone[patient.severity]}>{patient.severity}</Badge></td>
                    <td>{patient.preferred_approach || "—"}</td>
                    <td>{patient.therapist_id ? therapistNames[patient.therapist_id] || `Therapist #${patient.therapist_id}` : "Unassigned"}</td>
                    {user.role === "ADMIN" && <td><button className="btn btn-ghost btn-small" onClick={() => openEdit(patient)}>Edit</button></td>}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </>
  );
}
