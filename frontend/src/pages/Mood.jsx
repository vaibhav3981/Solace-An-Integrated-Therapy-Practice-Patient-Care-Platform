import { useCallback, useEffect, useMemo, useState } from "react";
import { useAuth } from "../auth/AuthContext.jsx";
import Tideline from "../components/Tideline.jsx";
import ChartAxisLabels from "../components/ChartAxisLabels.jsx";
import TopBar from "../components/TopBar.jsx";
import { api } from "../lib/api.js";
import { formatApiError } from "../lib/errors.js";

export const DAILY_MOOD_LOG_LIMIT = 2;

export function utcDateKey(value) {
  if (!value) return "";
  const text = String(value);
  const isoDate = text.match(/^(\d{4}-\d{2}-\d{2})/)?.[1];
  if (isoDate) return isoDate;
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "" : parsed.toISOString().slice(0, 10);
}

function normalizeMoodLogs(value) {
  if (!Array.isArray(value)) return [];
  return value
    .map((log) => ({ ...log, mood_score: Number(log?.mood_score) }))
    .filter((log) => Number.isFinite(log.mood_score) && log.mood_score >= 1 && log.mood_score <= 10 && !Number.isNaN(Date.parse(log.logged_at)))
    .sort((first, second) => new Date(first.logged_at) - new Date(second.logged_at));
}

export const MOOD_OPTIONS = [
  { score: 9, label: "Great", note: "I’m feeling amazing", asset: "mood-great.svg" },
  { score: 7, label: "Good", note: "Pretty good overall", asset: "mood-good.svg" },
  { score: 5, label: "Okay", note: "Some ups and downs", asset: "mood-okay.svg" },
  { score: 3, label: "Low", note: "Feeling down or tired", asset: "mood-low.svg" },
  { score: 1, label: "Overwhelmed", note: "Really struggling", asset: "mood-overwhelmed.svg" },
];

