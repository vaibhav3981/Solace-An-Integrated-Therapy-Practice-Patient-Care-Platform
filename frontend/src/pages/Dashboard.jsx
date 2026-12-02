import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { useAuth } from "../auth/AuthContext.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";
import { formatApiError } from "../lib/errors.js";

const GROUP_CONSENT_TYPE = "group_therapy";

// Same selection as cohort_formation._latest_group_consent: latest by granted_at, then id.
export function latestGroupConsent(records) {
  return (Array.isArray(records) ? records : [])
    .filter((record) => String(record?.consent_type).trim().toLowerCase() === GROUP_CONSENT_TYPE)
    .sort((first, second) => {
      const timeDifference = new Date(second.granted_at).getTime() - new Date(first.granted_at).getTime();
      return timeDifference || Number(second.id || 0) - Number(first.id || 0);
    })[0] || null;
}

function GroupTherapyConsentCard({ patientId }) {
  const [records, setRecords] = useState([]);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const load = useCallback(async () => {
    if (!patientId) {
      setLoading(false);
      setError("This account is not linked to a patient profile.");
      return;
    }
    setLoading(true);
    try {
      const nextRecords = await api.listConsent();
      setRecords(Array.isArray(nextRecords) ? nextRecords : []);
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to load your group therapy consent."));
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => { load(); }, [load]);

  const latest = latestGroupConsent(records);
  const granted = latest?.granted === true;

  async function setGroupConsent(nextGranted) {
    setWorking(true); setError(""); setSuccess("");
    try {
      if (nextGranted) {
        await api.createConsent({ patient_id: patientId, consent_type: GROUP_CONSENT_TYPE, granted: true });
      } else {
        await api.updateConsent(latest.id, { granted: false });
      }
      setSuccess(nextGranted
        ? "You have opted in to group therapy. Your clinician will review whether a group is right for you."
        : "Your group therapy consent was withdrawn.");
      await load();
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to update group therapy consent."));
    } finally { setWorking(false); }
  }

  return (
    <section className="card adaptive-consent-card" aria-labelledby="group-consent-title">
      <div>
        <span className="eyebrow">Your choice</span>
        <h2 id="group-consent-title">Group therapy participation</h2>
        <p>With your permission, your care team can consider you for a small therapy group alongside your individual sessions. You can withdraw at any time.</p>
        <p className="muted">Current status: <strong>{granted ? "Consent granted" : latest ? "Consent withdrawn" : "Not granted"}</strong>{granted && latest.granted_at && <> on {new Date(latest.granted_at).toLocaleDateString()}</>}</p>
        <p className="clinical-boundary">Opting in does not place you in a group. Suitability and final group placement remain clinician decisions.</p>
        {error && <div className="form-error" role="alert">{error}</div>}
        {success && <div className="success-panel" role="status">{success}</div>}
      </div>
      <button className={granted ? "btn btn-ghost" : "btn btn-primary"} type="button" disabled={loading || working || !patientId} onClick={() => setGroupConsent(!granted)}>
        {working ? "Saving…" : granted ? "Withdraw consent" : "Opt in to group therapy"}
      </button>
    </section>
  );
}

function WeeklyAvailabilityCard() {
  const [sets, setSets] = useState([]);
  const [current, setCurrent] = useState(null);
  const [chosen, setChosen] = useState([]);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const applyCurrent = (mine) => {
    setCurrent(mine || null);
    setChosen(Array.isArray(mine?.availability_sets) ? mine.availability_sets : []);
  };

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [nextSets, mine] = await Promise.all([api.listAvailabilitySets(), api.getMyAvailability()]);
      setSets(Array.isArray(nextSets) ? nextSets : []);
      applyCurrent(mine);
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to load your weekly availability."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Submit in catalogue order so the request is stable regardless of click order.
  const orderedChoice = sets.map((set) => set.key).filter((key) => chosen.includes(key));
  const savedKeys = current?.availability_sets || [];
  const unchanged = orderedChoice.length === savedKeys.length && orderedChoice.every((key) => savedKeys.includes(key));

  function toggle(key) {
    setSuccess("");
    setChosen((keys) => keys.includes(key) ? keys.filter((value) => value !== key) : [...keys, key]);
  }

  async function save(event) {
    event.preventDefault();
    if (orderedChoice.length === 0 || unchanged) return;
    setWorking(true); setError(""); setSuccess("");
    try {
      const saved = await api.updateMyAvailabilitySets(orderedChoice);
      applyCurrent(saved || { availability_sets: orderedChoice, slots: [] });
      setSuccess("Your weekly availability was saved.");
    } catch (requestError) {
      setError(formatApiError(requestError, "Unable to save your weekly availability."));
    } finally { setWorking(false); }
  }

  const currentLabels = sets.filter((set) => savedKeys.includes(set.key)).map((set) => set.label);
  const currentLabel = currentLabels.length ? currentLabels.join("; ") : current?.slots?.length ? `Custom: ${current.slots.join(", ")}` : "Not set";

  return (
    <form className="card adaptive-consent-card" aria-labelledby="weekly-availability-title" onSubmit={save}>
      <div>
        <span className="eyebrow">Your schedule</span>
        <h2 id="weekly-availability-title">My weekly availability</h2>
        <p>Choose every weekly pattern you can usually attend. Your care team uses this when planning group sessions.</p>
        <p className="muted">Current selection: <strong>{loading ? "Loading…" : currentLabel}</strong></p>
        <fieldset className="field" disabled={loading || working} style={{ border: 0, margin: 0, padding: 0 }}>
          <legend>Availability</legend>
          <div className="button-row left">
            {sets.map((set) => (
              <label className="checkbox-chip" key={set.key}>
                <input type="checkbox" value={set.key} checked={chosen.includes(set.key)} onChange={() => toggle(set.key)} />
                {set.label}
              </label>
            ))}
          </div>
        </fieldset>
        {error && <div className="form-error" role="alert">{error}</div>}
        {success && <div className="success-panel" role="status">{success}</div>}
      </div>
      <button className="btn btn-primary" type="submit" disabled={loading || working || orderedChoice.length === 0 || unchanged}>
        {working ? "Saving…" : "Save availability"}
      </button>
    </form>
  );
}

function UpcomingAppointments({ appointments, patientView = false }) {
  const upcoming = appointments
    .filter((appointment) => appointment.status === "SCHEDULED")
    .sort((a, b) => new Date(a.scheduled_at) - new Date(b.scheduled_at))
    .slice(0, 5);

  if (upcoming.length === 0) {
    return <div className="empty-state"><h3>Nothing scheduled yet</h3><p>Your next sessions will appear here.</p></div>;
  }

  return (
    <table className="table">
      <thead>
        <tr>
          {!patientView && <th>Patient</th>}
          <th>When</th>
          <th>Session</th>
        </tr>
      </thead>
      <tbody>
        {upcoming.map((appointment) => (
          <tr key={appointment.id}>
            {!patientView && <td>Patient #{appointment.patient_id}</td>}
            <td>{new Date(appointment.scheduled_at).toLocaleString()}</td>
            <td>
              {appointment.video_call_url ? (
                <a href={appointment.video_call_url} className="table-link" target="_blank" rel="noreferrer">Join session</a>
              ) : "Link pending"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const [patients, setPatients] = useState([]);
  const [therapists, setTherapists] = useState([]);
  const [appointments, setAppointments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const requests = [api.listAppointments()];
    if (user.role !== "PATIENT") requests.push(api.listPatients());
    if (user.role === "ADMIN") requests.push(api.listTherapists());

    Promise.all(requests)
      .then(([nextAppointments, nextPatients = [], nextTherapists = []]) => {
        setAppointments(nextAppointments);
        setPatients(nextPatients);
        setTherapists(nextTherapists);
      })
      .catch((requestError) => setError(requestError.message))
      .finally(() => setLoading(false));
  }, [user.role]);

  const scheduledCount = appointments.filter((appointment) => appointment.status === "SCHEDULED").length;
  const title = user.role === "PATIENT" ? `Welcome, ${user.fullName}` : user.role === "THERAPIST" ? "My practice" : "Practice overview";
  const firstName = user.fullName?.split(" ")[0] || "there";

  return (
    <>
      <TopBar title={title} />
      <div className="content">
        {error && <div className="form-error page-error" role="alert">{error}</div>}

        {user.role !== "PATIENT" && (
          <section className="card dashboard-hero">
            <div>
              <span className="eyebrow">{user.role === "ADMIN" ? "Practice pulse" : "Your clinical day"}</span>
              <h2>{greeting()}, {firstName}.</h2>
              <p>{user.role === "ADMIN" ? "A clear view of the people, sessions, and care workflows moving today." : "Your caseload and next sessions are gathered here, with room to focus on each person."}</p>
            </div>
            <img src={`/assets/solace/mascots/${user.role === "ADMIN" ? "mascot-insight" : "mascot-calm"}.svg`} alt="" aria-hidden="true" />
          </section>
        )}

        {user.role === "ADMIN" && (
          <div className="grid grid-3 dashboard-stats">
            <MetricCard title="Active patients" value={patients.length} label="across the practice" mascot="mascot-calm" />
            <MetricCard title="Therapists" value={therapists.length} label="on the team" mascot="mascot-insight" />
            <MetricCard title="Scheduled sessions" value={scheduledCount} label="upcoming practice-wide" mascot="mascot-breathing" />
          </div>
        )}

        {user.role === "THERAPIST" && (
          <div className="grid grid-2 dashboard-stats">
            <MetricCard title="My caseload" value={patients.length} label="assigned patients" mascot="mascot-insight" />
            <MetricCard title="My upcoming sessions" value={scheduledCount} label="scheduled" mascot="mascot-breathing" />
          </div>
        )}

        {user.role === "PATIENT" && (
          <div className="patient-welcome card dashboard-stats">
            <div><span className="eyebrow">Your care space</span><h2>How are you feeling today?</h2><p>There is no right or wrong feeling. Your appointments, check-ins, and exercises are here when you are ready.</p><div className="button-row left"><Link className="btn btn-primary" to="/mood">Check in with my mood</Link><Link className="btn btn-ghost" to="/exercises">Continue an exercise</Link></div></div>
            <div className="patient-next-count"><span>{scheduledCount}</span><small>upcoming {scheduledCount === 1 ? "session" : "sessions"}</small></div>
          </div>
        )}

        {user.role === "PATIENT" && <GroupTherapyConsentCard patientId={user.patientId} />}
        {user.role === "PATIENT" && <WeeklyAvailabilityCard />}

        <nav className="dashboard-quick-links" aria-label="Quick actions">
          {(user.role === "ADMIN" ? [
            ["/patients", "Review patients", "Caseload and assignments"],
            ["/matching", "Smart matching", "Run reviewed matches"],
            ["/risk-monitoring", "Risk monitoring", "Explainable early warnings"],
          ] : user.role === "THERAPIST" ? [
            ["/patients", "My caseload", "Patient notes and mood history"],
            ["/risk-monitoring", "Early warnings", "Changes from personal baselines"],
            ["/groups", "My groups", "Membership and schedules"],
          ] : [
            ["/mood", "My mood", "Check in and see your trend"],
            ["/exercises", "My exercises", "Your assigned care activities"],
            ["/appointments", "My sessions", "Upcoming appointments and links"],
          ]).map(([to, label, description]) => <Link className="card quick-link" to={to} key={to}><span>{label}</span><small>{description}</small><b aria-hidden="true">→</b></Link>)}
        </nav>

        <div className="card appointment-panel">
          <div className="section-heading compact"><h2>{user.role === "ADMIN" ? "Next appointments" : "My next appointments"}</h2><Link to="/appointments">View schedule →</Link></div>
          {loading ? <p className="muted">Loading…</p> : <UpcomingAppointments appointments={appointments} patientView={user.role === "PATIENT"} />}
        </div>
      </div>
    </>
  );
}

function MetricCard({ title, value, label, mascot }) {
  return <article className="card metric-card"><div><div className="card-title">{title}</div><div className="stat-number">{value}</div><div className="stat-label">{label}</div></div><img src={`/assets/solace/mascots/${mascot}.svg`} alt="" aria-hidden="true" /></article>;
}

function greeting() {
  const hour = new Date().getHours();
  return hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}
