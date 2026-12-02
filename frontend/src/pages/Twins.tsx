import { useState } from "react";
import { Link } from "react-router";
import { useApi } from "../hooks";
import { useSession } from "../session";
import type { RunListItem, Twin } from "../types";
import { Card, Empty, Load, Page, Tag } from "../ui";
import { LatestRuns } from "./Runs";

const SHOWN_NEEDS = 2; // accessibility needs named on a card before the rest are counted

/** A twin as a behavioural profile: who it simulates, what it can do, how it behaves, and how it browses. */
function TwinCard({ twin: t, runs }: { twin: Twin & { active?: boolean }; runs?: RunListItem[] }) {
  const p = t.profile;
  const needs = p.abilities.accessibility_needs;
  const used = runs?.filter((r) => r.request.personas.includes(t.id)).length;
  return (
    <Card className="entry" title={<Link to={`/twins/${t.id}`}>{p.name}</Link>} aside={<Tag>version {t.current_version}</Tag>}>
      <p className="row">
        <Tag>{t.source}</Tag>
        {t.active === false && <Tag>archived</Tag>}
        {p.browser.keyboard_only && <Tag>keyboard only</Tag>}
        {p.browser.zoom > 1 && <Tag>{Math.round(p.browser.zoom * 100)}% zoom</Tag>}
      </p>
      <p>{p.description}</p>
      <p className="twin-goal">
        <span className="label">Primary goal</span>
        {p.goals.primary}
      </p>
      <dl className="traits">
        <div>
          <dt>Experience</dt>
          <dd className="cap">{p.experience_level}</dd>
        </div>
        <div>
          <dt>Technical literacy</dt>
          <dd className="cap">{p.abilities.technical_literacy}</dd>
        </div>
        <div>
          <dt>Reading ability</dt>
          <dd className="cap">{p.abilities.reading_ability}</dd>
        </div>
        <div>
          <dt>Patience</dt>
          <dd>
            <span className="gauge" aria-hidden="true">
              <i style={{ width: `${p.tendencies.patience}%` }} />
            </span>
            <span className="num">{p.tendencies.patience} of 100</span>
          </dd>
        </div>
      </dl>
      {needs.length > 0 && (
        <p className="row">
          <span className="muted small">Accessibility needs</span>
          {needs.slice(0, SHOWN_NEEDS).map((n) => (
            <Tag key={n}>{n}</Tag>
          ))}
          {needs.length > SHOWN_NEEDS && <Tag>+{needs.length - SHOWN_NEEDS} more</Tag>}
        </p>
      )}
      <p className="meta">
        {used === undefined ? "Run history unavailable" : used === 0 ? `Not used in the latest ${runs!.length} runs` : `Used in ${used} of the latest ${runs!.length} runs`}
      </p>
    </Card>
  );
}

export default function Twins() {
  const twins = useApi<(Twin & { active?: boolean })[]>("/api/twins");
  const runs = useApi<RunListItem[]>("/api/runs");
  const { canWrite } = useSession();
  const [state, setState] = useState("active");
  const [search, setSearch] = useState("");
  const [source, setSource] = useState("");
  return (
    <Page
      title="Digital twins"
      intro="Reusable, versioned behaviour profiles. They are simulations, not models of real people."
      actions={
        canWrite && (
          <Link className="button primary" to="/twins/new">
            Create twin
          </Link>
        )
      }
    >
      <div className="filters">
        <label className="grow">
          Search <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} />
        </label>
        <label>
          Source{" "}
          <select value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="">All</option>
            <option value="preset">Preset</option>
            <option value="user">Created by the team</option>
          </select>
        </label>
        <label>
          Status{" "}
          <select value={state} onChange={(e) => setState(e.target.value)}>
            <option value="active">Active</option>
            <option value="archived">Archived</option>
            <option value="">All</option>
          </select>
        </label>
      </div>
      <Load from={twins}>
        {(rows) => {
          const shown = rows.filter(
            (t) =>
              (!source || t.source === source) &&
              (!state || (t.active !== false) === (state === "active")) &&
              `${t.id} ${t.profile.name} ${t.profile.description} ${t.profile.goals.primary}`
                .toLowerCase()
                .includes(search.toLowerCase()),
          );
          if (!shown.length) return <Empty title="No twin matches">Change the search or the filters above.</Empty>;
          return (
            <div className="grid">
              {shown.map((t) => (
                <TwinCard key={t.id} twin={t} runs={runs.data} />
              ))}
            </div>
          );
        }}
      </Load>
      <LatestRuns title="Latest runs with digital twins" only={(r) => !!r.request.twins} />
    </Page>
  );
}
