import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { API_URL, errorMessage } from "../api";

const AuthContext = createContext(null);

async function post(path, body) {
  try {
    const response = await fetch(`${API_URL}/api/v1/auth/${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });

    let data = {};
    try {
      data = await response.json();
    } catch {
      // empty body
    }

    if (!response.ok) {
      return { ok: false, error: errorMessage(data) };
    }

    return { ok: true, data };
  } catch {
    return {
      ok: false,
      error: "Could not reach the server. Is the backend running?",
    };
  }
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const response = await fetch(`${API_URL}/api/v1/auth/me`);

      if (response.ok) {
        const data = await response.json();
        setUser(data.user);
      } else {
        setUser(null);
      }
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // the backend says the session is over (expired, logged out elsewhere, password reset)
  useEffect(() => {
    const onUnauthorized = () => setUser(null);
    window.addEventListener("datalens:unauthorized", onUnauthorized);
    return () => window.removeEventListener("datalens:unauthorized", onUnauthorized);
  }, []);

  const login = useCallback(async (email, password) => {
    const result = await post("login", { email, password });
    if (result.ok) setUser(result.data.user);
    return result;
  }, []);

  const signup = useCallback(async (fields) => {
    const result = await post("signup", {
      name: fields.name,
      email: fields.email,
      password: fields.password,
      confirm_password: fields.confirmPassword,
    });
    if (result.ok) setUser(result.data.user);
    return result;
  }, []);

  const guest = useCallback(async () => {
    const result = await post("guest");
    if (result.ok) setUser(result.data.user);
    return result;
  }, []);

  const logout = useCallback(async () => {
    await post("logout");
    setUser(null);
  }, []);

  const forgotPassword = useCallback((email) => post("forgot-password", { email }), []);

  const resetPassword = useCallback(
    (token, password, confirmPassword) =>
      post("reset-password", {
        token,
        password,
        confirm_password: confirmPassword,
      }),
    []
  );

  const value = useMemo(
    () => ({
      user,
      loading,
      login,
      signup,
      guest,
      logout,
      forgotPassword,
      resetPassword,
      refresh,
    }),
    [user, loading, login, signup, guest, logout, forgotPassword, resetPassword, refresh]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error("useAuth must be used inside <AuthProvider>.");
  }

  return context;
}
