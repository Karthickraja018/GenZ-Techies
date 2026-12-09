import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { post } from "../api";
import { useAction, useApi } from "../hooks";
import { useSession } from "../session";
import type { FixVerificationData } from "../types";
import { Busy, Card, ErrorNote, Field, Load } from "../ui";

/** The button only toggles ?rerun=1; the form is <RerunPanel/>, placed in the page body so the header keeps its layout. */
export function RerunButton({ label = "Quick rerun", primary = false }: { runId?: string; label?: string; primary?: boolean }) {
  const { canWrite } = useSession();
  const [params, setParams] = useSearchParams();
  if (!canWrite) return null;
  const open = params.get("rerun") === "1";
  return (
    <button
      className={primary ? "button primary" : "button"}
      aria-expanded={open}
      onClick={() => {
        const next = new URLSearchParams(params);
        if (open) next.delete("rerun");
        else next.set("rerun", "1");
        setParams(next, { replace: true });
      }}
    >
      {label}
    </button>
  );
}

/** Starts the same test again. Offers the build to test and a note on what changed, which participants receive. */
export function RerunPanel({ runId }: { runId: string }) {
  const { canWrite } = useSession();
  const [params, setParams] = useSearchParams();
  const [version, setVersion] = useState("");
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction();
  const navigate = useNavigate();
  const dialog = useRef<HTMLDialogElement>(null);
  const open = canWrite && params.get("rerun") === "1";
  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  if (!canWrite) return null;
  const close = () => {
    if (params.get("rerun") !== "1") return;
    const next = new URLSearchParams(params);
    next.delete("rerun");
    setParams(next, { replace: true });
  };
  const start = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const body: { version?: string; change_note?: string } = {};
      if (version.trim()) body.version = version.trim();
      if (note.trim()) body.change_note = note.trim();
      const started = await post<{ run_id: string }>(`/api/runs/${runId}/rerun`, body);
      navigate(`/runs/${started.run_id}`);
    }, "Rerun started");
  };
  return (
    <dialog ref={dialog} className="modal" aria-labelledby="rerun-title" onClose={close} onClick={(e) => e.target === dialog.current && close()}>
      <form className="form" onSubmit={start} aria-label="Rerun settings">
        <h2 id="rerun-title">Rerun this test</h2>
        <Field label="Build or version to test (optional)" hint="Empty tests the same version again, at the environment's current address.">
          <input maxLength={40} value={version} onChange={(e) => setVersion(e.target.value)} />
        </Field>
        <Field label="What was changed? (optional)" hint="Participants and twins read this as context before the run, so they know what to look at.">
          <textarea rows={4} maxLength={4000} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <ErrorNote message={error} />
        <p className="row">
          <Busy className="button primary" busy={busy}>
            Start rerun
          </Busy>
          <button type="button" className="button" onClick={close}>
            Cancel
          </button>
        </p>
      </form>
    </dialog>
  );
}

const rows = (list: FixVerificationData["fixed"], empty: string) =>
  list.length === 0 ? (
    <p className="muted small">{empty}</p>
  ) : (
    <ul className="list">
      {list.map((f) => (
        <li key={f.key}>
          <span>{f.title}</span>
          <span className="muted small">{f.page}</span>
        </li>
      ))}
    </ul>
  );

/** On a rerun: which findings of the original run are gone, still there, or new. */
export function FixVerification({ runId }: { runId: string }) {
  const data = useApi<FixVerificationData>(`/api/runs/${runId}/fix-verification`);
  return (
    <Load from={data} rows={2}>
      {(v) => (
        <Card title="Fix verification" aside={<Link to={`/runs/${v.original_run_id}`}>Original run</Link>}>
          <div className="stats">
            <div className="stat"><strong>{v.fixed.length}</strong><span>fixed</span></div>
            <div className="stat"><strong>{v.still_present.length}</strong><span>still present</span></div>
            <div className="stat"><strong>{v.new.length}</strong><span>new</span></div>
          </div>
          <h3>Fixed</h3>
          {rows(v.fixed, "None of the earlier findings disappeared.")}
          <h3>Still present</h3>
          {rows(v.still_present, "Every earlier finding was not found again.")}
          <h3>New</h3>
          {rows(v.new, "No new findings.")}
          <p className="muted small">{v.note}</p>
        </Card>
      )}
    </Load>
  );
}
