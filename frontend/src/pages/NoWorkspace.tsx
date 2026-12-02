import { useEffect, useState } from "react";
import { post } from "../api";
import { useAction } from "../hooks";
import { Mark } from "../icons";
import { useSession } from "../session";
import { Busy, ErrorNote, Field } from "../ui";

/** Signed in, but in no workspace: removed from the only one they had. They can join another or start their own. */
export default function NoWorkspace() {
  const { me, switchTo, signOut } = useSession();
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const joining = useAction();
  const creating = useAction();

  useEffect(() => {
    document.title = "No workspace - PersonaPilot";
  }, []);

  return (
    <main id="main" className="auth">
      <div className="auth-panel">
        <div className="card auth-card">
          <p className="brand-dark">
            <Mark size={24} />
            PersonaPilot
          </p>
          <h1>You are not in a workspace</h1>
          <p className="muted">
            {me?.user.name}, you are signed in, but you no longer belong to a workspace. You may have been removed from
            it. Join another with an invitation code, or start a workspace of your own.
          </p>
          <form
            className="form"
            onSubmit={(e) => {
              e.preventDefault();
              joining.run(async () => switchTo((await post<{ id: string }>("/api/workspaces/join", { code: code.trim() })).id));
            }}
          >
            <Field label="Invitation code">
              <input name="code" autoComplete="off" spellCheck={false} value={code} onChange={(e) => setCode(e.target.value)} />
            </Field>
            <ErrorNote message={joining.error} />
            <Busy className="button primary" busy={joining.busy} disabled={!code.trim()}>
              Join workspace
            </Busy>
          </form>
          <form
            className="form"
            onSubmit={(e) => {
              e.preventDefault();
              creating.run(async () => switchTo((await post<{ id: string }>("/api/workspaces", { name: name.trim() })).id));
            }}
          >
            <Field label="Or create a new workspace">
              <input name="workspace" maxLength={80} autoComplete="organization" value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
            <ErrorNote message={creating.error} />
            <Busy className="button" busy={creating.busy} disabled={!name.trim()}>
              Create workspace
            </Busy>
          </form>
          <p className="auth-switch">
            <button className="link" onClick={() => signOut()}>
              Sign out
            </button>
          </p>
        </div>
      </div>
    </main>
  );
}
