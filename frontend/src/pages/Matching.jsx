import { useEffect, useState } from "react";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";

export default function Matching() {
  const [records, setRecords] = useState([]);
  const [running, setRunning] = useState(false);
  const [lastResult, setLastResult] = useState(null);
  const [error, setError] = useState("");

  const load = () => api.listMatchRecords().then(setRecords).catch((requestError) => setError(requestError.message));

  useEffect(() => {
    load();
  }, []);

  async function handleRun() {
    setRunning(true);
    setError("");
    try {
      const result = await api.runMatching();
      setLastResult(result);
      load();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setRunning(false);
    }
  }

  return (
    <>
      <TopBar
        title="Smart matching"
        action={
          <button className="btn btn-primary" onClick={handleRun} disabled={running}>
            {running ? "Running…" : "Run matching"}
          </button>
        }
      />
      <div className="content">
        {error && <div className="form-error page-error" role="alert">{error}</div>}
        <div className="card" style={{ marginBottom: 18 }}>
          <div className="card-title">How this works</div>
          <p style={{ color: "var(--ink-soft)", fontSize: 14, lineHeight: 1.6 }}>
            Every unassigned patient is matched to a therapist using capacitated stable matching
            (a Hospital/Residents-style Gale-Shapley algorithm): patients propose to their
            best-fitting therapist first, therapists hold their best-fitting patients up to their
            remaining caseload, and lower-fitting proposals get bumped and try the next best
            option. The result is a stable match — no unmatched pair would both prefer each other
            over their current assignment.
          </p>
        </div>

        {lastResult && (
          <div className="card" style={{ marginBottom: 18, borderColor: "var(--sage)" }}>
            <div className="card-title">Last run</div>
            <p>
              <span className="stat-number" style={{ fontSize: 22 }}>
                {lastResult.matches_made}
              </span>{" "}
              new match{lastResult.matches_made === 1 ? "" : "es"} made.
            </p>
          </div>
        )}

        <div className="card">
          <div className="card-title">Match history</div>
          {records.length === 0 ? (
            <div className="empty-state">
              <h3>No matches yet</h3>
              <p>Run matching to assign unassigned patients to therapists.</p>
            </div>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Patient</th>
                  <th>Therapist</th>
                  <th>Score</th>
                  <th>Reasoning</th>
                  <th>When</th>
                </tr>
              </thead>
              <tbody>
                {records.map((r) => (
                  <tr key={r.id}>
                    <td>#{r.patient_id}</td>
                    <td>#{r.therapist_id}</td>
                    <td style={{ fontFamily: "var(--font-mono)" }}>{r.score.toFixed(2)}</td>
                    <td style={{ fontSize: 13, color: "var(--ink-soft)" }}>{r.reasoning}</td>
                    <td style={{ whiteSpace: "nowrap" }}>{new Date(r.matched_at).toLocaleString()}</td>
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
