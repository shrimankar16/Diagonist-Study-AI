// Upload.jsx - Step 2 + 3 in the UI: upload files, then build the topic map.
import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { Button, Card, Empty, ErrorNote, PageHeader, Spinner } from "../components/ui.jsx";

// The three document types the backend understands.
const TYPES = [
  { key: "syllabus", title: "Syllabus", hint: "Lists the topics. Used to build the topic map." },
  { key: "study_material", title: "Study material", hint: "Notes and textbook chapters. Questions come from these." },
  { key: "past_paper", title: "Past papers", hint: "Used to find which topics are asked most." },
];
const LABEL = Object.fromEntries(TYPES.map((t) => [t.key, t.title]));

export default function Upload() {
  const [docs, setDocs] = useState([]);
  const [tree, setTree] = useState([]);
  const [busy, setBusy] = useState("");   // text shown while something runs
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  /** Reload the document list and the topic tree from the server. */
  const refresh = useCallback(async () => {
    const [d, t] = await Promise.all([api("/api/documents"), api("/api/topics")]);
    setDocs(d);
    setTree(t);
  }, []);
  useEffect(() => { refresh().catch((e) => setError(e.message)); }, [refresh]);

  /** Upload one file of the given type. */
  async function upload(docType, file) {
    if (!file) return;
    setError(""); setNote(""); setBusy(`Reading and indexing ${file.name}...`);
    const form = new FormData();
    form.append("file", file);
    form.append("doc_type", docType);
    try {
      await api("/api/documents", { method: "POST", form });
      await refresh();
    } catch (e) { setError(e.message); } finally { setBusy(""); }
  }

  /** Delete a document (and its vector chunks). */
  async function remove(id) {
    setError("");
    try { await api(`/api/documents/${id}`, { method: "DELETE" }); await refresh(); } catch (e) { setError(e.message); }
  }

  /** Build (or update) the topic map. `rebuild` re-reads the syllabus and resets progress. */
  async function analyze(rebuild = false) {
    if (rebuild && !window.confirm("Rebuilding re-reads the syllabus and deletes your quiz history and revision plan. Continue?")) return;
    setError(""); setNote(""); setBusy("Analysing your documents. This can take a minute...");
    try {
      const res = await api(`/api/topics/build?rebuild=${rebuild}`, { method: "POST" });
      setTree(res.tree);
      setNote(`${res.topics} topics found. ${res.questions_matched} of ${res.questions_found} past-paper questions matched to topics.`);
      await refresh();
    } catch (e) { setError(e.message); } finally { setBusy(""); }
  }

  const hasSyllabus = docs.some((d) => d.doc_type === "syllabus");

  return (
    <>
      <PageHeader title="Upload your course material">
        Add a syllabus and study notes at minimum. Past papers are optional but show which topics matter most.
        PDF and text files only. Scanned PDFs with no selectable text will not work.
      </PageHeader>

      <div className="grid gap-4 md:grid-cols-3">
        {TYPES.map((t) => (
          <Card key={t.key}>
            <h2 className="text-lg font-semibold">{t.title}</h2>
            <p className="mb-3 mt-1 min-h-10 text-sm text-muted">{t.hint}</p>
            <input type="file" accept=".pdf,.txt" disabled={!!busy} aria-label={`Upload ${t.title}`}
              onChange={(e) => { upload(t.key, e.target.files[0]); e.target.value = ""; }}
              className="block w-full text-sm file:mr-3 file:rounded-md file:border-0 file:bg-accent-soft file:px-3 file:py-2 file:text-sm file:font-medium file:text-accent-dark" />
          </Card>
        ))}
      </div>

      <ErrorNote error={error} />
      {busy && <Spinner label={busy} />}
      {note && <p className="my-3 rounded-md bg-strong-soft px-3 py-2 text-sm text-strong">{note}</p>}

      <h2 className="mb-3 mt-8 text-xl font-semibold">Your files</h2>
      {docs.length === 0 ? <Empty>No files yet. Upload a syllabus to start.</Empty> : (
        <ul className="divide-y divide-rule rounded-lg border border-rule bg-card">
          {docs.map((d) => (
            <li key={d.id} className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
              <div>
                <p className="font-medium">{d.filename}</p>
                <p className="text-muted">{LABEL[d.doc_type]} - {d.page_count} pages - {d.chunk_count} searchable chunks</p>
              </div>
              <Button variant="danger" disabled={!!busy} onClick={() => remove(d.id)}>Remove</Button>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-6 flex flex-wrap gap-3">
        <Button disabled={!hasSyllabus || !!busy} onClick={() => analyze(false)}>
          {tree.length ? "Update exam weightage" : "Analyze documents"}
        </Button>
        {tree.length > 0 && <Button variant="ghost" disabled={!!busy} onClick={() => analyze(true)}>Rebuild topics from syllabus</Button>}
      </div>

      {tree.length > 0 && (
        <>
          <h2 className="mb-3 mt-8 text-xl font-semibold">Topic map</h2>
          <p className="mb-3 text-sm text-muted">The number is how many past-paper questions matched the topic.</p>
          <div className="grid gap-3 md:grid-cols-2">
            {tree.map((t) => (
              <Card key={t.id}>
                <div className="flex items-baseline justify-between">
                  <h3 className="text-lg font-semibold">{t.name}</h3>
                  <span className="text-sm text-muted">{t.past_paper_frequency} in past papers</span>
                </div>
                <ul className="mt-2 space-y-1 text-sm">
                  {t.subtopics.map((s) => (
                    <li key={s.id} className="flex justify-between border-t border-rule/60 pt-1">
                      <span>{s.name}</span><span className="text-muted">{s.past_paper_frequency}</span>
                    </li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>
        </>
      )}
    </>
  );
}
