// Dashboard.jsx - score history across quiz attempts.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api.js";
import { Card, Empty, ErrorNote, PageHeader, Spinner } from "../components/ui.jsx";

// Distinct but calm line colours for the per-topic chart.
const COLORS = ["#0F6B73", "#B42318", "#A16207", "#1E7B4A", "#5B4B8A", "#B5527B", "#3B6EA5", "#7A5C2E"];

export default function Dashboard() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => { api("/api/progress").then(setData).catch((e) => setError(e.message)); }, []);

  if (error) return <ErrorNote error={error} />;
  if (!data) return <Spinner label="Loading progress..." />;

  const { summary, attempts, topic_names } = data;
  // Flatten each attempt into one chart row: { label, overall, <topic>: pct, ... }.
  const rows = attempts.map((a) => ({ label: a.label, Overall: a.overall, ...a.topics }));

  const stat = (label, value) => (
    <Card><p className="text-sm text-muted">{label}</p><p className="font-serif text-3xl font-semibold">{value}</p></Card>
  );

  return (
    <>
      <PageHeader title="Progress">Your score on each attempt. Retake the quiz after revising to see the change.</PageHeader>
      {attempts.length === 0 ? (
        <Empty>No completed quizzes yet. <Link to="/quiz" className="text-accent underline">Take your first diagnostic quiz</Link>.</Empty>
      ) : (
        <>
          <div className="mb-6 grid gap-3 sm:grid-cols-3">
            {stat("Attempts", summary.attempts)}
            {stat("Latest score", `${summary.latest_score}%`)}
            {stat("Change since first", summary.improvement === null ? "-" : `${summary.improvement > 0 ? "+" : ""}${summary.improvement} pts`)}
          </div>

          <Card className="mb-6">
            <h2 className="mb-3 text-lg font-semibold">Overall score</h2>
            <div className="h-64">
              <ResponsiveContainer>
                <LineChart data={rows}>
                  <CartesianGrid stroke="#D5DDD8" strokeDasharray="3 3" />
                  <XAxis dataKey="label" /><YAxis domain={[0, 100]} unit="%" /><Tooltip />
                  <Line type="monotone" dataKey="Overall" stroke="#0F6B73" strokeWidth={3} dot={{ r: 4 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <Card>
            <h2 className="mb-3 text-lg font-semibold">Score by topic</h2>
            <div className="h-80">
              <ResponsiveContainer>
                <LineChart data={rows}>
                  <CartesianGrid stroke="#D5DDD8" strokeDasharray="3 3" />
                  <XAxis dataKey="label" /><YAxis domain={[0, 100]} unit="%" /><Tooltip /><Legend />
                  {topic_names.map((n, i) => (
                    <Line key={n} type="monotone" dataKey={n} stroke={COLORS[i % COLORS.length]} connectNulls dot={{ r: 3 }} />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>
        </>
      )}
    </>
  );
}
