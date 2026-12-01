import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  AlertCircle,
  CheckCircle2,
  Database,
  Eye,
  EyeOff,
  KeyRound,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import "./AuthPages.css";

export default function ResetPasswordPage() {
  const { resetPassword } = useAuth();
  const [params] = useSearchParams();
  const token = params.get("token") || "";

  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");

    if (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) {
      setError("Please choose a password with at least 8 characters, a letter and a number.");
      return;
    }
    if (password !== confirmPassword) {
      setError("The two passwords do not match.");
      return;
    }

    setBusy(true);
    const result = await resetPassword(token, password, confirmPassword);
    setBusy(false);

    if (result.ok) setDone(result.data.message);
    else setError(result.error);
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
        <h1>Choose a new password</h1>

        {!token ? (
          <>
            <div className="auth-error" role="alert">
              <AlertCircle size={16} />
              This link is incomplete. Please open the link from your e-mail again.
            </div>
            <div className="auth-links">
              <Link to="/forgot-password">Ask for a new link</Link>
            </div>
          </>
        ) : done ? (
          <>
            <div className="auth-success" role="status">
              <CheckCircle2 size={16} />
              {done}
            </div>
            <div className="auth-links">
              <Link to="/login">Go to log in</Link>
            </div>
          </>
        ) : (
          <>
            <p className="auth-sub">Use at least 8 characters with a letter and a number.</p>

            <form className="auth-form" onSubmit={handleSubmit} noValidate>
              <label className="auth-field">
                <span>New password</span>
                <div className="auth-input has-toggle">
                  <input
                    type={showPassword ? "text" : "password"}
                    autoComplete="new-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoFocus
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
                <span>Confirm new password</span>
                <div className="auth-input">
                  <input
                    type={showPassword ? "text" : "password"}
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                  />
                </div>
              </label>

              {error && (
                <div className="auth-error" role="alert">
                  <AlertCircle size={16} />
                  {error}
                </div>
              )}

              <button className="auth-submit" type="submit" disabled={busy}>
                <KeyRound size={17} />
                {busy ? "Saving..." : "Change password"}
              </button>
            </form>

            <div className="auth-links">
              <Link to="/forgot-password">Ask for a new link</Link>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
