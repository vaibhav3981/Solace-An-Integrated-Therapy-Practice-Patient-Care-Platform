import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router";
import { useAuth } from "../auth/AuthContext.jsx";
import Badge from "../components/Badge.jsx";
import ChartAxisLabels from "../components/ChartAxisLabels.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";
import { formatApiError } from "../lib/errors.js";

const tone = (level) => level === "HIGH" ? "clay" : level === "LOW" ? "sage" : "teal";

export default function PatientRisk() {
  const { user } = useAuth();
  const { id } = useParams();
  const patientId = Number(id);
  const [patient, setPatient] = useState(null);
  const [history, setHistory] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [preview, setPreview] = useState(null);
  const [loading, setLoading] = useState(true);
  const [working, setWorking] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [action, setAction] = useState({ alertId: null, kind: "", note: "" });

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [nextPatient, nextHistory, nextAlerts] = await Promise.all([
        api.getPatient(patientId), api.getRiskHistory(patientId), api.listRiskAlerts(),
      ]);
      setPatient(nextPatient);
      setHistory(Array.isArray(nextHistory) ? nextHistory : []);
      setAlerts((Array.isArray(nextAlerts) ? nextAlerts : []).filter((item) => item.patient_id === patientId));
    } catch (requestError) { setError(formatApiError(requestError, "Unable to load this patient's risk monitoring.")); }
    finally { setLoading(false); }
  }, [patientId]);
  useEffect(() => { load(); }, [load]);

  const latestStored = history[history.length - 1] || null;
  async function calculate(persist) {
    setWorking(persist ? "compute" : "preview"); setError(""); setSuccess("");
    try {
      if (persist) {
        const outcome = await api.computeRisk(patientId);
        setSuccess(outcome.alert_created ? "Risk history updated and a clinician workflow alert was created." : "Risk history updated; no duplicate or unnecessary alert was created.");
        setPreview(null); await load();
      } else {
        setPreview(await api.previewRisk(patientId));
        setSuccess("Preview calculated without storing a score or creating an alert.");
      }
    } catch (requestError) { setError(formatApiError(requestError, "Unable to calculate the risk signal.")); }
    finally { setWorking(""); }
  }

  async function submitAlert(event) {
    event.preventDefault();
    if (["resolve", "dismiss"].includes(action.kind) && action.note.trim().length < 2) {
      setError(`${action.kind === "resolve" ? "Resolution" : "Dismissal"} requires a short note.`); return;
    }
    setWorking(`alert-${action.alertId}`); setError("");
    try {
      if (action.kind === "acknowledge") await api.acknowledgeRiskAlert(action.alertId, action.note.trim() || null);
      if (action.kind === "resolve") await api.resolveRiskAlert(action.alertId, action.note.trim());
      if (action.kind === "dismiss") await api.dismissRiskAlert(action.alertId, action.note.trim());
      setSuccess(`Alert ${action.kind === "acknowledge" ? "acknowledged" : action.kind === "resolve" ? "resolved" : "dismissed"}. History has been retained.`);
      setAction({ alertId: null, kind: "", note: "" }); await load();
    } catch (requestError) { setError(formatApiError(requestError)); }
    finally { setWorking(""); }
  }

  if (loading && !patient) return <><TopBar title="Patient risk monitoring" /><div className="content"><div className="card"><p className="muted" role="status">Loading personalized baseline evidence…</p></div></div></>;
  return <><TopBar title={patient ? `${patient.full_name} · Risk monitoring` : "Patient risk monitoring"} action={<Link className="btn btn-ghost" to={`/patients/${id}`}>Back to patient</Link>} /><div className="content">
    <div className="clinical-boundary">Risk signals identify meaningful change from this patient's own baseline. They do not diagnose relapse, predict crisis, or replace professional judgment.</div>
    {error && <div className="form-error page-error" role="alert">{error} <button className="btn btn-ghost btn-small" type="button" onClick={load}>Retry</button></div>}
    {success && <div className="success-panel" role="status">{success}</div>}
    <div className="button-row left care-actions"><button className="btn btn-ghost" disabled={Boolean(working)} onClick={() => calculate(false)}>{working === "preview" ? "Calculating…" : "Preview signal"}</button><button className="btn btn-primary" disabled={Boolean(working)} onClick={() => calculate(true)}>{working === "compute" ? "Recomputing…" : "Recompute and store"}</button>{preview && <button className="btn btn-ghost" onClick={() => { setPreview(null); setSuccess(""); }}>Close preview</button>}</div>
    {preview && <PreviewComparison preview={preview} latestStored={latestStored} />}
    {!latestStored ? <div className="card empty-state"><h3>No stored risk calculation yet</h3><p>Preview is read-only. Recompute and store when a clinician wants to begin auditable history.</p></div> : <RiskSummary risk={latestStored} />}
    <section><div className="section-heading"><h2>Risk history</h2><span>{history.length} stored calculation{history.length === 1 ? "" : "s"}</span></div><RiskHistoryChart history={history} /></section>
    <section><div className="section-heading"><h2>Alert history</h2><span>{alerts.length}</span></div>{alerts.length === 0 ? <div className="card empty-state"><h3>No clinician alerts</h3><p>Calculations without meaningful transitions remain in history without creating alert spam.</p></div> : <div className="care-recommendation-grid">{alerts.map((alert) => <article className="card alert-card" key={alert.id}><div className="tag-list"><Badge tone={tone(alert.alert_level)}>{alert.alert_level}</Badge><Badge tone={alert.status === "OPEN" ? "clay" : "teal"}>{alert.status}</Badge></div><p>{alert.trigger_reason}</p><span className="muted">{new Date(alert.created_at).toLocaleString()}</span>{!["RESOLVED", "DISMISSED"].includes(alert.status) && action.alertId !== alert.id && <div className="button-row left"><button className="btn btn-ghost btn-small" onClick={() => setAction({ alertId: alert.id, kind: "acknowledge", note: "" })}>Acknowledge</button><button className="btn btn-primary btn-small" onClick={() => setAction({ alertId: alert.id, kind: "resolve", note: "" })}>Resolve</button>{user.role === "ADMIN" && <button className="btn btn-ghost btn-small" onClick={() => setAction({ alertId: alert.id, kind: "dismiss", note: "" })}>Dismiss</button>}</div>}{action.alertId === alert.id && <form className="reject-form" onSubmit={submitAlert}><div className="field"><label>{action.kind === "resolve" ? "Resolution note" : action.kind === "dismiss" ? "Dismissal reason" : "Acknowledgement note (optional)"}</label><textarea value={action.note} onChange={(event) => setAction({ ...action, note: event.target.value })} /></div><div className="button-row left"><button className="btn btn-primary btn-small" disabled={Boolean(working)}>Confirm {action.kind}</button><button type="button" className="btn btn-ghost btn-small" onClick={() => setAction({ alertId: null, kind: "", note: "" })}>Cancel</button></div></form>}{alert.resolution_note && <p className="clinical-boundary">Follow-up note: {alert.resolution_note}</p>}</article>)}</div>}</section>
  </div></>;
}

