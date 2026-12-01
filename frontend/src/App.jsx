import { useCallback, useEffect, useState } from "react";
import {
  BrowserRouter,
  Routes,
  Route,
  Navigate,
  useLocation,
  useNavigate,
} from "react-router-dom";

import Navbar from "./components/Navbar";
import Hero from "./components/Hero";
import UploadSection from "./components/UploadSection";
import AuthBar from "./components/AuthBar";

import {
  FeaturesSection,
  WorkflowSection,
  BottomCTA,
  Footer,
} from "./components/ContentSections";

import WorkspaceLayout from "./components/WorkspaceLayout";

import OverviewPage from "./pages/OverviewPage";
import CleaningPage from "./pages/CleaningPage";
import AIQuestionsPage from "./pages/AIQuestionsPage";
import ChartsPage from "./pages/ChartsPage";
import LoginPage from "./pages/LoginPage";
import SignupPage from "./pages/SignupPage";
import ForgotPasswordPage from "./pages/ForgotPasswordPage";
import ResetPasswordPage from "./pages/ResetPasswordPage";
import DatasetsPage from "./pages/DatasetsPage";

import { AuthProvider, useAuth } from "./auth/AuthContext";
import { API_URL, installAuthFetch } from "./api";

import "./App.css";

// every request to the backend carries the login cookie from now on
installAuthFetch();

const LAST_DATASET_KEY = "datalens:lastDataset";

function LandingPage({ onUploadSuccess }) {
  const location = useLocation();

  // links such as /#upload scroll to that section
  useEffect(() => {
    if (!location.hash) return;
    const target = document.querySelector(location.hash);
    if (target) setTimeout(() => target.scrollIntoView({ behavior: "smooth" }), 80);
  }, [location.hash]);

  return (
    <div className="app">
      <AuthBar />
      <Navbar />

      <main>
        <Hero />
        <UploadSection onUploadSuccess={onUploadSuccess} />
        <FeaturesSection />
        <WorkflowSection />
        <BottomCTA />
      </main>

      <Footer />
    </div>
  );
}

function RequireAuth({ children }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) return <div className="app-loading">Loading...</div>;

  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return children;
}

/* /workspace after a page refresh: reopen the dataset the user was working on. */
function WorkspaceEntry({ dataset, setDataset }) {
  const [state, setState] = useState(dataset ? "ready" : "checking");

  useEffect(() => {
    if (dataset) {
      setState("ready");
      return undefined;
    }

    const id = localStorage.getItem(LAST_DATASET_KEY);

    if (!id) {
      setState("none");
      return undefined;
    }

    let alive = true;

    fetch(`${API_URL}/api/v1/datasets/${id}`)
      .then((response) => (response.ok ? response.json() : null))
      .then((data) => {
        if (!alive) return;

        if (data) {
          setDataset(data);
          setState("ready");
        } else {
          localStorage.removeItem(LAST_DATASET_KEY);
          setState("none");
        }
      })
      .catch(() => alive && setState("none"));

    return () => {
      alive = false;
    };
  }, [dataset, setDataset]);

  if (dataset) return <WorkspaceLayout dataset={dataset} />;
  if (state === "none") return <Navigate to="/datasets" replace />;

  return <div className="app-loading">Opening your dataset...</div>;
}

function AppContent() {
  const { user, loading } = useAuth();
  const navigate = useNavigate();
  const [dataset, setDatasetState] = useState(null);

  const setDataset = useCallback((data) => {
    setDatasetState(data);
    if (data?.dataset_id) localStorage.setItem(LAST_DATASET_KEY, data.dataset_id);
  }, []);

  // nobody is logged in any more: forget the dataset that was open
  useEffect(() => {
    if (!loading && !user) {
      setDatasetState(null);
      localStorage.removeItem(LAST_DATASET_KEY);
    }
  }, [user, loading]);

  const handleUploadSuccess = (data) => {
    setDataset(data);
    navigate("/workspace");
  };

  const handleOpenDataset = (data) => {
    setDataset(data);
    navigate("/workspace");
  };

  const handleDeleted = (id) => {
    if (dataset?.dataset_id === id) {
      setDatasetState(null);
      localStorage.removeItem(LAST_DATASET_KEY);
    }
  };

  return (
    <Routes>
      <Route path="/" element={<LandingPage onUploadSuccess={handleUploadSuccess} />} />

      <Route path="/login" element={<LoginPage />} />
      <Route path="/signup" element={<SignupPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />

      <Route
        path="/datasets"
        element={
          <RequireAuth>
            <DatasetsPage
              currentDatasetId={dataset?.dataset_id}
              onOpen={handleOpenDataset}
              onDeleted={handleDeleted}
            />
          </RequireAuth>
        }
      />

      <Route
        path="/workspace"
        element={
          <RequireAuth>
            <WorkspaceEntry dataset={dataset} setDataset={setDataset} />
          </RequireAuth>
        }
      >
        <Route index element={<OverviewPage />} />
        <Route path="cleaning" element={<CleaningPage />} />
        <Route path="ai-questions" element={<AIQuestionsPage dataset={dataset} />} />
        <Route path="charts" element={<ChartsPage />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppContent />
      </AuthProvider>
    </BrowserRouter>
  );
}

export default App;
