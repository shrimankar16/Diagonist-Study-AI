// App.jsx - route table. Everything except /login requires a logged-in user.
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth.jsx";
import Layout from "./components/Layout.jsx";
import { Spinner } from "./components/ui.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import GapReport from "./pages/GapReport.jsx";
import Login from "./pages/Login.jsx";
import Quiz from "./pages/Quiz.jsx";
import RevisionPlan from "./pages/RevisionPlan.jsx";
import Upload from "./pages/Upload.jsx";

/** Wrapper that redirects anonymous visitors to the login page. */
function Protected({ children }) {
  const { user, loading } = useAuth();
  if (loading) return <Spinner label="Loading your profile..." />;
  return user ? children : <Navigate to="/login" replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Protected><Layout /></Protected>}>
        <Route path="/upload" element={<Upload />} />
        <Route path="/quiz" element={<Quiz />} />
        <Route path="/gap-report" element={<GapReport />} />
        <Route path="/plan" element={<RevisionPlan />} />
        <Route path="/dashboard" element={<Dashboard />} />
      </Route>
      <Route path="*" element={<Navigate to="/upload" replace />} />
    </Routes>
  );
}
