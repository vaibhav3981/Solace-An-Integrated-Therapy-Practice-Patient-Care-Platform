import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router";
import { useAuth } from "../auth/AuthContext.jsx";
import IntakeQuestionnaire, { emptyResponses } from "../components/IntakeQuestionnaire.jsx";
import { api } from "../lib/api.js";
import SolaceBrand from "../components/SolaceBrand.jsx";

const APPROACH_LABELS = {
  CBT: "Cognitive Behavioral Therapy (CBT)",
  PSYCHODYNAMIC: "Psychodynamic Therapy",
  DBT: "Dialectical Behavior Therapy (DBT)",
  HUMANISTIC: "Humanistic / Person-Centered Therapy",
  ACT: "Acceptance & Commitment Therapy (ACT)",
};

// account -> intake -> review -> (submitted)
export default function Register() {
  const { isAuthenticated, login } = useAuth();
  const navigate = useNavigate();
  const [stage, setStage] = useState("account");
  const [account, setAccount] = useState({ full_name: "", email: "", password: "" });
  const [responses, setResponses] = useState(emptyResponses());
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  if (isAuthenticated) return <Navigate to="/" replace />;

  function handleAccountSubmit(event) {
    event.preventDefault();
    setStage("intake");
  }

  async function handleIntakeComplete() {
    setLoading(true);
    setError("");
    try {
      const result = await api.previewIntake(responses);
      setPreview(result);
      setStage("review");
    } catch (previewError) {
      setError(previewError.message || "Unable to score your responses");
    } finally {
      setLoading(false);
    }
  }

  async function handleCreateAccount() {
    setLoading(true);
    setError("");
    try {
      await api.register({
        full_name: account.full_name.trim(),
        email: account.email.trim(),
        password: account.password,
        intake_responses: responses,
      });
      await login(account.email.trim(), account.password);
      navigate("/", { replace: true });
    } catch (submitError) {
      setError(submitError.message || "Unable to create your account");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-panel" aria-labelledby="register-title">
        <div className="login-brand"><SolaceBrand /></div>

        {stage === "account" && (
          <>
            <div className="login-heading">
              <span className="eyebrow">New patient sign-up</span>
              <h1 id="register-title">Create your account</h1>
              <p>
                First, your details. Next, a short set of standard screening questions --
                the same kind used in real clinical intake -- so we can suggest a
                compatible therapist and approach, rather than asking you to guess.
              </p>
            </div>
            <form onSubmit={handleAccountSubmit}>
              <div className="field">
                <label htmlFor="full_name">Full name</label>
                <input
                  id="full_name"
                  required
                  value={account.full_name}
                  onChange={(e) => setAccount({ ...account, full_name: e.target.value })}
                />
              </div>
              <div className="field">
                <label htmlFor="email">Email</label>
                <input
                  id="email"
                  type="email"
                  autoComplete="username"
                  required
                  value={account.email}
                  onChange={(e) => setAccount({ ...account, email: e.target.value })}
                />
              </div>
              <div className="field">
                <label htmlFor="password">Password</label>
                <input
                  id="password"
                  type="password"
                  autoComplete="new-password"
                  minLength={8}
                  required
                  value={account.password}
                  onChange={(e) => setAccount({ ...account, password: e.target.value })}
                />
              </div>
              <button className="btn btn-primary login-submit" type="submit">
                Continue to screening
              </button>
            </form>
            <p className="login-footnote">
              Already have an account? <Link to="/login">Sign in</Link>
            </p>
          </>
        )}

        {stage === "intake" && (
          <>
            <div className="login-heading">
              <span className="eyebrow">Step 2 of 3</span>
              <h1>A few quick questions</h1>
              <p>There are no right or wrong answers -- just answer as honestly as you can.</p>
            </div>
            <IntakeQuestionnaire
              responses={responses}
              onChange={setResponses}
              onComplete={handleIntakeComplete}
            />
            {error && (
              <div className="form-error" role="alert">
                {error}
              </div>
            )}
            {loading && <p className="login-footnote">Scoring your responses…</p>}
          </>
        )}

        {stage === "review" && preview && (
          <>
            <div className="login-heading">
              <span className="eyebrow">Step 3 of 3</span>
              <h1>Your intake summary</h1>
              <p>
                This is a starting point, not a diagnosis -- your care team reviews and can
                adjust this after your first session.
              </p>
            </div>

            <div className="card" style={{ marginBottom: 16 }}>
              <div className="card-title">Suggested focus area</div>
              <p style={{ fontSize: 18, fontFamily: "var(--font-display)", margin: "4px 0 12px" }}>
                {preview.suggested_diagnosis.replace("_", " / ")} &middot;{" "}
                {preview.suggested_severity.charAt(0) + preview.suggested_severity.slice(1).toLowerCase()}
              </p>
              {preview.suggested_approach && (
                <p style={{ color: "var(--ink-soft)", fontSize: 14 }}>
                  Recommended approach:{" "}
                  <strong>{APPROACH_LABELS[preview.suggested_approach] || preview.suggested_approach}</strong>
                </p>
              )}
              <p style={{ color: "var(--ink-soft)", fontSize: 13, marginTop: 10 }}>
                {preview.reasoning?.diagnosis_resolution?.decision}
              </p>
            </div>

            {error && (
              <div className="form-error" role="alert">
                {error}
              </div>
            )}

            <button
              className="btn btn-primary login-submit"
              type="button"
              disabled={loading}
              onClick={handleCreateAccount}
            >
              {loading ? "Creating account…" : "Confirm & create account"}
            </button>
            <button
              className="btn btn-ghost"
              type="button"
              style={{ marginTop: 10, width: "100%" }}
              onClick={() => setStage("intake")}
            >
              Back to questions
            </button>
          </>
        )}
      </section>
      <aside className="login-aside" aria-hidden="true">
        <div className="login-aside-copy">
          <span>Care, with boundaries</span>
          <h2>
            Getting started
            <br />
            takes a few minutes.
          </h2>
          <p>
            We'll use your answers to suggest a compatible therapist and approach. A
            clinician always reviews it before your first session.
          </p>
        </div>
        <img className="login-mascot" src="/assets/solace/mascots/mascot-insight.svg" alt="" />
      </aside>
    </main>
  );
}
