import { useRef, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { AlertCircle, Database, Eye, EyeOff, LogIn, Sparkles } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import "./AuthPages.css";

export default function LoginPage() {
  const { user, loading, login, guest } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const destination = location.state?.from || "/datasets";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const startedHere = useRef(false);

  // already logged in when the page opened: skip it. A login done on this page navigates by itself.
  if (!loading && user && !startedHere.current) return <Navigate to={destination} replace />;

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");

    if (!email.trim() || !password) {
      setError("Please enter your e-mail and password.");
      return;
    }

    setBusy(true);
    startedHere.current = true;
    const result = await login(email.trim(), password);
    setBusy(false);

    if (result.ok) navigate(destination, { replace: true });
    else {
      startedHere.current = false;
      setError(result.error);
    }
  };

  const handleGuest = async () => {
    setError("");
    setBusy(true);
    startedHere.current = true;
    const result = await guest();
    setBusy(false);

    if (result.ok) navigate("/#upload", { replace: true });
    else {
      startedHere.current = false;
      setError(result.error);
    }
  };

  return (
    <div className="auth-page">
      <Link to="/" className="auth-brand">
        <span className="auth-brand-icon">
          <Database size={20} />
        </span>
        DataLens
      </Link>

      <div className="auth-card">
        <h1>Welcome back</h1>
        <p className="auth-sub">Log in to see your datasets and reports.</p>

        <form className="auth-form" onSubmit={handleSubmit} noValidate>
          <label className="auth-field">
            <span>E-mail</span>
            <div className="auth-input">
              <input
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                autoFocus
              />
            </div>
          </label>

          <label className="auth-field">
            <span>Password</span>
            <div className="auth-input has-toggle">
              <input
                type={showPassword ? "text" : "password"}
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Your password"
              />
              <button
                type="button"
                className="auth-toggle"
                onClick={() => setShowPassword((value) => !value)}
                aria-label={showPassword ? "Hide password" : "Show password"}
              >
                {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
              </button>
            </div>
          </label>

          {error && (
            <div className="auth-error" role="alert">
              <AlertCircle size={16} />
              {error}
            </div>
          )}

          <button className="auth-submit" type="submit" disabled={busy}>
            <LogIn size={17} />
            {busy ? "Logging in..." : "Log in"}
          </button>
        </form>

        <div className="auth-links">
          <Link to="/forgot-password">Forgot password?</Link>
          <Link to="/signup">Create an account</Link>
        </div>

        <div className="auth-divider">or</div>

        <button type="button" className="auth-secondary" onClick={handleGuest} disabled={busy}>
          <Sparkles size={16} />
          Try the demo without signing up
        </button>
        <p className="auth-hint">
          The demo account is temporary and is deleted after a day.
        </p>
      </div>
    </div>
  );
}
