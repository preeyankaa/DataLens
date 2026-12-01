import { useState } from "react";
import { Link } from "react-router-dom";
import { AlertCircle, CheckCircle2, Database, Mail } from "lucide-react";
import { useAuth } from "../auth/AuthContext";
import "./AuthPages.css";

export default function ForgotPasswordPage() {
  const { forgotPassword } = useAuth();

  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");

    if (!/^\S+@\S+\.\S+$/.test(email.trim())) {
      setError("Please enter a valid e-mail address.");
      return;
    }

    setBusy(true);
    const result = await forgotPassword(email.trim());
    setBusy(false);

    if (result.ok) setMessage(result.data.message);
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
        <h1>Forgot your password?</h1>
        <p className="auth-sub">
          Enter your e-mail and we will send you a link to choose a new one.
        </p>

        {message ? (
          <>
            <div className="auth-success" role="status">
              <CheckCircle2 size={16} />
              {message}
            </div>
            {import.meta.env.DEV && (
              <p className="auth-hint">
                Development mode: with no e-mail server set up, the link is
                printed in the backend terminal.
              </p>
            )}
          </>
        ) : (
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

            {error && (
              <div className="auth-error" role="alert">
                <AlertCircle size={16} />
                {error}
              </div>
            )}

            <button className="auth-submit" type="submit" disabled={busy}>
              <Mail size={17} />
              {busy ? "Sending..." : "Send reset link"}
            </button>
          </form>
        )}

        <div className="auth-links">
          <Link to="/login">Back to log in</Link>
        </div>
      </div>
    </div>
  );
}