export default function Mood() {
  const { user, isAuthLoading } = useAuth();
  const [logs, setLogs] = useState([]);
  const [score, setScore] = useState(5);
  const [note, setNote] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [validationError, setValidationError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [success, setSuccess] = useState("");

  const load = useCallback(async () => {
    if (!user?.patientId) {
      setLoading(false);
      setLoadError("This patient account is not linked to a clinical profile. Ask an administrator to repair the account linkage.");
      return;
    }
    setLoading(true);
    setLoadError("");
    try {
      setLogs(normalizeMoodLogs(await api.listMoodLogs()));
    } catch (requestError) {
      setLoadError(formatApiError(requestError, "Unable to load your mood history."));
    } finally {
      setLoading(false);
    }
  }, [user?.patientId]);

  useEffect(() => {
    if (!isAuthLoading) load();
  }, [isAuthLoading, load]);

  async function submitMood(event) {
    event.preventDefault();
    if (todayCount >= DAILY_MOOD_LOG_LIMIT) {
      setValidationError("You have completed today’s 2 mood check-ins. You can check in again tomorrow (UTC).");
      return;
    }
    const numericScore = Number(score);
    if (!Number.isInteger(numericScore) || numericScore < 1 || numericScore > 10) {
      setValidationError("Mood score must be a whole number from 1 to 10.");
      return;
    }
    setValidationError("");
    setLoadError("");
    setSuccess("");
    setSubmitting(true);
    try {
      await api.createMoodLog({ mood_score: numericScore, note: note.trim() || null });
      setScore(5);
      setNote("");
      setSuccess("Your mood check-in was saved.");
      await load();
    } catch (requestError) {
      if (requestError?.status === 409) {
        setValidationError("You have completed today’s 2 mood check-ins. You can check in again tomorrow (UTC).");
        await load();
      } else {
        setValidationError(formatApiError(requestError, "Unable to save your mood check-in."));
      }
    } finally {
      setSubmitting(false);
    }
  }

  const latest = logs.length ? logs[logs.length - 1] : null;
  const previous = logs.length > 1 ? logs[logs.length - 2] : null;
  const recent = logs.slice(-7);
  const recentAverage = recent.length
    ? (recent.reduce((total, log) => total + log.mood_score, 0) / recent.length).toFixed(1)
    : null;
  const change = latest && previous ? latest.mood_score - previous.mood_score : null;
  const todayUtc = new Date().toISOString().slice(0, 10);
  const todayCount = logs.filter((log) => utcDateKey(log.logged_at) === todayUtc).length;
  const dailyLimitReached = todayCount >= DAILY_MOOD_LOG_LIMIT;

  if (isAuthLoading) {
    return <PageState title="My mood" message="Checking your patient account…" />;
  }

  return (
    <>
      <TopBar title="My mood" />
      <div className="content">
        {loadError && (
          <div className="form-error page-error" role="alert">
            {loadError} <button className="btn btn-ghost btn-small" type="button" onClick={load}>Retry</button>
          </div>
        )}
        {success && <div className="success-panel" role="status">{success}</div>}
        <section className="mood-intro card">
          <div><span className="eyebrow">A private check-in</span><h2>How are you feeling <em>today?</em></h2><p>There is no right or wrong answer. Choose what feels closest right now.</p></div>
          <img src={`/assets/solace/moods/${MOOD_OPTIONS.find((option) => option.score === Number(score))?.asset || "mood-okay.svg"}`} alt="" aria-hidden="true" />
        </section>
        <div className="grid mood-layout">
          <div className="card mood-checkin-card">
            <form onSubmit={submitMood}>
              <div className={`mood-daily-status${dailyLimitReached ? " complete" : ""}`} role="status">
                <strong>{Math.min(todayCount, DAILY_MOOD_LOG_LIMIT)} / {DAILY_MOOD_LOG_LIMIT} check-ins today</strong>
                <span>{dailyLimitReached ? "You’re all set for today. Come back tomorrow for another gentle check-in (UTC)." : "You can record up to two check-ins each UTC day."}</span>
              </div>
              <fieldset className="mood-picker" disabled={dailyLimitReached}><legend>Choose your current mood</legend><div className="mood-option-grid">{MOOD_OPTIONS.map((option) => <button className={`mood-option${Number(score) === option.score ? " selected" : ""}`} type="button" key={option.score} aria-pressed={Number(score) === option.score} disabled={submitting || dailyLimitReached || !user?.patientId} onClick={() => setScore(option.score)}><img src={`/assets/solace/moods/${option.asset}`} alt="" aria-hidden="true" /><strong>{option.label}</strong><small>{option.note}</small></button>)}</div></fieldset>
              <div className="field mood-score-native"><label htmlFor="mood-score">Mood score: {score} / 10</label><input id="mood-score" type="number" min="1" max="10" step="1" value={score} disabled={submitting || dailyLimitReached || !user?.patientId} onChange={(event) => setScore(event.target.value)} /></div>
              <div className="field">
                <label htmlFor="mood-note">Journal note (optional) <span>· Private and secure</span></label>
                <textarea id="mood-note" value={note} disabled={submitting || dailyLimitReached || !user?.patientId} onChange={(event) => setNote(event.target.value)} placeholder="What is shaping your mood today?" />
              </div>
              {validationError && <div className="form-error" role="alert">{validationError}</div>}
              <button className="btn btn-primary" type="submit" disabled={submitting || dailyLimitReached || !user?.patientId}>{submitting ? "Saving…" : dailyLimitReached ? "Daily check-ins complete" : "Log mood"}</button>
            </form>
          </div>

          <div className="card mood-summary-card">
            <div className="card-title">Recent summary</div>
            {loading ? <p className="muted" role="status">Loading mood history…</p> : latest ? (
              <>
                <Tideline value={latest.mood_score} min={1} max={10} tone="mood" label={`${latest.mood_score} / 10`} />
                <div className="mood-summary-grid">
                  <div><strong>{recentAverage}</strong><span>Recent average</span></div>
                  <div><strong>{change === null ? "—" : `${change > 0 ? "+" : ""}${change}`}</strong><span>Latest change</span></div>
                </div>
                <p className="muted">Latest check-in: {new Date(latest.logged_at).toLocaleString()}</p>
              </>
            ) : (
              <div className="empty-state compact"><h3>No check-ins yet</h3><p>Your first entry will appear here.</p></div>
            )}
          </div>
        </div>

        {!loading && logs.length > 0 && <MoodTrend logs={logs} />}

        <div className="card" style={{ marginTop: 18 }}>
          <div className="card-title">Mood history</div>
          {loading ? <p className="muted" role="status">Loading entries…</p> : logs.length === 0 ? (
            <div className="empty-state compact"><h3>No mood history yet</h3><p>Log a score above whenever you are ready.</p></div>
          ) : (
            <table className="table">
              <thead><tr><th>When</th><th>Score</th><th>Your note</th></tr></thead>
              <tbody>{logs.map((log, index) => (
                <tr key={log.id ?? `${log.logged_at}-${index}`}><td>{new Date(log.logged_at).toLocaleString()}</td><td><strong>{log.mood_score} / 10</strong></td><td>{log.note || "—"}</td></tr>
              ))}</tbody>
            </table>
          )}
        </div>
      </div>
    </>
  );
}

function PageState({ title, message }) {
  return <><TopBar title={title} /><div className="content"><div className="card"><p className="muted" role="status">{message}</p></div></div></>;
}

function MoodTrend({ logs }) {
  const recent = logs.slice(-12);
  const width = 640;
  const height = 150;
  const padding = 20;
  const points = recent.map((log, index) => ({
    x: padding + (index / Math.max(1, recent.length - 1)) * (width - padding * 2),
    y: height - padding - ((log.mood_score - 1) / 9) * (height - padding * 2),
    log,
  }));
  const first = recent[0];
  const last = recent[recent.length - 1];
  const label = `Mood trend from ${first.mood_score} to ${last.mood_score} out of 10 across ${recent.length} check-ins`;
  return (
    <div className="card mood-trend-card" style={{ marginTop: 18 }}>
      <div className="card-title">Mood trend</div>
      <p className="muted">{label}</p>
      {recent.length === 1 ? <Tideline value={first.mood_score} min={1} max={10} tone="mood" label={`${first.mood_score} / 10`} /> : (
        <svg className="mood-trend" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label}>
          <title>{label}</title>
          {[1, 5, 10].map((gridScore) => {
            const y = height - padding - ((gridScore - 1) / 9) * (height - padding * 2);
            return <line key={gridScore} x1={padding} x2={width - padding} y1={y} y2={y} className="trend-gridline" />;
          })}
          <polyline points={points.map(({ x, y }) => `${x},${y}`).join(" ")} className="trend-line" />
          {points.map(({ x, y, log }, index) => <circle key={log.id ?? `${log.logged_at}-${index}`} cx={x} cy={y} r="5" className="trend-point" />)}
        </svg>
      )}
      <ChartAxisLabels
        first={new Date(first.logged_at).toLocaleDateString()}
        last={new Date(last.logged_at).toLocaleDateString()}
        plotStartPercent={padding / width * 100}
        plotEndPercent={(width - padding) / width * 100}
        single={recent.length === 1}
      />
    </div>
  );
}
