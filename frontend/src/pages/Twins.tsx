import { useState } from "react";
import { Link } from "react-router";
import { useApi } from "../hooks";
import { useSession } from "../session";
import type { Twin } from "../types";
import { Card, Empty, Load, Page, Tag } from "../ui";
import { LatestRuns } from "./Runs";

export default function Twins() {
  const twins = useApi<(Twin & { active?: boolean })[]>("/api/twins");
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
          if (!shown.length) return <Empty>No twin matches.</Empty>;
          return (
            <div className="grid">
              {shown.map((t) => (
                <Card key={t.id} className="entry" title={<Link to={`/twins/${t.id}`}>{t.profile.name}</Link>}>
                  <p className="row">
                    <Tag>{t.source}</Tag>
                    <Tag>version {t.current_version}</Tag>
                    {t.active === false && <Tag>archived</Tag>}
                    {t.profile.browser.keyboard_only && <Tag>keyboard only</Tag>}
                    {t.profile.browser.zoom > 1 && <Tag>{Math.round(t.profile.browser.zoom * 100)}% zoom</Tag>}
                  </p>
                  <p>{t.profile.description}</p>
                  <p className="muted small">{t.profile.goals.primary}</p>
                </Card>
              ))}
            </div>
          );
        }}
      </Load>
      <LatestRuns title="Latest runs with digital twins" only={(r) => !!r.request.twins} />
    </Page>
  );
}
