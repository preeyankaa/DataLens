/*
  src/api.js

  One place for the backend address and for sending the login cookie.

  The page and the API must share the same host name (localhost with localhost,
  or 127.0.0.1 with 127.0.0.1), otherwise the browser will not send the login
  cookie. The address is built from the page's own host name for that reason.
  For a deployed site set VITE_API_URL (for example https://api.example.com).
*/

const LEGACY_ORIGINS = ["http://127.0.0.1:8000", "http://localhost:8000"];

function defaultApiUrl() {
  const fromEnv = import.meta.env?.VITE_API_URL;
  if (fromEnv) return String(fromEnv).replace(/\/$/, "");

  if (typeof window !== "undefined") {
    return `${window.location.protocol}//${window.location.hostname}:8000`;
  }
  return "http://localhost:8000";
}

export const API_URL = defaultApiUrl();

let installed = false;

/*
  Makes every request to the backend carry the login cookie, and tells the app
  when the session has ended (a 401 outside the login pages). Components keep
  using plain fetch(); this wrapper is installed once in App.jsx.
*/
export function installAuthFetch() {
  if (installed || typeof window === "undefined") return;
  installed = true;

  const original = window.fetch.bind(window);

  window.fetch = async (input, init = {}) => {
    const isString = typeof input === "string";
    const url = isString ? input : input instanceof URL ? input.href : input?.url || "";

    const legacy = LEGACY_ORIGINS.find((origin) => url.startsWith(origin));
    const isApi = Boolean(legacy) || url.startsWith(API_URL);

    if (!isApi) return original(input, init);

    const target = legacy ? API_URL + url.slice(legacy.length) : url;
    const response = await original(isString || legacy ? target : input, {
      ...init,
      credentials: "include",
    });

    if (response.status === 401 && !target.includes("/api/v1/auth/")) {
      window.dispatchEvent(new Event("datalens:unauthorized"));
    }

    return response;
  };
}

/* Readable text from an error response of the backend. */
export function errorMessage(data, fallback = "Something went wrong.") {
  if (!data) return fallback;

  if (typeof data.detail === "string") return data.detail;

  if (Array.isArray(data.detail) && data.detail.length > 0) {
    return data.detail
      .map((item) => String(item.msg || "").replace(/^Value error, /, ""))
      .filter(Boolean)
      .join(" ") || fallback;
  }

  return fallback;
}
