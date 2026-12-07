// TopicChat.jsx - the grounded "Explain this topic" side panel.
// Every message goes to /api/chat, which retrieves passages from the student's
// own files first and only then answers. Sources are shown under each answer.
import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { Button, ErrorNote, SourceBadge } from "./ui.jsx";

export default function TopicChat({ topic, onClose }) {
  const [messages, setMessages] = useState([]);   // [{role, content, sources?}]
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const bottom = useRef(null);

  // A new topic starts a fresh conversation.
  useEffect(() => setMessages([]), [topic?.id]);
  useEffect(() => bottom.current?.scrollIntoView({ behavior: "smooth" }), [messages, busy]);

  /** Send a question (defaults to the text box) and append the grounded answer. */
  async function ask(text = input) {
    const message = text.trim();
    if (!message || busy) return;
    setInput("");
    setError("");
    const history = messages.map(({ role, content }) => ({ role, content }));
    setMessages((m) => [...m, { role: "user", content: message }]);
    setBusy(true);
    try {
      const res = await api("/api/chat", { method: "POST", body: { message, topic_id: topic?.id ?? null, history } });
      setMessages((m) => [...m, { role: "assistant", content: res.answer, sources: res.sources }]);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <aside className="fixed inset-y-0 right-0 z-20 flex w-full max-w-md flex-col border-l border-rule bg-card shadow-xl" aria-label="Explain this topic">
      <div className="flex items-start justify-between border-b border-rule p-4">
        <div>
          <h2 className="text-lg font-semibold">Explain this topic</h2>
          <p className="text-sm text-muted">{topic?.name || "Ask about your material"}</p>
        </div>
        <button onClick={onClose} className="text-muted hover:text-ink" aria-label="Close chat">Close</button>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-4">
        {messages.length === 0 && (
          <div className="text-sm text-muted">
            <p>Answers come only from your uploaded study material.</p>
            <Button variant="ghost" className="mt-3" onClick={() => ask(`Explain ${topic?.name || "this topic"} simply.`)}>
              Explain {topic?.name || "this topic"}
            </Button>
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={m.role === "user" ? "text-right" : ""}>
            <div className={`inline-block max-w-[92%] whitespace-pre-wrap rounded-lg px-3 py-2 text-left text-sm ${m.role === "user" ? "bg-accent text-white" : "bg-paper"}`}>
              {m.content}
            </div>
            {m.sources?.length > 0 && (
              <div className="mt-1 flex flex-wrap gap-1">
                {[...new Set(m.sources.map((s) => s.citation))].map((c) => <SourceBadge key={c}>{c}</SourceBadge>)}
              </div>
            )}
          </div>
        ))}
        {busy && <p className="text-sm text-muted">Searching your material...</p>}
        <ErrorNote error={error} />
        <div ref={bottom} />
      </div>

      <form className="flex gap-2 border-t border-rule p-3" onSubmit={(e) => { e.preventDefault(); ask(); }}>
        <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask a follow-up question"
          className="flex-1 rounded-md border border-rule px-3 py-2 text-sm" aria-label="Your question" />
        <Button disabled={busy || !input.trim()}>Ask</Button>
      </form>
    </aside>
  );
}
