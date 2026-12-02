import { useEffect, useState, type FormEvent } from "react";
import { post } from "../api";
import { useAction } from "../hooks";
import { Mark } from "../icons";
import { useSession } from "../session";
import { Busy, ErrorNote, Field } from "../ui";

/** Three participants walk the same journey; one gives up. Decorative: the text beside it says the same. */
function Traces() {
  return (
    <svg className="traces" viewBox="0 0 480 200" aria-hidden="true" focusable="false">
      {[40, 100, 160].map((x, i) => (
        <g key={x}>
          <line x1={x + 60} y1="20" x2={x + 60} y2="180" stroke="rgba(255,255,255,0.08)" strokeWidth="1" />
          <text x={x + 60} y="196" fill="#8f93b0" fontSize="11" textAnchor="middle">
            step {i + 1}
          </text>
        </g>
      ))}
      <path className="path" d="M20 50 C 70 50, 90 40, 100 44 S 150 70, 160 66 S 210 36, 220 40 S 300 52, 330 50 S 400 46, 440 48" fill="none" stroke="#a4abff" strokeWidth="3" strokeLinecap="round" />
      <path className="path" d="M20 100 C 70 104, 90 120, 100 116 S 150 96, 160 104 S 200 132, 220 126 S 300 100, 330 104 S 400 110, 440 106" fill="none" stroke="#6fd3a8" strokeWidth="3" strokeLinecap="round" />
      <path className="path" d="M20 150 C 60 150, 90 140, 100 146 S 145 166, 160 158" fill="none" stroke="#ffb27a" strokeWidth="3" strokeLinecap="round" />
      <circle cx="440" cy="48" r="6" fill="#a4abff" />
      <circle cx="440" cy="106" r="6" fill="#6fd3a8" />
      <g stroke="#ffb27a" strokeWidth="3" strokeLinecap="round">
        <line x1="154" y1="152" x2="166" y2="164" />
        <line x1="166" y1="152" x2="154" y2="164" />
      </g>
    </svg>
  );
}

export default function Auth() {
  const { signIn, ended } = useSession();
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
      <section className="auth-intro" aria-label="About PersonaPilot">
        <span className="brand">
          <Mark size={30} />
          PersonaPilot
        </span>
        <p className="auth-headline">See where each kind of user gets stuck, before release.</p>
        <p>
          Simulated participants with different abilities and goals walk your journeys in a real browser. Every step is
          recorded with screenshots, and each problem is explained for a reviewer to accept or reject.
        </p>
        <Traces />
        <ul className="traces-key">
          <li>
            <i style={{ background: "#a4abff" }} /> First-time visitor: completed
          </li>
          <li>
            <i style={{ background: "#6fd3a8" }} /> Low vision: completed
          </li>
          <li>
            <i style={{ background: "#ffb27a" }} /> Impatient: gave up at step 2
          </li>
        </ul>
      </section>
      <div className="auth-panel">
      <div className="card auth-card">
        <p className="brand-dark">
          <Mark size={24} />
          PersonaPilot
        </p>
        <h1>{mode === "login" ? "Sign in" : "Create account"}</h1>
        <p className="muted">
          {mode === "login"
            ? "Welcome back. Results come from simulated participants, not real users."
            : "Create your own workspace, or join a colleague's with an invitation code."}
        </p>
        {ended && mode === "login" && (
          <p className="note info" role="status">
            Your session has ended. Sign in again to continue.
          </p>
        )}
        <form className="form" onSubmit={submit}>
          {mode === "register" && (
            <Field label="Your name">
              <input name="name" required maxLength={60} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
          )}
          <Field label="Email">
            <input type="email" name="email" required autoComplete="email" spellCheck={false} placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Field label="Password" hint={mode === "register" ? "At least 8 characters." : undefined}>
            <input
              type="password"
              name="password"
              required
              minLength={mode === "register" ? 8 : undefined}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          {mode === "register" && (
            <>
              <Field label="Invitation or setup code (optional)" hint="An invitation joins an existing workspace. The setup code claims a new server. Leave empty to create your own workspace when this server allows it.">
                <input name="invite" autoComplete="off" spellCheck={false} value={invite} onChange={(e) => setInvite(e.target.value)} />
              </Field>
              {!invite.trim() && (
                <Field label="Workspace name (optional)">
                  <input name="workspace" autoComplete="organization" maxLength={80} value={workspace} onChange={(e) => setWorkspace(e.target.value)} />
                </Field>
              )}
            </>
          )}
          <ErrorNote message={error} />
          <Busy className="button primary" busy={busy}>
            {mode === "login" ? "Sign in" : "Create account"}
          </Busy>
        </form>
        <p className="auth-switch">
          {mode === "login" ? "No account yet? " : "Already registered? "}
          <button className="link" onClick={() => setMode(mode === "login" ? "register" : "login")}>
            {mode === "login" ? "Create one" : "Sign in"}
          </button>
        </p>
      </div>
      </div>
    </main>
  );
}
