import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  LayoutDashboard,
  Broom,
  Bot,
  ChartNoAxesCombined,
  Database,
  FolderOpen,
  LogOut,
} from "lucide-react";
import { useAuth } from "../auth/AuthContext";

import "./Workspace.css";
import "./WorkspaceExtras.css";

function WorkspaceLayout({ dataset }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/", { replace: true });
  };

  const navigation = [
    {
      name: "Overview",
      path: "/workspace",
      icon: LayoutDashboard,
      end: true,
    },
    {
      name: "Data Cleaning",
      path: "/workspace/cleaning",
      icon: Broom,
    },
    {
      name: "AI Questions",
      path: "/workspace/ai-questions",
      icon: Bot,
    },
    {
      name: "Charts",
      path: "/workspace/charts",
      icon: ChartNoAxesCombined,
    },
    {
      name: "My datasets",
      path: "/datasets",
      icon: FolderOpen,
    },
  ];

  const loadNotes = dataset.load_info?.notes || [];

  return (
    <div className="workspace">
      <aside className="workspace-sidebar">
        <Link to="/" className="workspace-brand" title="Back to home">
          <Database size={25} />
          <h2>DataLens</h2>
        </Link>

        <div className="sidebar-section">
          <p className="sidebar-label">WORKSPACE</p>

          <nav className="sidebar-nav">
            {navigation.map((item) => {
              const Icon = item.icon;

              return (
                <NavLink
                  key={item.name}
                  to={item.path}
                  end={item.end}
                  className={({ isActive }) =>
                    isActive ? "nav-item active" : "nav-item"
                  }
                >
                  <Icon size={19} />
                  <span>{item.name}</span>
                </NavLink>
              );
            })}
          </nav>
        </div>

        <div className="sidebar-footer">
          {user && (
            <div className="workspace-user">
              <strong>{user.is_guest ? "Demo account" : user.name}</strong>
              {user.is_guest && <small>Deleted after a day</small>}
              <button type="button" onClick={handleLogout}>
                <LogOut size={14} /> Log out
              </button>
            </div>
          )}
          <p>AI Data Quality & Analytics Copilot</p>
          <span>DataLens v1.0</span>
        </div>
      </aside>

      <main className="workspace-main">
        <header className="workspace-header">
          <div>
            <span className="header-label">CURRENT DATASET</span>
            <h3>{dataset.filename}</h3>

            {loadNotes.length > 0 && (
              <details className="workspace-load-notes">
                <summary>
                  {loadNotes.length} note{loadNotes.length > 1 ? "s" : ""} about
                  how this file was read
                </summary>
                <ul>
                  {loadNotes.map((note, index) => (
                    <li key={index}>{note}</li>
                  ))}
                </ul>
              </details>
            )}
          </div>

          <span className="dataset-status">Analysis complete</span>
        </header>

        <div className="workspace-content">
          <Outlet context={dataset} />
        </div>
      </main>
    </div>
  );
}

export default WorkspaceLayout;
