// Quiz.jsx - Step 5 in the UI: pick topics, answer cited questions, read the feedback.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import { Button, Card, Empty, ErrorNote, PageHeader, SourceBadge, Spinner } from "../components/ui.jsx";

export default function Quiz() {
  const [leaves, setLeaves] = useState([]);       // all quizzable topics
  const [picked, setPicked] = useState(new Set()); // chosen topic ids (empty = auto-pick)
  const [perTopic, setPerTopic] = useState(2);
  const [attempt, setAttempt] = useState(null);   // current quiz (null = setup screen)
  const [answers, setAnswers] = useState({});     // question_id -> answer text
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  // Load topics once. Only "leaf" topics can be quizzed.
  useEffect(() => {
    api("/api/topics").then((tree) => {
      setLeaves(tree.flatMap((t) => (t.subtopics.length ? t.subtopics : [t])));
    }).catch((e) => setError(e.message));
  }, []);

  const toggle = (id) => setPicked((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });

  /** Ask the server to generate a new quiz for the chosen topics. */
  async function start() {
    setError(""); setBusy("Finding source passages and writing questions...");
    try {
      const res = await api("/api/quiz/generate", {
        method: "POST", body: { topic_ids: picked.size ? [...picked] : null, questions_per_topic: perTopic },
      });
      setAnswers({}); setAttempt(res);
    } catch (e) { setError(e.message); } finally { setBusy(""); }
  }

  /** Send every answer for grading. */
  async function submit() {
    setError(""); setBusy("Grading your answers...");
    try {
      const body = { answers: attempt.questions.map((q) => ({ question_id: q.id, answer: answers[q.id] || "" })) };
      setAttempt(await api(`/api/quiz/${attempt.attempt_id}/submit`, { method: "POST", body }));
    } catch (e) { setError(e.message); } finally { setBusy(""); }
  }

  const done = attempt?.status === "submitted";

  return (
    <>
      <PageHeader title="Diagnostic quiz">
        Every question comes from your own notes and shows its source. Answer from memory, then check the explanations.
      </PageHeader>
      <ErrorNote error={error} />
      {busy && <Spinner label={busy} />}

      {!attempt && !busy && (
        <Card>
          {leaves.length === 0 ? (
            <Empty>No topics yet. <Link to="/upload" className="text-accent underline">Upload a syllabus and analyze it</Link> first.</Empty>
          ) : (
            <>
              <h2 className="mb-1 text-lg font-semibold">Choose topics</h2>
              <p className="mb-3 text-sm text-muted">Leave all unchecked to test the topics most common in past papers.</p>
              <div className="grid gap-2 sm:grid-cols-2">
                {leaves.map((t) => (
                  <label key={t.id} className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={picked.has(t.id)} onChange={() => toggle(t.id)} /> {t.name}
                  </label>
                ))}
              </div>
              <div className="mt-4 flex flex-wrap items-center gap-4">
                <label className="text-sm">Questions per topic{" "}
                  <select value={perTopic} onChange={(e) => setPerTopic(+e.target.value)} className="rounded-md border border-rule px-2 py-1">
                    {[1, 2, 3].map((n) => <option key={n}>{n}</option>)}
                  </select>
                </label>
                <Button onClick={start}>Start quiz</Button>
                <button className="text-sm text-accent hover:underline" onClick={() => setPicked(new Set(leaves.map((l) => l.id)))}>Select all</button>
              </div>
            </>
          )}
        </Card>
      )}

      {attempt && !busy && (
        <>
          {attempt.skipped_topics?.length > 0 && (
            <p className="mb-3 rounded-md bg-medium-soft px-3 py-2 text-sm text-medium">
              Skipped (your study material does not cover them): {attempt.skipped_topics.join(", ")}
            </p>
          )}
          {done && (
            <Card className="mb-4">
              <p className="text-sm text-muted">Your score</p>
              <p className="font-serif text-4xl font-semibold">{attempt.score_pct}%</p>
              {attempt.plan_updated && <p className="mt-1 text-sm text-accent-dark">Your revision plan was updated with this result.</p>}
              <div className="mt-3 flex gap-3">
                <Link to="/gap-report"><Button>See gap report</Button></Link>
                <Button variant="ghost" onClick={() => setAttempt(null)}>Take another quiz</Button>
              </div>
            </Card>
          )}

          <ol className="space-y-4">
            {attempt.questions.map((q, i) => (
              <li key={q.id}>
                <Card className={done ? (q.is_correct ? "border-strong" : q.score > 0 ? "border-medium" : "border-weak") : ""}>
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-muted">Question {i + 1} - {q.topic}</span>
                    <SourceBadge>{q.citation}</SourceBadge>
                  </div>
                  <p className="font-medium">{q.question}</p>

                  {q.type === "mcq" ? (
                    <div className="mt-3 space-y-2" role="radiogroup">
                      {q.options.map((o) => (
                        <label key={o} className={`flex items-start gap-2 rounded-md border px-3 py-2 text-sm ${
                          done && o === q.correct_answer ? "border-strong bg-strong-soft" :
                          done && o === q.student_answer ? "border-weak bg-weak-soft" : "border-rule"}`}>
                          <input type="radio" name={`q${q.id}`} disabled={done} checked={(done ? q.student_answer : answers[q.id]) === o}
                            onChange={() => setAnswers({ ...answers, [q.id]: o })} className="mt-1" />
                          {o}
                        </label>
                      ))}
                    </div>
                  ) : (
                    <textarea rows={3} disabled={done} value={done ? q.student_answer : answers[q.id] || ""}
                      onChange={(e) => setAnswers({ ...answers, [q.id]: e.target.value })}
                      placeholder="Write your answer in your own words" className="mt-3 w-full rounded-md border border-rule px-3 py-2 text-sm" />
                  )}

                  {done && (
                    <div className="mt-3 rounded-md bg-paper p-3 text-sm">
                      <p>{q.feedback}</p>
                      <details className="mt-2">
                        <summary className="cursor-pointer text-accent">Show the source passage</summary>
                        <p className="mt-1 text-muted">{q.source_text}</p>
                      </details>
                    </div>
                  )}
                </Card>
              </li>
            ))}
          </ol>

          {!done && (
            <div className="mt-5 flex items-center gap-4">
              <Button onClick={submit}>Submit answers</Button>
              <span className="text-sm text-muted">{Object.values(answers).filter(Boolean).length} of {attempt.questions.length} answered</span>
            </div>
          )}

          {done && attempt.topic_results?.length > 0 && (
            <>
              <h2 className="mb-3 mt-8 text-xl font-semibold">Diagnosis by topic</h2>
              <div className="space-y-2">
                {attempt.topic_results.map((r) => (
                  <Card key={r.topic_id}>
                    <p className="font-medium">{r.topic} - {r.accuracy_pct}%</p>
                    <p className="text-sm text-muted">{r.reason}</p>
                  </Card>
                ))}
              </div>
            </>
          )}
        </>
      )}
    </>
  );
}
