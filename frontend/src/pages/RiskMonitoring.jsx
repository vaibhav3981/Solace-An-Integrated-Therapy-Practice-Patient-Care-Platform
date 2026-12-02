import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { useAuth } from "../auth/AuthContext.jsx";
import Badge from "../components/Badge.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";
import { formatApiError } from "../lib/errors.js";

const emptyFilters = { risk_level: "", alert_status: "", confidence: "", therapist_id: "", date_from: "", date_to: "" };
const tone = (level) => level === "HIGH" ? "clay" : level === "ELEVATED" ? "teal" : level === "LOW" ? "sage" : "teal";

export default function RiskMonitoring() {
  const { user } = useAuth();
  const [overview, setOverview] = useState(null);
  const [therapists, setTherapists] = useState([]);
  const [filters, setFilters] = useState(emptyFilters);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const query = useMemo(() => {
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([key, value]) => { if (value) params.set(key, value); });
    return params.toString();
  }, [filters]);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const requests = [api.getRiskOverview(query)];
      if (user.role === "ADMIN") requests.push(api.listTherapists());
      const [nextOverview, nextTherapists = []] = await Promise.all(requests);
      setOverview(nextOverview); setTherapists(nextTherapists);
    } catch (requestError) { setError(formatApiError(requestError, "Unable to load risk monitoring.")); }
    finally { setLoading(false); }
  }, [query, user.role]);
  useEffect(() => { load(); }, [load]);

  async function recomputeAll() {
    setWorking("all"); setError(""); setSuccess("");
    try {
      const result = await api.recomputeAllRisk();
      setSuccess(`Recomputed ${result.succeeded} patients; ${result.failed} failed; ${result.alerts_created} new alerts.`);
      await load();
    } catch (requestError) { setError(formatApiError(requestError, "Practice-wide recomputation failed.")); }
    finally { setWorking(""); }
  }

  async function acknowledge(alert) {
    setWorking(`ack-${alert.id}`); setError("");
    try { await api.acknowledgeRiskAlert(alert.id); setSuccess("Alert acknowledged for clinical review."); await load(); }
    catch (requestError) { setError(formatApiError(requestError)); }
    finally { setWorking(""); }
  }

  const counts = overview?.counts || {};
  return <><TopBar title="Risk monitoring" action={user.role === "ADMIN" && <button className="btn btn-primary" type="button" disabled={Boolean(working)} onClick={recomputeAll}>{working === "all" ? "Recomputing…" : "Recompute active patients"}</button>} /><div className="content">
    <div className="clinical-boundary">Personalized multi-signal early warnings compare each patient with their own baseline. They require clinician review and are not diagnoses or crisis predictions.</div>
    {error && <div className="form-error page-error" role="alert">{error} <button className="btn btn-ghost btn-small" onClick={load}>Retry</button></div>}
    {success && <div className="success-panel" role="status">{success}</div>}
    <div className="grid risk-stat-grid">
      <RiskStat label="Open alerts" value={counts.open_alerts ?? "—"} />
      <RiskStat label="Elevated patients" value={counts.elevated_patients ?? "—"} />
      <RiskStat label="High signals" value={counts.high_patients ?? "—"} />
      <RiskStat label="Acknowledged" value={counts.acknowledged_alerts ?? "—"} />
      <RiskStat label="Resolved" value={counts.resolved_alerts ?? "—"} />
      <RiskStat label="Insufficient data" value={counts.insufficient_patients ?? "—"} />
      <RiskStat label="Recently changed" value={counts.recently_changed_scores ?? "—"} />
    </div>
    <div className="card risk-filters"><div className="card-title">Filters</div><div className="control-grid">
      <Filter label="Risk level" value={filters.risk_level} onChange={(value) => setFilters({ ...filters, risk_level: value })} options={["LOW", "ELEVATED", "HIGH", "INSUFFICIENT_DATA"]} />
      <Filter label="Alert status" value={filters.alert_status} onChange={(value) => setFilters({ ...filters, alert_status: value })} options={["OPEN", "ACKNOWLEDGED", "RESOLVED", "DISMISSED"]} />
      <Filter label="Confidence" value={filters.confidence} onChange={(value) => setFilters({ ...filters, confidence: value })} options={["LOW", "MODERATE", "HIGH"]} />
      {user.role === "ADMIN" && <Filter label="Assigned therapist" value={filters.therapist_id} onChange={(value) => setFilters({ ...filters, therapist_id: value })} options={therapists.map((item) => ({ value: item.id, label: item.full_name }))} />}
      <div className="field"><label>From date</label><input type="date" value={filters.date_from} onChange={(event) => setFilters({ ...filters, date_from: event.target.value })} /></div>
      <div className="field"><label>To date</label><input type="date" value={filters.date_to} onChange={(event) => setFilters({ ...filters, date_to: event.target.value })} /></div>
    </div><button className="btn btn-ghost btn-small" type="button" onClick={() => setFilters(emptyFilters)}>Clear filters</button></div>
    {loading ? <div className="card"><p className="muted" role="status">Loading early-warning signals…</p></div> : <>
      <section><div className="section-heading"><h2>Patients</h2><span>Last background run: {overview?.last_background_run ? new Date(overview.last_background_run).toLocaleString() : "Not run in this process"}</span></div>
        {!overview?.patients?.length ? <div className="card empty-state"><h3>No patients match these filters</h3><p>Clear filters or run a new calculation.</p></div> : <div className="care-recommendation-grid">{overview.patients.map((row) => <article className="card risk-patient-card" key={row.patient_id}><div><span className="eyebrow">Patient monitoring</span><h3>{row.patient_name}</h3></div>{row.risk ? <><div className="tag-list"><Badge tone={tone(row.risk.risk_level)}>{row.risk.risk_level}</Badge><Badge tone="teal">{row.risk.confidence} confidence</Badge></div>{row.risk.risk_score == null ? <strong className="risk-score">Insufficient data</strong> : <strong className="risk-score">{Math.round(row.risk.risk_score * 100)}%</strong>}<p>{row.risk.summary}</p></> : <p className="muted">No calculation yet.</p>}<Link className="btn btn-ghost btn-small" to={`/patients/${row.patient_id}/risk-monitoring`}>Review patient signal</Link></article>)}</div>}
      </section>
      <section><div className="section-heading"><h2>Alert workflow</h2><span>{overview?.alerts?.length || 0}</span></div>{!overview?.alerts?.length ? <div className="card empty-state"><h3>No alerts match these filters</h3><p>Stable recalculations are recorded without creating alert spam.</p></div> : <div className="care-recommendation-grid">{overview.alerts.map((alert) => <article className="card alert-card" key={alert.id}><div className="tag-list"><Badge tone={tone(alert.alert_level)}>{alert.alert_level}</Badge><Badge tone={alert.status === "OPEN" ? "clay" : "teal"}>{alert.status}</Badge></div><p>{alert.trigger_reason}</p><span className="muted">{new Date(alert.created_at).toLocaleString()}</span><div className="button-row left"><Link className="btn btn-ghost btn-small" to={`/patients/${alert.patient_id}/risk-monitoring`}>Review</Link>{alert.status === "OPEN" && <button className="btn btn-primary btn-small" disabled={Boolean(working)} onClick={() => acknowledge(alert)}>Acknowledge</button>}</div></article>)}</div>}</section>
    </>}
  </div></>;
}

function RiskStat({ label, value }) { return <div className="card"><div className="card-title">{label}</div><div className="stat-number">{value}</div></div>; }
function Filter({ label, value, onChange, options }) { return <div className="field"><label>{label}</label><select value={value} onChange={(event) => onChange(event.target.value)}><option value="">All</option>{options.map((item) => { const option = typeof item === "string" ? { value: item, label: item } : item; return <option key={option.value} value={option.value}>{option.label}</option>; })}</select></div>; }
