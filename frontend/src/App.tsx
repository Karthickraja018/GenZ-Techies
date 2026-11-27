import { Link, NavLink, Route, Routes, useLocation } from "react-router";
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
import { useBusy } from "./hooks";
import { useSession } from "./session";
import { Empty, Page } from "./ui";

const NAV: [string, [to: string, label: string][]][] = [
  ["Overview", [["/", "Dashboard"], ["/projects", "Projects"], ["/applications", "Applications"], ["/journeys", "Journeys"]]],
  ["Testing", [["/runs/new", "New test run"], ["/runs", "Runs and reports"], ["/findings", "All findings"]]],
  ["Intelligence", [["/twins", "Digital twins"]]],
  ["Analytics", [["/analytics", "Analytics and heatmap"], ["/compare", "Compare runs"]]],
  ["System", [["/settings", "Settings"], ["/audit", "Activity log"]]],
];

export default function App() {
  const { pathname } = useLocation();
  const { me, checking, switchTo, signOut } = useSession();
  const busy = useBusy();
  if (checking) {
    return (
      <p className="muted" role="status" style={{ padding: 24 }}>
        Loading...
      </p>
    );
  }
  if (!me) return <Auth />;
  return (
    <div className="shell">
      {busy && <div className="busy-bar" aria-hidden="true" />}
      <a className="skip" href="#main">
        Skip to content
      </a>
      <nav className="side" aria-label="Main">
        <Link to="/" className="brand">
          PersonaPilot
        </Link>
        <div className="nav-group account">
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
          <span className="small">
            {me.user.name}{" "}
            <button className="link on-dark" onClick={signOut}>
              Sign out
            </button>
          </span>
        </div>
        {NAV.map(([group, links]) => (
          <div key={group} className="nav-group">
            <span className="nav-title">{group}</span>
            {links.map(([to, label]) => (
              <NavLink key={to} to={to} end={to === "/" || to === "/runs"}>
                {label}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      {/* keyed by path so form state never carries over between records */}
      <main id="main" key={pathname}>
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
          <Route path="/settings" element={<Settings />} />
          <Route path="/audit" element={<Audit />} />
          <Route
            path="*"
            element={
              <Page title="Page not found">
                <Empty>
                  <Link to="/">Go to the dashboard</Link>
                </Empty>
              </Page>
            }
          />
        </Routes>
      </main>
    </div>
  );
}
