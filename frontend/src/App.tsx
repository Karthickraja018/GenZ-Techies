import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router";
import AiProviders from "./pages/AiProviders";
import Analytics from "./pages/Analytics";
import { ApplicationDetail, Applications, NewApplication } from "./pages/Applications";
import Audit from "./pages/Audit";
import Auth from "./pages/Auth";
import Clusters from "./pages/Clusters";
import Compare from "./pages/Compare";
import Dashboard from "./pages/Dashboard";
import Findings from "./pages/Findings";
import { JourneyDetail, JourneyEditor, Journeys } from "./pages/Journeys";
import { KnowledgeItem } from "./pages/Knowledge";
import NewRun from "./pages/NewRun";
import { NewProject, ProjectDetail, Projects } from "./pages/Projects";
import QuickStart from "./pages/QuickStart";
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
import { Icon, Logo, Mark } from "./icons";
import NoWorkspace from "./pages/NoWorkspace";
import { useSession } from "./session";
import { Empty, IconButton, Page, Tooltip } from "./ui";
import { JumpButton } from "./chrome";

const NAV: [string, [to: string, label: string, icon: string][]][] = [
  ["Workspace", [["/", "Dashboard", "dashboard"], ["/projects", "Projects", "projects"], ["/applications", "Applications", "applications"], ["/journeys", "Journeys", "journeys"]]],
  ["Testing", [["/start", "Quick start", "play"], ["/runs/new", "New test run", "play"], ["/runs", "Runs and reports", "runs"], ["/findings", "All findings", "findings"]]],
  ["Intelligence", [["/twins", "Digital twins", "twins"]]],
  ["Analytics", [["/analytics", "Analytics and heatmap", "analytics"], ["/compare", "Compare runs", "compare"]]],
  ["System", [["/ai-providers", "AI providers", "key"], ["/settings", "Settings", "settings"], ["/audit", "Activity log", "activity"]]],
];

const COLLAPSE_KEY = "pp.sidebar";
const savedCollapsed = () => {
  try {
    return localStorage.getItem(COLLAPSE_KEY) === "collapsed";
  } catch {
    return false; // storage can be blocked; the sidebar then simply starts open
  }
};
const initials = (name: string) =>
  name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "?";

export default function App() {
  const { pathname } = useLocation();
  const { me, checking, switchTo, signOut } = useSession();
  const busy = useBusy();
  const [menuOpen, setMenuOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(savedCollapsed);
  const closeRef = useRef<HTMLButtonElement>(null);
  const openerRef = useRef<HTMLButtonElement>(null);
  useEffect(() => setMenuOpen(false), [pathname]); // phones: the menu closes once a screen is chosen

  const toggleCollapsed = () => {
    setCollapsed((c) => {
      try {
        localStorage.setItem(COLLAPSE_KEY, c ? "open" : "collapsed");
      } catch {
        /* the choice lasts until the page is reloaded */
      }
      return !c;
    });
  };

  // the phone drawer: Escape closes it, focus moves into it when it opens and back to its button when it closes
  const opened = useRef(false);
  useEffect(() => {
    if (menuOpen) {
      opened.current = true;
      closeRef.current?.focus();
      const key = (e: KeyboardEvent) => e.key === "Escape" && setMenuOpen(false);
      window.addEventListener("keydown", key);
      return () => window.removeEventListener("keydown", key);
    }
    if (opened.current) {
      opened.current = false;
      openerRef.current?.focus();
    }
  }, [menuOpen]);

  if (checking) {
    return (
      <div className="splash" role="status">
        <div>
          <Mark size={72} />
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
    <div className="shell" data-collapsed={collapsed}>
      {busy && <div className="busy-bar" aria-hidden="true" />}
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="mobilebar">
        <Link to="/" className="brand">
          <Logo height={32} />
        </Link>
        <button
          ref={openerRef}
          type="button"
          className="icon-button"
          aria-label="Open menu"
          aria-expanded={menuOpen}
          aria-controls="sidebar"
          onClick={() => setMenuOpen(true)}
        >
          <Icon name="menu" />
        </button>
      </header>
      {menuOpen && <div className="scrim" aria-hidden="true" onClick={() => setMenuOpen(false)} />}
      <nav className="side" id="sidebar" aria-label="Main" data-open={menuOpen}>
        <div className="side-top">
          <Link to="/" className="brand" aria-label="PersonaPilot home">
            <Logo height={40} alt="" />
            <Mark size={32} className="brand-icon" />
          </Link>
          <IconButton
            className="collapse-toggle"
            label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            icon="panel-left"
            aria-expanded={!collapsed}
            onClick={toggleCollapsed}
          />
          <button ref={closeRef} type="button" className="icon-button drawer-close" aria-label="Close menu" onClick={() => setMenuOpen(false)}>
            <Icon name="close" />
          </button>
        </div>
        <div className="side-search">
          <JumpButton screens={NAV.flatMap(([, links]) => links)} collapsed={collapsed} />
        </div>
        <div className="side-nav">
          {NAV.map(([group, links]) => (
            <div key={group} className="nav-group">
              <span className="nav-title">{group}</span>
              {links.map(([to, label, icon]) => (
                <Tooltip key={to} label={label} side="right" disabled={!collapsed}>
                  <NavLink to={to} end={to === "/" || to === "/runs"} className="nav-link">
                    <Icon name={icon} />
                    <span className="nav-label">{label}</span>
                  </NavLink>
                </Tooltip>
              ))}
            </div>
          ))}
        </div>
        <div className="side-foot">
          <div className="account">
            <label htmlFor="workspace-switch">Workspace</label>
            <select id="workspace-switch" value={me.workspace_id} onChange={(e) => switchTo(e.target.value)}>
              {me.workspaces.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name} ({w.role})
                </option>
              ))}
            </select>
            <div className="account-user">
              <Tooltip label={me.user.name} side="right" disabled={!collapsed}>
                <span className="who" title={collapsed ? undefined : me.user.email}>
                  <span className="avatar" aria-hidden="true">
                    {initials(me.user.name)}
                  </span>
                  <span className="account-text">{me.user.name}</span>
                </span>
              </Tooltip>
              <Tooltip label="Sign out" side="right" disabled={!collapsed}>
                <button type="button" className="button ghost sm" onClick={signOut}>
                  <Icon name="log-out" />
                  <span className="account-text">Sign out</span>
                </button>
              </Tooltip>
            </div>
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
          <Route path="/projects/new" element={<NewProject />} />
          <Route path="/projects/:projectId" element={<ProjectDetail />} />
          <Route path="/knowledge/:itemId" element={<KnowledgeItem />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="/applications/new" element={<NewApplication />} />
          <Route path="/applications/:appId" element={<ApplicationDetail />} />
          <Route path="/journeys" element={<Journeys />} />
          <Route path="/journeys/new" element={<JourneyEditor />} />
          <Route path="/journeys/:journeyId" element={<JourneyDetail />} />
          <Route path="/journeys/:journeyId/edit" element={<JourneyEditor />} />
          <Route path="/runs" element={<Runs />} />
          <Route path="/start" element={<QuickStart />} />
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