function RiskSummary({ risk }) {
  const signals = risk.signals || {};
  const windows = risk.windows || {};
  return <><section className="card risk-summary"><div><span className="eyebrow">Latest stored signal</span><h2>{risk.risk_level === "INSUFFICIENT_DATA" ? "Insufficient data" : `${Math.round(risk.risk_score * 100)}% risk signal`}</h2><div className="tag-list"><Badge tone={tone(risk.risk_level)}>{risk.risk_level}</Badge><Badge tone="teal">{risk.confidence} confidence</Badge></div><p>{risk.summary}</p><span className="muted">Calculated {risk.computed_at ? new Date(risk.computed_at).toLocaleString() : "time unavailable"}</span></div><div className="risk-window"><span>Baseline</span><strong>{formatRange(windows.baseline_start, windows.baseline_end)}</strong><span>Recent</span><strong>{formatRange(windows.recent_start, windows.recent_end)}</strong></div></section><div className="grid grid-3 risk-signal-grid"><SignalCard title="Mood change" signal={signals.mood} kind="trend" /><SignalCard title="Session-note sentiment" signal={signals.sentiment} kind="trend" /><SignalCard title="Attendance" signal={signals.attendance} kind="attendance" /></div><EvidenceReadiness risk={risk} />{risk.data_quality?.length > 0 && <div className="card data-quality"><div className="card-title">Data-quality notes</div><ul>{risk.data_quality.map((item) => <li key={item}>{item}</li>)}</ul></div>}</>;
}

