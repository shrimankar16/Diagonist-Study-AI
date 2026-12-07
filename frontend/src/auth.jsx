// auth.jsx - React context that remembers who is logged in.
import { createContext, useContext, useEffect, useState } from "react";
import { api, getToken, setToken } from "./api.js";

const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(!!getToken()); // only wait if a token exists

  // On first load, ask the server who the saved token belongs to.
  useEffect(() => {
    if (!getToken()) return;
    api("/api/auth/me")
      .then(setUser)
      .catch(() => setToken(null))
      .finally(() => setLoading(false));
  }, []);

  /** Log in (mode "login") or create an account (mode "register"). */
  async function authenticate(mode, payload) {
    const data = await api(`/api/auth/${mode}`, { method: "POST", body: payload });
    setToken(data.token);
    setUser(data.user);
  }

  /** Revoke the token on the server and clear local state. */
  async function logout() {
    try { await api("/api/auth/logout", { method: "POST" }); } catch { /* already invalid */ }
    setToken(null);
    setUser(null);
  }

  return <AuthContext.Provider value={{ user, loading, authenticate, logout }}>{children}</AuthContext.Provider>;
}
