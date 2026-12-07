// RevisionPlan.jsx - Step 7: a day-by-day schedule built from time left and topic priority.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import TopicChat from "../components/TopicChat.jsx";
import { Button, Card, Empty, ErrorNote, PageHeader, Spinner, StatusBadge } from "../components/ui.jsx";

export default function RevisionPlan() {
  const [plan, setPlan] = useState(null);
  const [form, setForm] = useState({ days_left: 5, hours_per_day: 2 });
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");
  const [chatTopic, setChatTopic] = useState(null);

  // Show the saved plan (if any) and prefill the form with its settings.
  useEffect(() => {
    api("/api/plan").then((p) => {
      if (p) { setPlan(p); setForm({ days_left: p.days_left, hours_per_day: p.hours_per_day }); }
    }).catch((e) => setError(e.message)).finally(() => setLoaded(true));
  }, []);

  /** Generate a fresh plan for the entered time budget. */
  async function generate(e) {
    e.preventDefault();
    setError(""); setBusy(true);
    try { setPlan(await api("/api/plan", { method: "POST", body: { days_left: +form.days_left, hours_per_day: +form.hours_per_day } })); }
    catch (err) { setError(err.message); } finally { setBusy(false); }
  }

  const num = (key, label, step, max) => (
    <label className="text-sm font-medium">{label}
      <input type="number" min={step} max={max} step={step} value={form[key]} onChange={(e) => setForm({ ...form, [key]: e.target.value })}
        className="ml-2 w-24 rounded-md border border-rule px-2 py-1 font-normal" required />
    </label>
  );

  return (
    <>
      <PageHeader title="Revision plan">
        Time goes first to weak topics that appear often in past papers. After each quiz the plan rebuilds itself,
        so topics you have mastered drop out.
      </PageHeader>

      <Card>
        <form onSubmit={generate} className="flex flex-wrap items-center gap-5">
          {num("days_left", "Days left", 1, 120)}
          {num("hours_per_day", "Hours per day", 0.5, 16)}
          <Button disabled={busy}>{plan ? "Rebuild plan" : "Create plan"}</Button>
        </form>
      </Card>

      <ErrorNote error={error} />
      {busy && <Spinner label="Building your schedule..." />}
      {!plan && loaded && !busy && <div className="mt-4"><Empty>No plan yet. Enter your time and create one. For a useful plan, <Link to="/quiz" className="text-accent underline">take a quiz</Link> first.</Empty></div>}

      {plan && !busy && (
        <>
          {plan.trigger === "auto_after_quiz" && <p className="mt-4 rounded-md bg-accent-soft px-3 py-2 text-sm text-accent-dark">Updated automatically after your latest quiz.</p>}
          {plan.message && <p className="mt-4 rounded-md bg-strong-soft px-3 py-2 text-sm text-strong">{plan.message}</p>}
          {plan.advice && <p className="mt-4 text-sm text-muted">{plan.advice}</p>}

          <div className="mt-5 grid gap-4 md:grid-cols-2">
            {plan.days.map((d) => (
              <Card key={d.day}>
                <div className="mb-3 flex items-baseline justify-between">
                  <h2 className="text-xl font-semibold">Day {d.day}</h2>
                  <span className="text-sm text-muted">{d.total_minutes} min</span>
                </div>
                <ul className="space-y-4">
                  {d.sessions.map((s, i) => (
                    <li key={i} className="border-t border-rule pt-3 first:border-0 first:pt-0">
                      <div className="flex items-center justify-between gap-2">
                        <p className="font-medium">{s.topic}</p>
                        <StatusBadge status={s.status} />
                      </div>
                      <p className="text-xs text-muted">{s.minutes} min - {s.focus}</p>
                      <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">{s.tasks.map((t, j) => <li key={j}>{t}</li>)}</ul>
                      {s.read_from.length > 0 && <p className="mt-2 text-xs text-muted">Read: {s.read_from.join("; ")}</p>}
                      <button className="mt-1 text-xs text-accent hover:underline" onClick={() => setChatTopic({ id: s.topic_id, name: s.topic })}>Explain this topic</button>
                    </li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>

          {(plan.mastered.length > 0 || plan.not_scheduled.length > 0) && (
            <div className="mt-5 space-y-1 text-sm text-muted">
              {plan.mastered.length > 0 && <p>Mastered and removed from the plan: {plan.mastered.join(", ")}.</p>}
              {plan.not_scheduled.length > 0 && <p>No time left for: {plan.not_scheduled.join(", ")}. Add more days or hours to include them.</p>}
            </div>
          )}
        </>
      )}
      {chatTopic && <TopicChat topic={chatTopic} onClose={() => setChatTopic(null)} />}
    </>
  );
}
