import { useState, type FormEvent } from "react";
import { patch, post } from "../api";
import { useAction } from "../hooks";
import { useSession } from "../session";
import type { Project } from "../types";
import { Busy, Card, ErrorNote, Field } from "../ui";

const ADDRESS = /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/;

/** Who is emailed when a run of this project finishes or fails. */
export function Notifications({ project, onSaved }: { project: Project; onSaved: () => void }) {
  const { canWrite } = useSession();
  const [text, setText] = useState((project.notify_emails ?? []).join("\n"));
  const [on, setOn] = useState<NonNullable<Project["notify_on"]>>(project.notify_on ?? "both");
  const [problem, setProblem] = useState<string>();
  const save = useAction();
  const test = useAction();
  const list = () => text.split(/[\n,;]+/).map((s) => s.trim()).filter(Boolean);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const bad = list().find((a) => !ADDRESS.test(a));
    setProblem(bad ? `"${bad}" is not an email address.` : undefined);
    if (bad) return;
    save.run(async () => {
      await patch(`/api/projects/${project.id}`, { notify_emails: list(), notify_on: on });
      onSaved();
    }, "Notification settings saved");
  };

  return (
    <Card title="Notifications">
      <form className="form" onSubmit={submit}>
        <Field label="Send the run summary to" hint="One address per line, for example QA and product owner. Saved addresses receive the summary when a run ends.">
          <textarea rows={3} value={text} disabled={!canWrite} onChange={(e) => setText(e.target.value)} />
        </Field>
        <Field label="Send when">
          <select value={on} disabled={!canWrite} onChange={(e) => setOn(e.target.value as typeof on)}>
            <option value="both">A run finishes or fails</option>
            <option value="done">A run finishes</option>
            <option value="failed">A run fails</option>
          </select>
        </Field>
        <ErrorNote message={problem ?? save.error ?? test.error} />
        {canWrite && (
          <p className="row">
            <Busy className="button primary" busy={save.busy}>
              Save notifications
            </Busy>
            <button
              type="button"
              className="button"
              disabled={test.busy || (project.notify_emails ?? []).length === 0}
              title="Sends to the saved addresses"
              onClick={() => test.run(async () => void (await post(`/api/projects/${project.id}/notify-test`)), "Test email sent")}
            >
              Send test email
            </button>
          </p>
        )}
      </form>
    </Card>
  );
}
