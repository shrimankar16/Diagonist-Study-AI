// api.js - one small wrapper around fetch() for every backend call.
// It adds the login token, sends JSON or file uploads, and turns server
// errors into readable Error messages the UI can show.

const TOKEN_KEY = "study_token";

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));

/**
 * Call the API.
 * @param {string} path   e.g. "/api/gap-report"
 * @param {object} opts   { method, body (JSON object), form (FormData) }
 */
export async function api(path, { method = "GET", body, form } = {}) {
  const headers = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  let res;
  try {
    res = await fetch(path, { method, headers, body: form ?? (body !== undefined ? JSON.stringify(body) : undefined) });
  } catch {
    throw new Error("Cannot reach the server. Check that the backend is running.");
  }

  if (res.status === 401 && token && !path.includes("/auth/login")) {
    // Session expired: clear it and send the user to the login screen.
    setToken(null);
    window.location.assign("/login");
  }

  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data?.detail;
    // FastAPI validation errors arrive as a list of objects; show the first message.
    const msg = Array.isArray(detail) ? detail[0]?.msg : detail;
    throw new Error(msg || `Request failed (${res.status})`);
  }
  return data;
}
