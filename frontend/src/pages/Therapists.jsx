import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import AvailabilityEditor, { parseAvailability } from "../components/AvailabilityEditor.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";
import { formatApiError } from "../lib/errors.js";

const APPROACHES = ["CBT", "PSYCHODYNAMIC", "DBT", "HUMANISTIC", "ACT"];
const DIAGNOSES = ["ANXIETY", "DEPRESSION", "TRAUMA_PTSD", "OCD", "BIPOLAR", "OTHER"];
const emptyForm = { approaches: [], specialties: [], max_caseload: 20, weekly_availability: "" };

export function splitCsv(value) {
  return typeof value === "string"
    ? value.split(",").map((item) => item.trim()).filter(Boolean)
    : [];
}

function normalizeRoster(value) {
  if (!Array.isArray(value)) return [];
  return value.filter(Boolean).map((therapist) => ({
    ...therapist,
    full_name: therapist.full_name || "Unnamed therapist",
    email: therapist.email || "No email on file",
    approachesList: splitCsv(therapist.approaches),
    specialtiesList: splitCsv(therapist.specialties),
    availabilityList: parseAvailability(therapist.weekly_availability),
    current_caseload: Number.isFinite(Number(therapist.current_caseload)) ? Number(therapist.current_caseload) : 0,
  }));
}

export default function Therapists() {
  const [therapists, setTherapists] = useState([]);
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [validationError, setValidationError] = useState("");
  const [success, setSuccess] = useState("");
  const [mutation, setMutation] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setTherapists(normalizeRoster(await api.listTherapists()));
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to load the therapist roster."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  function openEdit(therapist) {
    setEditing(therapist);
    setForm({
      approaches: therapist.approachesList,
      specialties: therapist.specialtiesList,
      max_caseload: therapist.max_caseload || 20,
      weekly_availability: therapist.weekly_availability || "",
    });
    setValidationError("");
    setSuccess("");
  }

  function toggle(field, value) {
    setForm((current) => ({
      ...current,
      [field]: current[field].includes(value)
        ? current[field].filter((item) => item !== value)
        : [...current[field], value],
    }));
  }

  async function saveProfile(event) {
    event.preventDefault();
    const maxCaseload = Number(form.max_caseload);
    if (!form.approaches.length || !form.specialties.length) {
      setValidationError("Select at least one approach and one diagnosis specialty.");
      return;
    }
    if (!Number.isInteger(maxCaseload) || maxCaseload < 1) {
      setValidationError("Maximum caseload must be a whole number greater than zero.");
      return;
    }
    setMutation({ type: "save", id: editing.id });
    setValidationError("");
    setError("");
    try {
      await api.updateTherapist(editing.id, {
        approaches: form.approaches.join(","),
        specialties: form.specialties.join(","),
        max_caseload: maxCaseload,
        weekly_availability: form.weekly_availability || null,
      });
      setEditing(null);
      setSuccess(`${editing.full_name}'s clinical profile was updated.`);
      await load();
    } catch (requestError) {
      setValidationError(formatApiError(requestError, "Unable to update this therapist profile."));
    } finally {
      setMutation(null);
    }
  }

  async function removeTherapist(therapist) {
    if (!window.confirm(`Remove ${therapist.full_name}'s clinical profile?`)) return;
    setMutation({ type: "delete", id: therapist.id });
    setError("");
    setSuccess("");
    try {
      await api.deleteTherapist(therapist.id);
      setSuccess(`${therapist.full_name}'s unlinked profile was removed.`);
      await load();
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to remove this therapist. Linked accounts, patients, appointments, groups, or matching history must be reassigned first."));
    } finally {
      setMutation(null);
    }
  }

  return (
    <>
      <TopBar title="Therapists" action={<Link className="btn btn-primary" to="/staff">Manage login accounts</Link>} />
      <div className="content">
        <p className="clinical-boundary roster-boundary">Clinical profiles are managed here. Create accounts, set roles, and administer passwords on the Staff page.</p>
        {error && <div className="form-error page-error" role="alert">{error} <button className="btn btn-ghost btn-small" type="button" onClick={load}>Retry</button></div>}
        {success && <div className="success-panel" role="status">{success}</div>}

        {editing && (
          <form className="card form-card" onSubmit={saveProfile}>
            <div className="card-title">Edit clinical profile · {editing.full_name}</div>
            <p className="muted">{editing.email}</p>
            <ChoiceField label="Therapy approaches" values={APPROACHES} selected={form.approaches} onToggle={(value) => toggle("approaches", value)} />
            <ChoiceField label="Diagnosis specialties" values={DIAGNOSES} selected={form.specialties} onToggle={(value) => toggle("specialties", value)} />
            <div className="field"><label>Maximum caseload</label><input min="1" type="number" value={form.max_caseload} onChange={(event) => setForm({ ...form, max_caseload: event.target.value })} /></div>
            <AvailabilityEditor value={form.weekly_availability} onChange={(value) => setForm({ ...form, weekly_availability: value })} />
            {validationError && <div className="form-error" role="alert">{validationError}</div>}
            <div className="button-row left"><button className="btn btn-primary" type="submit" disabled={Boolean(mutation)}>{mutation?.type === "save" ? "Saving…" : "Save profile"}</button><button className="btn btn-ghost" type="button" disabled={Boolean(mutation)} onClick={() => setEditing(null)}>Cancel</button></div>
          </form>
        )}

        <div className="card">
          {loading ? <p className="muted" role="status">Loading therapist roster…</p> : therapists.length === 0 ? (
            <div className="empty-state"><h3>No therapist profiles yet</h3><p>Create a linked therapist account from Staff to build the practice roster.</p><Link className="btn btn-primary" to="/staff">Open Staff</Link></div>
          ) : (
            <div className="table-scroll"><table className="table">
              <thead><tr><th>Name</th><th>Specialties</th><th>Approaches</th><th>Caseload</th><th>Availability</th><th></th></tr></thead>
              <tbody>{therapists.map((therapist) => (
                <tr key={therapist.id}>
                  <td><strong>{therapist.full_name}</strong><br /><span className="muted">{therapist.email}</span></td>
                  <td><TagList values={therapist.specialtiesList} empty="Not set" /></td>
                  <td><TagList values={therapist.approachesList} empty="Not set" /></td>
                  <td>{therapist.current_caseload} / {therapist.max_caseload ?? "—"}</td>
                  <td>{therapist.availabilityList.length ? therapist.availabilityList.join(", ") : "Not set"}</td>
                  <td className="table-actions"><button className="btn btn-ghost btn-small" type="button" disabled={Boolean(mutation)} onClick={() => openEdit(therapist)}>Edit profile</button><button className="btn btn-ghost btn-small" type="button" disabled={Boolean(mutation)} onClick={() => removeTherapist(therapist)}>{mutation?.type === "delete" && mutation.id === therapist.id ? "Removing…" : "Remove"}</button></td>
                </tr>
              ))}</tbody>
            </table></div>
          )}
        </div>
      </div>
    </>
  );
}

function ChoiceField({ label, values, selected, onToggle }) {
  return <div className="field"><label>{label}</label><div className="checkbox-grid">{values.map((value) => <label className="checkbox-chip" key={value}><input type="checkbox" checked={selected.includes(value)} onChange={() => onToggle(value)} />{value.replace("_", "/")}</label>)}</div></div>;
}

function TagList({ values, empty }) {
  return values.length ? <div className="tag-list">{values.map((value) => <span className="badge badge-teal" key={value}>{value.replace("_", "/")}</span>)}</div> : <span className="muted">{empty}</span>;
}
