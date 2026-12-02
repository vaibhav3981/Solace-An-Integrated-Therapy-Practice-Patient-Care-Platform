import { useEffect, useMemo, useState } from "react";
import Badge from "../components/Badge.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";

export default function Billing() {
  const [records, setRecords] = useState([]);
  const [patients, setPatients] = useState([]);
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({ patient_id: "", amount: "" });
  const [error, setError] = useState("");

  const load = () => api.listBilling().then(setRecords).catch((requestError) => setError(requestError.message));

  useEffect(() => {
    load();
    api.listPatients().then(setPatients).catch((requestError) => setError(requestError.message));
  }, []);

  const patientNames = useMemo(
    () => Object.fromEntries(patients.map((patient) => [patient.id, patient.full_name])),
    [patients],
  );

  async function createRecord(event) {
    event.preventDefault();
    setError("");
    try {
      await api.createBilling({
        patient_id: Number(form.patient_id),
        appointment_id: null,
        amount: Number(form.amount),
        paid: false,
      });
      setForm({ patient_id: "", amount: "" });
      setShowForm(false);
      load();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  async function markPaid(id) {
    try {
      await api.markBillingPaid(id);
      load();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  return (
    <>
      <TopBar
        title="Billing"
        action={<button className="btn btn-primary" onClick={() => setShowForm((value) => !value)}>{showForm ? "Cancel" : "+ New record"}</button>}
      />
      <div className="content">
        {error && <div className="form-error page-error" role="alert">{error}</div>}
        {showForm && (
          <form className="card form-card" onSubmit={createRecord}>
            <div className="field">
              <label>Patient</label>
              <select required value={form.patient_id} onChange={(event) => setForm({ ...form, patient_id: event.target.value })}>
                <option value="">Select patient</option>
                {patients.map((patient) => <option key={patient.id} value={patient.id}>{patient.full_name}</option>)}
              </select>
            </div>
            <div className="field">
              <label>Amount</label>
              <input required min="0" step="0.01" type="number" value={form.amount} onChange={(event) => setForm({ ...form, amount: event.target.value })} />
            </div>
            <button className="btn btn-primary" type="submit">Create record</button>
          </form>
        )}

        <div className="card">
          {records.length === 0 ? (
            <div className="empty-state"><h3>No billing records</h3><p>New charges will appear here.</p></div>
          ) : (
            <table className="table">
              <thead><tr><th>Patient</th><th>Issued</th><th>Amount</th><th>Status</th><th></th></tr></thead>
              <tbody>
                {records.map((record) => (
                  <tr key={record.id}>
                    <td>{patientNames[record.patient_id] || `Patient #${record.patient_id}`}</td>
                    <td>{new Date(record.issued_at).toLocaleDateString()}</td>
                    <td>€{record.amount.toFixed(2)}</td>
                    <td><Badge tone={record.paid ? "sage" : "clay"}>{record.paid ? "Paid" : "Outstanding"}</Badge></td>
                    <td>{!record.paid && <button className="btn btn-ghost btn-small" onClick={() => markPaid(record.id)}>Mark paid</button>}</td>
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
