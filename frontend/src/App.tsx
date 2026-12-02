import { useEffect, useState } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router";
import AiProviders from "./pages/AiProviders";
import Analytics from "./pages/Analytics";
import { ApplicationDetail, Applications } from "./pages/Applications";
import Audit from "./pages/Audit";
import Auth from "./pages/Auth";
import Clusters from "./pages/Clusters";
import Compare from "./pages/Compare";
import Dashboard from "./pages/Dashboard";
import Findings from "./pages/Findings";
import { JourneyDetail, JourneyEditor, Journeys } from "./pages/Journeys";
import { KnowledgeItem } from "./pages/Knowledge";
import NewRun from "./pages/NewRun";
import { ProjectDetail, Projects } from "./pages/Projects";
import Replay from "./pages/Replay";
import RunDetail from "./pages/RunDetail";
import Runs from "./pages/Runs";
import Settings from "./pages/Settings";
import TwinDetail from "./pages/TwinDetail";
import { EditTwin, NewTwin } from "./pages/TwinForm";
import Twins from "./pages/Twins";
import WorkspaceFindings from "./pages/WorkspaceFindings";
import { ErrorBoundary, OfflineNote, Toaster } from "./feedback";
import { useBusy } from "./hooks";
import { Icon, Mark } from "./icons";
import NoWorkspace from "./pages/NoWorkspace";
import { useSession } from "./session";
import { Empty, Page } from "./ui";
import { JumpButton, ThemeSwitch } from "./chrome";

const NAV: [string, [to: string, label: string, icon: string][]][] = [
  ["Overview", [["/", "Dashboard", "dashboard"], ["/projects", "Projects", "projects"], ["/applications", "Applications", "applications"], ["/journeys", "Journeys", "journeys"]]],
  ["Testing", [["/runs/new", "New test run", "play"], ["/runs", "Runs and reports", "runs"], ["/findings", "All findings", "findings"]]],
  ["Intelligence", [["/twins", "Digital twins", "twins"]]],
  ["Analytics", [["/analytics", "Analytics and heatmap", "analytics"], ["/compare", "Compare runs", "compare"]]],
  ["System", [["/ai-providers", "AI providers", "key"], ["/settings", "Settings", "settings"],["/audit", "Activity log", "activity"]]],
];

export default function App() {
  const { pathname } = useLocation();
  const { me, checking, switchTo, signOut } = useSession();
  const busy = useBusy();
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => setMenuOpen(false), [pathname]); // phones: the menu closes once a screen is chosen

  if (checking) {
    return (
      <div className="splash" role="status">
        <div>
          <Mark size={40} />
          <span className="loading-label">
            <span className="spinner" aria-hidden="true" />
            Loading…
          </span>
        </div>
      </div>
    );
  }
  if (!me) return <Auth />;
  if (!me.workspace_id) return <NoWorkspace />;
  return (
    <div className="shell">
      {busy && <div className="busy-bar" aria-hidden="true" />}
      <a className="skip" href="#main">
        Skip to content
      </a>
      <nav className="side" aria-label="Main" data-open={menuOpen}>
        <div className="side-top">
          <Link to="/" className="brand">
            <Mark />
            PersonaPilot
          </Link>
          <button
            type="button"
            className="button menu-toggle"
            aria-expanded={menuOpen}
            aria-controls="nav-body"
            onClick={() => setMenuOpen((o) => !o)}
          >
            <Icon name={menuOpen ? "close" : "menu"} />
            Menu
          </button>
        </div>
        <div className="side-body" id="nav-body">
          <JumpButton screens={NAV.flatMap(([, links]) => links)} />
          {NAV.map(([group, links]) => (
            <div key={group} className="nav-group">
              <span className="nav-title">{group}</span>
              {links.map(([to, label, icon]) => (
                <NavLink key={to} to={to} end={to === "/" || to === "/runs"}>
                  <Icon name={icon} />
                  {label}
                </NavLink>
              ))}
            </div>
          ))}
          <div className="account">
            <label className="nav-title" htmlFor="workspace-switch">
              Workspace
            </label>
            <select id="workspace-switch" value={me.workspace_id} onChange={(e) => switchTo(e.target.value)}>
              {me.workspaces.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name} ({w.role})
                </option>
              ))}
            </select>
            <span className="small account-user">
              <span title={me.user.email}>{me.user.name}</span>
              <button className="link on-dark" onClick={signOut}>
                Sign out
              </button>
            </span>
            <ThemeSwitch />
          </div>
        </div>
      </nav>
      {/* keyed by path so form state never carries over between records, and a crash resets on navigation */}
      <main id="main" key={pathname}>
        <OfflineNote />
        <ErrorBoundary>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/projects" element={<Projects />} />
          <Route path="/projects/:projectId" element={<ProjectDetail />} />
          <Route path="/knowledge/:itemId" element={<KnowledgeItem />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="/applications/:appId" element={<ApplicationDetail />} />
          <Route path="/journeys" element={<Journeys />} />
          <Route path="/journeys/new" element={<JourneyEditor />} />
          <Route path="/journeys/:journeyId" element={<JourneyDetail />} />
          <Route path="/journeys/:journeyId/edit" element={<JourneyEditor />} />
          <Route path="/runs" element={<Runs />} />
          <Route path="/runs/new" element={<NewRun />} />
          <Route path="/runs/:runId" element={<RunDetail />} />
          <Route path="/runs/:runId/replay" element={<Replay />} />
          <Route path="/runs/:runId/findings" element={<Findings />} />
          <Route path="/runs/:runId/clusters" element={<Clusters />} />
          <Route path="/findings" element={<WorkspaceFindings />} />
          <Route path="/twins" element={<Twins />} />
          <Route path="/twins/new" element={<NewTwin />} />
          <Route path="/twins/:twinId" element={<TwinDetail />} />
          <Route path="/twins/:twinId/edit" element={<EditTwin />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/compare" element={<Compare />} />
          <Route path="/ai-providers" element={<AiProviders />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/audit" element={<Audit />} />
          <Route
            path="*"
            element={
              <Page title="Page not found" intro="The address may be mistyped, or the item was removed.">
                <Empty>
                  <Link to="/">Go to the dashboard</Link> or choose a screen from the menu.
                </Empty>
              </Page>
            }
          />
        </Routes>
        </ErrorBoundary>
      </main>
      <Toaster />
    </div>
  );
}
