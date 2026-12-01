import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import "../pages/AuthPages.css";

/* The thin strip at the top of the home page: log in / sign up, or the account. */
export default function AuthBar() {
  const { user, loading, logout } = useAuth();
  const navigate = useNavigate();

  if (loading) return <div className="authbar" aria-hidden="true">&nbsp;</div>;

  const handleLogout = async () => {
    await logout();
    navigate("/", { replace: true });
  };

  if (!user) {
    return (
      <div className="authbar">
        <Link to="/login">Log in</Link>
        <Link to="/signup">Sign up</Link>
      </div>
    );
  }

  return (
    <div className="authbar">
      {user.is_guest ? (
        <>
          <span className="authbar-pill">Demo account</span>
          <Link to="/signup">Sign up to keep your work</Link>
        </>
      ) : (
        <span>Hi, {user.name}</span>
      )}
      <Link to="/datasets">My datasets</Link>
      <button type="button" onClick={handleLogout}>
        Log out
      </button>
    </div>
  );
}
