import { useRef, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  Check,
  Circle,
  Database,
  Eye,
  EyeOff,
  Sparkles,
  UserPlus,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import "./AuthPages.css";

export default function SignupPage() {
  const { user, loading, signup, guest } = useAuth();
  const navigate = useNavigate();

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const startedHere = useRef(false);

  // already logged in when the page opened: skip it. A signup done on this page navigates by itself.
  if (!loading && user && !startedHere.current) return <Navigate to="/datasets" replace />;

  const checks = [
    { ok: password.length >= 8, text: "At least 8 characters" },
    { ok: /[A-Za-z]/.test(password) && /\d/.test(password), text: "A letter and a number" },
    { ok: password.length > 0 && password === confirmPassword, text: "Both passwords match" },
  ];

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");

    if (!name.trim()) return setError("Please enter your name.");
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) return setError("Please enter a valid e-mail address.");
    if (!checks[0].ok || !checks[1].ok) {
      return setError("Please choose a password with at least 8 characters, a letter and a number.");
    }
    if (password !== confirmPassword) return setError("The two passwords do not match.");

    setBusy(true);
    startedHere.current = true;
    const result = await signup({ name: name.trim(), email: email.trim(), password, confirmPassword });
    setBusy(false);

    if (result.ok) navigate("/#upload", { replace: true });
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
        <h1>Create your account</h1>
        <p className="auth-sub">
          Save your datasets, cleaning steps and reports, and come back to them any time.
        </p>

        <form className="auth-form" onSubmit={handleSubmit} noValidate>
          <label className="auth-field">
            <span>Name</span>
            <div className="auth-input">
              <input
                type="text"
                autoComplete="name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Your name"
                maxLength={80}
                autoFocus
              />
            </div>
          </label>

          <label className="auth-field">
            <span>E-mail</span>
            <div className="auth-input">
              <input
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
              />
            </div>
          </label>

          <label className="auth-field">
            <span>Password</span>
            <div className="auth-input has-toggle">
              <input
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Choose a password"
              />
              <button
                type="button"
                className="auth-toggle"
                onClick={() => setShowPassword((value) => !value)}
                aria-label={showPassword ? "Hide passwords" : "Show passwords"}
              >
                {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
              </button>
            </div>
          </label>

          <label className="auth-field">
            <span>Confirm password</span>
            <div className="auth-input">
              <input
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Type the password again"
              />
            </div>
          </label>

          <ul className="auth-checks">
            {checks.map((item) => (
              <li key={item.text} className={item.ok ? "ok" : ""}>
                {item.ok ? <Check size={14} /> : <Circle size={14} />}
                {item.text}
              </li>
            ))}
          </ul>

          {error && (
            <div className="auth-error" role="alert">
              <AlertCircle size={16} />
              {error}
            </div>
          )}

          <button className="auth-submit" type="submit" disabled={busy}>
            <UserPlus size={17} />
            {busy ? "Creating account..." : "Create account"}
          </button>
        </form>

        <div className="auth-links">
          <span>
            Already have an account? <Link className="auth-inline-link" to="/login">Log in</Link>
          </span>
        </div>

        <div className="auth-divider">or</div>

        <button type="button" className="auth-secondary" onClick={handleGuest} disabled={busy}>
          <Sparkles size={16} />
          Try the demo without signing up
        </button>
      </div>
    </div>
  );
}
