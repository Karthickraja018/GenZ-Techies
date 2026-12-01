// App-wide controls in the side rail: jump to any screen or record (Ctrl or Cmd + K), and the colour theme.
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { useApi, useNames } from "./hooks";
import { Icon } from "./icons";
import type { Application, JourneyDef, Project, RunListItem, Twin } from "./types";
import { when, words } from "./ui";

type Target = { to: string; label: string; kind: string };

export function JumpButton({ screens }: { screens: [to: string, label: string, icon: string][] }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  return (
    <>
      <button type="button" className="jump" aria-haspopup="dialog" aria-keyshortcuts="Control+K Meta+K" onClick={() => setOpen(true)}>
        <Icon name="search" size={16} />
        <span>Jump to…</span>
        <kbd aria-hidden="true">Ctrl K</kbd>
      </button>
      {open && <Palette screens={screens.map(([to, label]) => ({ to, label, kind: "Screen" }))} onClose={() => setOpen(false)} />}
    </>
  );
}

/** Mounted only while open, so records are fetched only when someone searches. */
function Palette({ screens, onClose }: { screens: Target[]; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const [at, setAt] = useState(0);
  const navigate = useNavigate();
  const projects = useApi<Project[]>("/api/projects");
  const apps = useApi<Application[]>("/api/applications");
  const journeys = useApi<JourneyDef[]>("/api/journeys");
  const twins = useApi<Twin[]>("/api/twins");
  const runs = useApi<RunListItem[]>("/api/runs");
  const name = useNames();
  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);

  const all: Target[] = [
    ...screens,
    ...(projects.data?.map((p) => ({ to: `/projects/${p.id}`, label: p.name, kind: "Project" })) ?? []),
    ...(apps.data?.map((a) => ({ to: `/applications/${a.id}`, label: a.name, kind: "Application" })) ?? []),
    ...(journeys.data?.map((j) => ({ to: `/journeys/${j.id}`, label: j.name, kind: "Journey" })) ?? []),
    ...(twins.data?.map((t) => ({ to: `/twins/${t.id}`, label: t.profile.name, kind: "Digital twin" })) ?? []),
    ...(runs.data?.map((r) => ({
      to: `/runs/${r.run_id}`,
      label: `${r.request.journey_snapshot?.name ?? words(r.request.journey)} ${r.request.version}, ${when(r.created_at)} (${r.request.personas.map(name).join(", ")})`,
      kind: "Run",
    })) ?? []),
  ];
  const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
  const shown = all.filter((t) => terms.every((w) => `${t.label} ${t.kind}`.toLowerCase().includes(w))).slice(0, 40);
  const current = Math.min(at, Math.max(0, shown.length - 1));
  const go = (t?: Target) => {
    if (!t) return;
    onClose();
    navigate(t.to);
  };
  useEffect(() => {
    dialog.current?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" });
  }, [current]);

  return (
    <dialog ref={dialog} className="palette" aria-label="Jump to a screen or record" onClose={onClose} onClick={(e) => e.target === dialog.current && onClose()}>
      <input
        autoFocus
        aria-label="Search screens and records"
        placeholder="Search screens, projects, runs, twins…"
        autoComplete="off"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setAt(0);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            setAt(Math.max(0, Math.min(shown.length - 1, current + (e.key === "ArrowDown" ? 1 : -1))));
          }
          if (e.key === "Enter") go(shown[current]);
        }}
      />
      {shown.length === 0 ? (
        <p className="none" role="status">
          Nothing matches “{query}”.
        </p>
      ) : (
        <ul>
          {shown.map((t, i) => (
            <li key={t.to}>
              <button type="button" aria-current={i === current || undefined} onClick={() => go(t)}>
                <span>{t.label}</span>
                <span className="muted small nowrap">{t.kind}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </dialog>
  );
}

const THEMES = [
  ["", "Auto"],
  ["light", "Light"],
  ["dark", "Dark"],
] as const;

const savedTheme = () => {
  try {
    return localStorage.getItem("pp.theme") ?? "";
  } catch {
    return "";
  }
};
const applyTheme = (theme: string) => {
  if (theme) document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
};
applyTheme(savedTheme()); // before the first paint, so a chosen theme also covers the sign-in screen

export function ThemeSwitch() {
  const [theme, setTheme] = useState(savedTheme);
  const choose = (next: string) => {
    setTheme(next);
    applyTheme(next);
    try {
      localStorage.setItem("pp.theme", next);
    } catch {
      /* the choice lasts for this tab */
    }
  };
  return (
    <div className="themes" role="group" aria-label="Colour theme">
      {THEMES.map(([value, label]) => (
        <button key={label} type="button" aria-pressed={theme === value} onClick={() => choose(value)}>
          {label}
        </button>
      ))}
    </div>
  );
}
