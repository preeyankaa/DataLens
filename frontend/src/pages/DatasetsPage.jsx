import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertCircle,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  FolderOpen,
  LogOut,
  Plus,
  RefreshCw,
  Trash2,
} from "lucide-react";
import { API_URL, errorMessage } from "../api";
import { useAuth } from "../auth/AuthContext";
import "./DatasetsPage.css";

const formatNumber = (value) =>
  Number(value ?? 0).toLocaleString("en-IN", { maximumFractionDigits: 0 });

const formatSize = (bytes) => {
  const value = Number(bytes || 0);
  if (value >= 1024 * 1024) return `${(value / (1024 * 1024)).toFixed(1)} MB`;
  if (value >= 1024) return `${Math.round(value / 1024)} KB`;
  return `${value} B`;
};

const formatDate = (iso) => {
  if (!iso) return "";
  return new Date(iso).toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
};

const scoreClass = (score) => {
  if (score === null || score === undefined) return "";
  if (score >= 90) return "good";
  if (score >= 70) return "fair";
  return "poor";
};

export default function DatasetsPage({ currentDatasetId, onOpen, onDeleted }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const [datasets, setDatasets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [openingId, setOpeningId] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const response = await fetch(`${API_URL}/api/v1/datasets`);
      const data = await response.json();

      if (!response.ok) throw new Error(errorMessage(data, "Could not load your datasets."));

      setDatasets(data.datasets || []);
    } catch (err) {
      setError(
        err.message === "Failed to fetch" ? "Could not reach the server." : err.message
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleOpen = async (id) => {
    setOpeningId(id);
    setError("");

    try {
      const response = await fetch(`${API_URL}/api/v1/datasets/${id}`);
      const data = await response.json();

      if (!response.ok) throw new Error(errorMessage(data, "Could not open this dataset."));

      onOpen(data);
    } catch (err) {
      setError(err.message);
      setOpeningId("");
    }
  };

  const handleDelete = async (dataset) => {
    const sure = window.confirm(
      `Delete "${dataset.filename}"? Its cleaning steps, saved charts and file will be removed.`
    );
    if (!sure) return;

    setError("");

    try {
      const response = await fetch(`${API_URL}/api/v1/datasets/${dataset.dataset_id}`, {
        method: "DELETE",
      });

      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(errorMessage(data, "Could not delete this dataset."));
      }

      setDatasets((current) => current.filter((d) => d.dataset_id !== dataset.dataset_id));
      onDeleted?.(dataset.dataset_id);
    } catch (err) {
      setError(err.message);
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate("/", { replace: true });
  };

  return (
    <div className="dsl-page">
      <header className="dsl-top">
        <Link to="/" className="dsl-brand">
          <span className="dsl-brand-icon">
            <Database size={20} />
          </span>
          DataLens
        </Link>

        <div className="dsl-user">
          <span>
            {user?.is_guest ? "Demo account" : user?.name}
            {user?.is_guest && <em> (deleted after a day)</em>}
          </span>
          {user?.is_guest && <Link to="/signup">Sign up to keep your work</Link>}
          <button type="button" onClick={handleLogout}>
            <LogOut size={14} /> Log out
          </button>
        </div>
      </header>

      <main className="dsl-main">
        <div className="dsl-heading">
          <div>
            <h1>My datasets</h1>
            <p>Everything you uploaded. Open one to continue where you stopped.</p>
          </div>

          <div className="dsl-actions">
            <button type="button" className="dsl-refresh" onClick={load} disabled={loading}>
              <RefreshCw size={15} className={loading ? "dsl-spin" : ""} /> Refresh
            </button>
            <button type="button" className="dsl-new" onClick={() => navigate("/#upload")}>
              <Plus size={16} /> New dataset
            </button>
          </div>
        </div>

        {error && (
          <div className="dsl-error" role="alert">
            <AlertCircle size={16} /> {error}
          </div>
        )}

        {loading && datasets.length === 0 && <p className="dsl-muted">Loading your datasets...</p>}

        {!loading && datasets.length === 0 && !error && (
          <div className="dsl-empty">
            <FolderOpen size={34} />
            <h2>No datasets yet</h2>
            <p>Upload a CSV or Excel file, or load the sample data to see how DataLens works.</p>
            <button type="button" className="dsl-new" onClick={() => navigate("/#upload")}>
              <Plus size={16} /> Upload your first dataset
            </button>
          </div>
        )}

        <div className="dsl-list">
          {datasets.map((dataset) => (
            <article
              key={dataset.dataset_id}
              className={`dsl-card ${dataset.dataset_id === currentDatasetId ? "current" : ""}`}
            >
              <div className="dsl-icon">
                <FileSpreadsheet size={22} />
              </div>

              <div className="dsl-info">
                <h3 title={dataset.filename}>{dataset.filename}</h3>
                <p>
                  {formatNumber(dataset.rows)} rows · {formatNumber(dataset.columns)} columns ·{" "}
                  {formatSize(dataset.size_bytes)}
                </p>
                <p className="dsl-date">Uploaded {formatDate(dataset.created_at)}</p>
              </div>

              <div className="dsl-badges">
                {dataset.quality_score !== null && dataset.quality_score !== undefined && (
                  <span className={`dsl-score ${scoreClass(dataset.quality_score)}`} title="Data quality score of the uploaded file">
                    Quality {Math.round(dataset.quality_score)}
                  </span>
                )}
                {dataset.cleaned ? (
                  <span className="dsl-cleaned">
                    <CheckCircle2 size={13} /> Cleaned
                  </span>
                ) : (
                  <span className="dsl-notcleaned">Not cleaned yet</span>
                )}
              </div>

              <div className="dsl-buttons">
                <button
                  type="button"
                  className="dsl-open"
                  onClick={() => handleOpen(dataset.dataset_id)}
                  disabled={openingId === dataset.dataset_id}
                >
                  {openingId === dataset.dataset_id ? "Opening..." : "Open"}
                </button>
                <button
                  type="button"
                  className="dsl-delete"
                  onClick={() => handleDelete(dataset)}
                  title="Delete this dataset"
                  aria-label={`Delete ${dataset.filename}`}
                >
                  <Trash2 size={16} />
                </button>
              </div>
            </article>
          ))}
        </div>
      </main>
    </div>
  );
}
