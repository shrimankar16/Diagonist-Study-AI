// Login.jsx - sign in, sign up, or one-click demo login.
import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import { Button, Card, ErrorNote } from "../components/ui.jsx";

export default function Login() {
  const { user, authenticate } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState("login"); // "login" | "register"
  const [form, setForm] = useState({ email: "student@demo.com", password: "demo123", name: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to="/upload" replace />;

  /** Submit the form to /api/auth/login or /api/auth/register. */
  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      await authenticate(mode, mode === "login" ? { email: form.email, password: form.password } : form);
      navigate("/upload");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const field = (key, label, type = "text") => (
    <label className="block text-sm font-medium">
      {label}
      <input type={type} value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })}
        className="mt-1 w-full rounded-md border border-rule px-3 py-2 font-normal" required={key !== "name"} />
    </label>
  );

  return (
    <div className="grid min-h-screen place-items-center px-4">
      <div className="w-full max-w-md">
        <h1 className="text-4xl font-semibold text-accent-dark">Study Doctor</h1>
        <p className="mb-6 mt-2 text-muted">Upload your course material. Get tested on it. Find out exactly what you do not know yet.</p>
        <Card>
          <form onSubmit={submit} className="space-y-4">
            {mode === "register" && field("name", "Your name")}
            {field("email", "Email", "email")}
            {field("password", "Password", "password")}
            <ErrorNote error={error} />
            <Button className="w-full" disabled={busy}>{busy ? "Please wait..." : mode === "login" ? "Log in" : "Create account"}</Button>
          </form>
          <div className="mt-4 flex justify-between text-sm">
            <button className="text-accent hover:underline" onClick={() => setMode(mode === "login" ? "register" : "login")}>
              {mode === "login" ? "Create an account" : "I already have an account"}
            </button>
            <span className="text-muted">Demo: student@demo.com / demo123</span>
          </div>
        </Card>
      </div>
    </div>
  );
}
