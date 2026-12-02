import { useEffect, useMemo, useState } from "react";
import { useAuth } from "../auth/AuthContext.jsx";
import Badge from "../components/Badge.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";

const statusTone = { SCHEDULED: "teal", COMPLETED: "sage", CANCELLED: "clay", NO_SHOW: "clay" };

export default function Appointments() {
  const { user } = useAuth();
  const [appointments, setAppointments] = useState([]);
  const [patients, setPatients] = useState([]);
  const [therapists, setTherapists] = useState([]);
  const [showForm, setShowForm] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ patient_id: "", therapist_id: "", scheduled_at: "" });

  const canSchedule = user.role !== "PATIENT";
  const load = () => api.listAppointments().then(setAppointments).catch((requestError) => setError(requestError.message));

  useEffect(() => {
    load();
    if (canSchedule) {
      api.listPatients().then(setPatients).catch((requestError) => setError(requestError.message));
    }
    if (user.role === "ADMIN") {
      api.listTherapists().then(setTherapists).catch((requestError) => setError(requestError.message));
    }
  }, [canSchedule, user.role]);

  const patientNames = useMemo(() => Object.fromEntries(patients.map((patient) => [patient.id, patient.full_name])), [patients]);
  const therapistNames = useMemo(() => Object.fromEntries(therapists.map((therapist) => [therapist.id, therapist.full_name])), [therapists]);

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    try {
      await api.createAppointment({
        patient_id: Number(form.patient_id),
        therapist_id: user.role === "THERAPIST" ? user.therapistId : Number(form.therapist_id),
        scheduled_at: new Date(form.scheduled_at).toISOString(),
      });
      setShowForm(false);
      setForm({ patient_id: "", therapist_id: "", scheduled_at: "" });
      load();
    } catch (requestError) {
      setError(requestError.message);
    }
  }

  const title = user.role === "ADMIN" ? "Appointments" : "My appointments";

  return (
    <>
      <TopBar
        title={title}
        action={canSchedule && <button className="btn btn-primary" onClick={() => setShowForm((value) => !value)}>{showForm ? "Cancel" : "+ Schedule"}</button>}
      />
      <div className="content">
        {error && <div className="form-error page-error" role="alert">{error}</div>}
        {showForm && (
          <form className="card form-card" onSubmit={handleSubmit}>
            <div className="field">
              <label>Patient</label>
              <select required value={form.patient_id} onChange={(event) => setForm({ ...form, patient_id: event.target.value })}>
                <option value="">Select patient</option>
                {patients.map((patient) => <option key={patient.id} value={patient.id}>{patient.full_name}</option>)}
              </select>
            </div>
            {user.role === "ADMIN" && (
              <div className="field">
                <label>Therapist</label>
                <select required value={form.therapist_id} onChange={(event) => setForm({ ...form, therapist_id: event.target.value })}>
                  <option value="">Select therapist</option>
                  {therapists.map((therapist) => <option key={therapist.id} value={therapist.id}>{therapist.full_name}</option>)}
                </select>
              </div>
            )}
            <div className="field">
              <label>Date & time</label>
              <input required type="datetime-local" value={form.scheduled_at} onChange={(event) => setForm({ ...form, scheduled_at: event.target.value })} />
            </div>
            <button className="btn btn-primary" type="submit">Schedule</button>
          </form>
        )}

        <div className="card">
          {appointments.length === 0 ? (
            <div className="empty-state"><h3>Nothing scheduled</h3><p>Your appointments will appear here.</p></div>
          ) : (
            <table className="table">
              <thead><tr>{user.role !== "PATIENT" && <th>Patient</th>}{user.role === "ADMIN" && <th>Therapist</th>}<th>When</th><th>Status</th><th>Session</th></tr></thead>
              <tbody>
                {appointments.map((appointment) => (
                  <tr key={appointment.id}>
                    {user.role !== "PATIENT" && <td>{patientNames[appointment.patient_id] || `Patient #${appointment.patient_id}`}</td>}
                    {user.role === "ADMIN" && <td>{therapistNames[appointment.therapist_id] || `Therapist #${appointment.therapist_id}`}</td>}
                    <td>{new Date(appointment.scheduled_at).toLocaleString()}</td>
                    <td><Badge tone={statusTone[appointment.status]}>{appointment.status}</Badge></td>
                    <td>{appointment.video_call_url?.trim() ? <a href={appointment.video_call_url.trim()} className="table-link" target="_blank" rel="noreferrer">Join Session</a> : "—"}</td>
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