function PreviewComparison({ preview, latestStored }) {
  const comparison = compareRiskCalculations(latestStored, preview);
  return <section className="card risk-preview-panel" aria-labelledby="risk-preview-title"><span className="eyebrow">Current read-only preview</span><h2 id="risk-preview-title">Current evidence compared with stored history</h2><div className="risk-preview-comparison"><RiskSnapshot title="Latest stored" risk={latestStored} /><RiskSnapshot title="Current preview" risk={preview} /></div>{comparison.length === 1 ? <p className="preview-comparison-message">{comparison[0]}</p> : <ul className="preview-comparison-message">{comparison.map((item) => <li key={item}>{item}</li>)}</ul>}<EvidenceReadiness risk={preview} compact /><p className="clinical-boundary">Preview has not been added to risk history.</p></section>;
}

function RiskSnapshot({ title, risk }) {
  if (!risk) return <div><span>{title}</span><strong>No stored calculation</strong></div>;
  const score = genuineRiskScore(risk.risk_score);
  return <div><span>{title}</span><strong>{score === null ? "No numerical signal" : `${Math.round(score * 100)}%`}</strong><small>{risk.risk_level} · {risk.confidence} confidence</small><small>{risk.computed_at ? new Date(risk.computed_at).toLocaleString() : "Time unavailable"}</small></div>;
}

export function compareRiskCalculations(stored, preview) {
  if (!stored) return ["There is no stored calculation to compare with."];
  const changes = [];
  if (stored.risk_level !== preview.risk_level) changes.push(`Risk level changed ${stored.risk_level} → ${preview.risk_level}.`);
  const storedScore = genuineRiskScore(stored.risk_score);
  const previewScore = genuineRiskScore(preview.risk_score);
  if (storedScore !== previewScore) {
    changes.push(storedScore === null || previewScore === null
      ? "Numerical signal availability changed."
      : `Numerical signal changed ${Math.round(storedScore * 100)}% → ${Math.round(previewScore * 100)}%.`);
  }
  if (stored.confidence !== preview.confidence) changes.push(`Confidence changed ${stored.confidence} → ${preview.confidence}.`);
  const contributions = (risk) => Object.fromEntries(Object.entries(risk?.signals || {}).map(([name, signal]) => [name, signal?.contribution ?? null]));
  if (JSON.stringify(contributions(stored)) !== JSON.stringify(contributions(preview))) changes.push("One or more signal contributions changed.");
  const counts = (risk) => Object.fromEntries(Object.entries(risk?.signals || {}).map(([name, signal]) => [name, [signal?.record_count_baseline ?? 0, signal?.record_count_recent ?? 0]]));
  if (!changes.length && JSON.stringify(counts(stored)) !== JSON.stringify(counts(preview))) changes.push("Evidence readiness changed, while the visible signal stayed the same.");
  return changes.length ? changes : ["No visible signal change from the latest stored calculation."];
}

function EvidenceReadiness({ risk, compact = false }) {
  const requirements = risk?.requirements;
  if (!requirements?.signals) return null;
  const labels = { mood: "Mood", sentiment: "Session-note sentiment", attendance: "Attendance" };
  return <section className={`card evidence-readiness${compact ? " compact" : ""}`}><div className="card-title">Evidence readiness</div>{!compact && <p className="muted">Baseline covers the {requirements.windows?.baseline_days}-day period before the latest {requirements.windows?.recent_days}-day recent window. Entries added today cannot create historical baseline evidence.</p>}<div className="evidence-readiness-grid">{Object.entries(requirements.signals).map(([name, required]) => { const signal = risk.signals?.[name] || {}; return <div key={name}><strong>{labels[name] || name}</strong><ReadinessCount label="Baseline" count={signal.record_count_baseline ?? 0} required={required.baseline_minimum} /><ReadinessCount label="Recent" count={signal.record_count_recent ?? 0} required={required.recent_minimum} /></div>; })}</div>{!compact && <p className="muted">Past appointments still marked SCHEDULED do not count as attendance outcomes.</p>}</section>;
}

function ReadinessCount({ label, count, required }) {
  const ready = count >= required;
  return <span><span>{label}: {count} / {required}</span><small>{ready ? "✓ ready" : `needs ${required - count} more`}</small></span>;
}

