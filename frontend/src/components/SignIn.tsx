"use client";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import { useApp } from "@/lib/store";

export function SignIn() {
  const app = useApp();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (f: () => Promise<Parameters<typeof app.signIn>[0]>) => {
    setBusy(true); setError(null);
    try { await app.signIn(await f()); } catch (e) { setError(e instanceof ApiError ? e.message : "Could not reach the server."); setBusy(false); }
  };

  return (
    <div className="signin">
      <div data-cam="1.25" className="hero">
        <div className="mono up mb-3.5">STACK 2026 · Choco Munchacho</div>
        <h1>Study from <i>your</i> notes.<br />Find the step you&apos;re <i>missing</i>.</h1>
        <p>
          Mindster answers from the PDFs you upload and cites the exact page. When an answer goes wrong, it checks the ideas
          underneath, up to three short questions, and saves what it finds.
        </p>
      </div>
      <form data-cam="1" className="login glass" onSubmit={e => { e.preventDefault(); run(() => api.login(email, password)); }}>
        <h2>Sign in</h2>
        <div className="muted text-[13px]">Your courses stay private to your account.</div>
        <label htmlFor="email">Email</label>
        <input id="email" className="inp" type="email" placeholder="you@student.ac.id" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} required />
        <label htmlFor="pw">Password</label>
        <input id="pw" className="inp" type="password" placeholder="••••••••" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} required />
        <button className="btn mt-4 w-full !py-[11px]" disabled={busy}>Sign in</button>
        {error && <p role="alert" className="mt-3 text-sm text-pop">{error}</p>}
        <div className="or">or try the demo</div>
        <div className="demos">
          <button type="button" className="btn ghost" disabled={busy} onClick={() => run(() => api.demo("a"))}>Demo · Student A</button>
          <button type="button" className="btn ghost" disabled={busy} onClick={() => run(() => api.demo("b"))}>Demo · Student B</button>
        </div>
        <div className="mono mt-3">Demo accounts come with the Calculus I pack already loaded.</div>
      </form>
    </div>
  );
}
