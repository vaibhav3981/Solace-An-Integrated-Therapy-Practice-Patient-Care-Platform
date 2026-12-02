import { useEffect, useState } from "react";
import Badge from "../components/Badge.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";

const APPROACHES = ["CBT", "PSYCHODYNAMIC", "DBT", "HUMANISTIC", "ACT"];
const DIAGNOSES = ["ANXIETY", "DEPRESSION", "TRAUMA_PTSD", "OCD", "BIPOLAR", "OTHER"];

const roleTone = { ADMIN: "clay", THERAPIST: "teal", PATIENT: "sage" };

const emptyForm = {
  full_name: "",
  email: "",
  password: "",
  role: "THERAPIST",
  approaches: [],
  specialties: [],
  max_caseload: 20,
};

export default function Staff() {
  const [users, setUsers] = useState([]);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const load = () => api.listUsers().then(setUsers).catch(() => {});

  useEffect(() => {
    load();
  }, []);

  function toggle(field, value) {
    setForm((prev) => {
      const set = new Set(prev[field]);
      set.has(value) ? set.delete(value) : set.add(value);
      return { ...prev, [field]: Array.from(set) };
    });
  }

  async function handleSubmit(event) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      const payload = {
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        password: form.password,
        role: form.role,
      };
      if (form.role === "THERAPIST") {
        payload.therapist = {
          approaches: form.approaches.join(","),
          specialties: form.specialties.join(","),
          max_caseload: Number(form.max_caseload) || 20,
        };
      }
      await api.createUser(payload);
      setForm(emptyForm);
      setShowForm(false);
      load();
    } catch (submitError) {
      setError(submitError.message || "Unable to create account");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(id) {
    if (!window.confirm("Remove this account? This cannot be undone.")) return;
    try {
      await api.deleteUser(id);
      load();
    } catch (deleteError) {
      window.alert(deleteError.message || "Unable to remove this account");
    }
  }

  return (
    <>
      <TopBar
        title="Manage staff"
        action={
          <button className="btn btn-primary" onClick={() => setShowForm((s) => !s)}>
            {showForm ? "Cancel" : "+ Add account"}
          </button>
        }
      />
      <div className="content">
        {showForm && (
          <form className="card" style={{ marginBottom: 18, maxWidth: 520 }} onSubmit={handleSubmit}>
            <div className="field">
              <label>Full name</label>
              <input
                required
                value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })}
              />
            </div>
            <div className="field">
              <label>Email</label>
              <input
                type="email"
                required
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
              />
            </div>
            <div className="field">
              <label>Temporary password</label>
              <input
                type="password"
                minLength={8}
                required
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
              />
            </div>
            <div className="field">
              <label>Role</label>
              <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                <option value="THERAPIST">Therapist</option>
                <option value="ADMIN">Admin</option>
              </select>
            </div>

            {form.role === "THERAPIST" && (
              <>
                <div className="field">
                  <label>Therapy approaches trained in</label>
                  <div className="checkbox-grid">
                    {APPROACHES.map((a) => (
                      <label key={a} className="checkbox-chip">
                        <input
                          type="checkbox"
                          checked={form.approaches.includes(a)}
                          onChange={() => toggle("approaches", a)}
                        />
                        {a}
                      </label>
                    ))}
                  </div>
                </div>
                <div className="field">
                  <label>Diagnosis specialties</label>
                  <div className="checkbox-grid">
                    {DIAGNOSES.map((d) => (
                      <label key={d} className="checkbox-chip">
                        <input
                          type="checkbox"
                          checked={form.specialties.includes(d)}
                          onChange={() => toggle("specialties", d)}
                        />
                        {d.replace("_", "/")}
                      </label>
                    ))}
                  </div>
                </div>
                <div className="field">
                  <label>Max caseload</label>
                  <input
                    type="number"
                    min={1}
                    value={form.max_caseload}
                    onChange={(e) => setForm({ ...form, max_caseload: e.target.value })}
                  />
                </div>
              </>
            )}

            {error && (
              <div className="form-error" role="alert">
                {error}
              </div>
            )}
            <button className="btn btn-primary" type="submit" disabled={submitting}>
              {submitting ? "Creating…" : "Create account"}
            </button>
          </form>
        )}

        <div className="card">
          {users.length === 0 ? (
            <div className="empty-state">
              <h3>No accounts yet</h3>
              <p>Add your first therapist or admin above.</p>
            </div>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Email</th>
                  <th>Role</th>
                  <th>Created</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id}>
                    <td>{u.full_name}</td>
                    <td>{u.email}</td>
                    <td>
                      <Badge tone={roleTone[u.role]}>{u.role}</Badge>
                    </td>
                    <td>{new Date(u.created_at).toLocaleDateString()}</td>
                    <td className="table-actions">
                      <button className="btn btn-ghost btn-small" onClick={() => handleDelete(u.id)}>
                        Remove
                      </button>
                    </td>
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
