import { useEffect, useState, type FormEvent } from "react";
import { post } from "../api";
import { useAction } from "../hooks";
import { useSession } from "../session";
import { ErrorNote, Field } from "../ui";

export default function Auth() {
  const { signIn } = useSession();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [workspace, setWorkspace] = useState("");
  const [invite, setInvite] = useState("");
  const { busy, error, run } = useAction();

  useEffect(() => {
    document.title = `${mode === "login" ? "Sign in" : "Create account"} - PersonaPilot`;
  }, [mode]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      const body =
        mode === "login"
          ? { email, password }
          : { email, password, name, workspace_name: workspace, invite_code: invite.trim() };
      const result = await post<{ token: string }>(`/api/auth/${mode}`, body);
      await signIn(result.token);
    });
  };

  return (
    <main id="main" className="auth">
      <div className="card auth-card">
        <p className="brand-dark">PersonaPilot</p>
        <h1>{mode === "login" ? "Sign in" : "Create account"}</h1>
        <p className="muted">AI persona-based UX testing. Results come from simulated participants, not real users.</p>
        <form className="form" onSubmit={submit}>
          {mode === "register" && (
            <Field label="Your name">
              <input required maxLength={60} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
          )}
          <Field label="Email">
            <input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Field label="Password" hint={mode === "register" ? "At least 8 characters." : undefined}>
            <input
              type="password"
              required
              minLength={mode === "register" ? 8 : undefined}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          {mode === "register" && (
            <>
              <Field label="Invitation code (optional)" hint="Joins an existing workspace. Leave empty to create your own.">
                <input value={invite} onChange={(e) => setInvite(e.target.value)} />
              </Field>
              {!invite.trim() && (
                <Field label="Workspace name (optional)">
                  <input maxLength={80} value={workspace} onChange={(e) => setWorkspace(e.target.value)} />
                </Field>
              )}
            </>
          )}
          <ErrorNote message={error} />
          <button className="button primary" disabled={busy}>
            {busy ? "Please wait..." : mode === "login" ? "Sign in" : "Create account"}
          </button>
        </form>
        <p>
          {mode === "login" ? "No account yet? " : "Already registered? "}
          <button className="link" onClick={() => setMode(mode === "login" ? "register" : "login")}>
            {mode === "login" ? "Create one" : "Sign in"}
          </button>
        </p>
      </div>
    </main>
  );
}