function SignalCard({ title, signal, kind }) {
  if (!signal?.available) return <article className="card signal-card"><div className="card-title">{title}</div><strong>Unavailable</strong><p>{signal?.reason || "Insufficient data"}</p><span className="muted">Baseline {signal?.record_count_baseline ?? 0} · recent {signal?.record_count_recent ?? 0}</span></article>;
  return <article className="card signal-card"><div className="card-title">{title}</div><strong>{Math.round((signal.contribution || 0) * 100)}% contribution</strong>{kind === "attendance" ? <p>Baseline event rate {formatNumber(signal.baseline_event_rate)} → recent {formatNumber(signal.recent_event_rate)}<br />{signal.recent_no_shows} no-show · {signal.recent_cancellations} cancelled · {signal.recent_completed} completed</p> : <p>Baseline average {formatNumber(signal.baseline_mean)} → recent {formatNumber(signal.recent_mean)}<br />Standardized change {formatNumber(signal.standardized_change)}</p>}<span className="muted">Effective weight {Math.round((signal.effective_weight || 0) * 100)}%</span></article>;
}

export function RiskHistoryChart({ history }) {
  const rows = Array.isArray(history) ? history : [];
  const points = useMemo(() => rows.map((row) => ({ ...row, value: genuineRiskScore(row.risk_score), date: new Date(row.computed_at) })).filter((row) => row.value !== null && !Number.isNaN(row.date.getTime())).sort((a, b) => a.date - b.date), [history]);
  const insufficientCount = rows.filter((row) => row.risk_level === "INSUFFICIENT_DATA" || row.risk_score === null).length;
  const width = 720, height = 220, pad = 34;
  const coords = points.map((point, index) => ({ ...point, x: points.length === 1 ? width / 2 : pad + index * (width - 2 * pad) / (points.length - 1), y: height - pad - point.value * (height - 2 * pad) }));
  return <div className="card risk-chart-container">{coords.length ? <><svg className="risk-history-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Risk history with ${points.length} numerical record${points.length === 1 ? "" : "s"}`}><line x1={pad} x2={width-pad} y1={height-pad-0.6*(height-2*pad)} y2={height-pad-0.6*(height-2*pad)} className="risk-threshold high" /><line x1={pad} x2={width-pad} y1={height-pad-0.3*(height-2*pad)} y2={height-pad-0.3*(height-2*pad)} className="risk-threshold elevated" />{coords.length > 1 && <polyline className="trend-line" points={coords.map((point) => `${point.x},${point.y}`).join(" ")} />}{coords.map((point) => <circle key={point.risk_score_id || point.computed_at} cx={point.x} cy={point.y} r="6" className="trend-point"><title>{`${point.date.toLocaleDateString()}: ${Math.round(point.value * 100)}%, ${point.risk_level}, ${point.confidence} confidence`}</title></circle>)}</svg><ChartAxisLabels first={coords[0].date.toLocaleDateString()} middle="Elevated 30% · High 60%" last={coords[coords.length - 1].date.toLocaleDateString()} plotStartPercent={pad / width * 100} plotEndPercent={(width - pad) / width * 100} single={coords.length === 1} /></> : <div className="empty-state compact"><h3>No numerical risk history</h3><p>Stored calculations without sufficient evidence have no chart value.</p></div>}{insufficientCount > 0 && <p className="muted">{insufficientCount} earlier calculation{insufficientCount === 1 ? " had" : "s had"} insufficient evidence and {insufficientCount === 1 ? "does" : "do"} not have a numerical chart value.</p>}<details><summary>Full calculation audit ({rows.length})</summary><ol className="risk-audit-list">{rows.slice().reverse().map((row, index) => { const value = genuineRiskScore(row.risk_score); return <li key={row.risk_score_id || `${row.computed_at}-${index}`}><strong>{row.computed_at ? new Date(row.computed_at).toLocaleString() : "Time unavailable"}</strong><span>{row.generation_source || "Source unavailable"} · {row.risk_level} · {row.confidence} confidence</span><span>{value === null ? "No numerical signal — insufficient evidence" : `${Math.round(value * 100)}% numerical signal`}</span><p>{row.summary}</p></li>; })}</ol></details></div>;
}

export function genuineRiskScore(value) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 1 ? value : null;
}

function formatRange(start, end) { return start && end ? `${new Date(start).toLocaleDateString()} – ${new Date(end).toLocaleDateString()}` : "Unavailable"; }
function formatNumber(value) { return Number.isFinite(Number(value)) ? Number(value).toFixed(2) : "—"; }
