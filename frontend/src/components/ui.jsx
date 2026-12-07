// ui.jsx - small shared building blocks so every page looks consistent.

/** Standard button. variant: "primary" | "ghost" | "danger". */
export function Button({ variant = "primary", className = "", ...props }) {
  const styles = {
    primary: "bg-accent text-white hover:bg-accent-dark disabled:bg-muted/40",
    ghost: "border border-rule bg-card text-ink hover:border-accent hover:text-accent disabled:opacity-50",
    danger: "border border-weak/40 text-weak hover:bg-weak-soft disabled:opacity-50",
  };
  return (
    <button
      className={`rounded-md px-4 py-2 text-sm font-medium transition-colors disabled:cursor-not-allowed ${styles[variant]} ${className}`}
      {...props}
    />
  );
}

/** White panel with a thin rule border. */
export function Card({ className = "", children }) {
  return <section className={`rounded-lg border border-rule bg-card p-5 ${className}`}>{children}</section>;
}

/** Page title block used at the top of every screen. */
export function PageHeader({ title, children }) {
  return (
    <header className="mb-6">
      <h1 className="text-3xl font-semibold">{title}</h1>
      {children && <p className="mt-1 max-w-prose text-muted">{children}</p>}
    </header>
  );
}

/** Colour map for the three triage tiers (plus untested). */
export const TIER = {
  Weak: { text: "text-weak", soft: "bg-weak-soft", bar: "bg-weak", border: "border-weak" },
  Medium: { text: "text-medium", soft: "bg-medium-soft", bar: "bg-medium", border: "border-medium" },
  Strong: { text: "text-strong", soft: "bg-strong-soft", bar: "bg-strong", border: "border-strong" },
  Untested: { text: "text-muted", soft: "bg-paper", bar: "bg-muted", border: "border-rule" },
};

/** Pill showing Weak / Medium / Strong / Untested. */
export function StatusBadge({ status }) {
  const t = TIER[status] || TIER.Untested;
  return <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${t.soft} ${t.text}`}>{status}</span>;
}

/** Horizontal accuracy bar. `pct` may be null for untested topics. */
export function ProgressBar({ pct, status }) {
  const t = TIER[status] || TIER.Untested;
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-paper" role="progressbar" aria-valuenow={pct ?? 0} aria-valuemin={0} aria-valuemax={100}>
      <div className={`h-full ${t.bar}`} style={{ width: `${pct ?? 0}%` }} />
    </div>
  );
}

/** Citation badge shown on every quiz question. */
export function SourceBadge({ children }) {
  return <span className="inline-flex items-center rounded bg-accent-soft px-2 py-0.5 text-xs font-medium text-accent-dark">Source: {children}</span>;
}

/** Spinner with a label, shown while the server works. */
export function Spinner({ label = "Working..." }) {
  return (
    <div className="flex items-center gap-3 py-6 text-muted" role="status">
      <span className="h-5 w-5 animate-spin rounded-full border-2 border-rule border-t-accent" />
      {label}
    </div>
  );
}

/** Red error message. Says what happened; renders nothing when there is no error. */
export function ErrorNote({ error }) {
  if (!error) return null;
  return <p className="my-3 rounded-md border border-weak/30 bg-weak-soft px-3 py-2 text-sm text-weak" role="alert">{error}</p>;
}

/** Friendly empty state with a call to action. */
export function Empty({ children }) {
  return <div className="rounded-lg border border-dashed border-rule p-8 text-center text-muted">{children}</div>;
}
