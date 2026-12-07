// Layout.jsx - the app shell: a left navigation rail + the page content.
import { NavLink, Outlet } from "react-router-dom";
import { useAuth } from "../auth.jsx";

// Order follows the student's journey: upload -> test -> diagnose -> plan -> track.
const NAV = [
  ["/upload", "Upload"],
  ["/quiz", "Diagnostic quiz"],
  ["/gap-report", "Gap report"],
  ["/plan", "Revision plan"],
  ["/dashboard", "Progress"],
];

export default function Layout() {
  const { user, logout } = useAuth();
  return (
    <div className="min-h-screen md:flex">
      <aside className="border-b border-rule bg-card md:min-h-screen md:w-56 md:border-b-0 md:border-r">
        <div className="px-5 py-5">
          <p className="font-serif text-xl font-semibold text-accent-dark">Study Doctor</p>
          <p className="text-xs text-muted">{user?.name}</p>
        </div>
        <nav className="flex gap-1 overflow-x-auto px-3 pb-3 md:block md:space-y-1">
          {NAV.map(([to, label]) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                `block whitespace-nowrap rounded-md px-3 py-2 text-sm ${isActive ? "bg-accent-soft font-semibold text-accent-dark" : "text-ink hover:bg-paper"}`
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>
        <button onClick={logout} className="hidden px-5 py-3 text-sm text-muted hover:text-ink md:block">Log out</button>
      </aside>
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8 md:px-8">
        <Outlet />
      </main>
    </div>
  );
}
