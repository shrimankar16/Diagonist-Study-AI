// GapReport.jsx - Step 6, the main output: every topic sorted into Weak / Medium / Strong.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import TopicChat from "../components/TopicChat.jsx";
import { Button, Empty, ErrorNote, PageHeader, ProgressBar, Spinner, StatusBadge, TIER } from "../components/ui.jsx";

export default function GapReport() {
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");
  const [chatTopic, setChatTopic] = useState(null); // topic shown in the side panel

  useEffect(() => { api("/api/gap-report").then(setReport).catch((e) => setError(e.message)); }, []);

  if (error) return <ErrorNote error={error} />;
  if (!report) return <Spinner label="Loading your gap report..." />;

  return (
    <>
      <PageHeader title="Gap report">
        Your weakest topics come first. The diagnosis says what went wrong, based on the questions you missed.
      </PageHeader>

      {report.topics.length === 0 ? (
        <Empty>No topics yet. <Link to="/upload" className="text-accent underline">Upload and analyze your documents</Link>.</Empty>
      ) : (
        <>
          {/* Tier counts */}
          <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {["Weak", "Medium", "Strong", "Untested"].map((k) => (
              <div key={k} className={`rounded-lg border-l-4 bg-card p-4 ${TIER[k].border}`}>
                <p className={`font-serif text-3xl font-semibold ${TIER[k].text}`}>{report.summary[k] ?? 0}</p>
                <p className="text-sm text-muted">{k}</p>
              </div>
            ))}
          </div>

          {!report.has_results && (
            <p className="mb-4 rounded-md bg-medium-soft px-3 py-2 text-sm text-medium">
              You have not taken a quiz yet, so these tiers only reflect past-paper frequency.{" "}
              <Link to="/quiz" className="underline">Take the diagnostic quiz</Link>.
            </p>
          )}

          <ul className="space-y-3">
            {report.topics.map((t) => (
              <li key={t.topic_id} className={`rounded-lg border border-rule border-l-4 bg-card p-4 ${TIER[t.status].border}`}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h2 className="text-lg font-semibold">{t.topic}</h2>
                    {t.parent && t.parent !== t.topic && <p className="text-xs text-muted">{t.parent}</p>}
                  </div>
                  <div className="flex items-center gap-2">
                    <StatusBadge status={t.status} />
                    <Button variant="ghost" onClick={() => setChatTopic({ id: t.topic_id, name: t.topic })}>Explain</Button>
                  </div>
                </div>

                <div className="my-3 flex items-center gap-3">
                  <div className="flex-1"><ProgressBar pct={t.accuracy_pct} status={t.status} /></div>
                  <span className="w-28 text-right text-sm">
                    {t.accuracy_pct === null ? "not tested" : `${t.accuracy_pct}%`}
                    {t.previous_accuracy_pct !== null && t.accuracy_pct !== null && (
                      <span className={t.accuracy_pct >= t.previous_accuracy_pct ? " text-strong" : " text-weak"}>
                        {" "}({t.accuracy_pct >= t.previous_accuracy_pct ? "+" : ""}{(t.accuracy_pct - t.previous_accuracy_pct).toFixed(0)})
                      </span>
                    )}
                  </span>
                </div>

                <p className="text-sm">{t.reason}</p>
                <p className="mt-2 text-xs text-muted">
                  {t.exam_frequency} past-paper question{t.exam_frequency === 1 ? "" : "s"} - revision priority {t.priority_score}
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
      {chatTopic && <TopicChat topic={chatTopic} onClose={() => setChatTopic(null)} />}
    </>
  );
}
