import { useState } from "react";
import { Navigate, useLocation, useNavigate, Link } from "react-router";
import { useAuth } from "../auth/AuthContext.jsx";
import SolaceBrand from "../components/SolaceBrand.jsx";

export default function Login() {
  const { isAuthenticated, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  if (isAuthenticated) return <Navigate to="/" replace />;

  async function handleSubmit(event) {
    event.preventDefault();
    setSubmitting(true);
    setError("");
    try {
      await login(email.trim(), password);
      navigate(location.state?.from || "/", { replace: true });
    } catch (loginError) {
      setError(loginError.message || "Unable to sign in");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-panel" aria-labelledby="login-title">
        <div className="login-brand"><SolaceBrand /></div>
        <div className="login-heading">
          <span className="eyebrow">Your private care space</span>
          <h1 id="login-title">Welcome back.</h1>
          <p>Take a breath. Your next step is waiting when you’re ready.</p>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="email">Email</label>
            <input
              id="email"
              type="email"
              autoComplete="username"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="password">Password</label>
            <input
              id="password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </div>
          {error && <div className="form-error" role="alert">{error}</div>}
          <button className="btn btn-primary login-submit" type="submit" disabled={submitting}>
            {submitting ? "Signing in…" : "Sign in"}
          </button>
        </form>

        <p className="login-footnote">
          Clinical access is role-scoped. Patients cannot access private session notes.
        </p>
        <p className="login-footnote">
  New patient? <Link to="/register">Create an account</Link>
</p>
      </section>
      <aside className="login-aside" aria-hidden="true">
        <div className="login-aside-copy">
          <span>Mind. Balance. Thrive.</span>
          <h2>A calmer place<br />to keep moving.</h2>
          <p>A calmer space to understand progress, stay connected to care, and take the next step at your own pace.</p>
        </div>
        <img className="login-mascot" src="/assets/solace/mascots/mascot-calm.svg" alt="" />
      </aside>
    </main>
  );
}
