import { useState } from "react";
import { useApp } from "../auth";

export default function Login() {
  const { login } = useApp();
  const [u, setU] = useState(""); const [p, setP] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const go = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { await login(u, p); } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  };
  return (
    <div className="h-full flex items-center justify-center bg-navy-900">
      <form onSubmit={go} className="card p-8 w-[380px] space-y-4">
        <div>
          <div className="text-2xl font-medium">Grievance<span className="text-teal-500">IQ</span></div>
          <div className="text-sm text-neutral-500">Consumer grievance intelligence · sign in</div>
        </div>
        <input className="inp" placeholder="Username" autoComplete="username" value={u} onChange={e => setU(e.target.value)} />
        <input className="inp" type="password" placeholder="Password" autoComplete="current-password" value={p} onChange={e => setP(e.target.value)} />
        {err && <div className="text-sm text-red-600">{err}</div>}
        <button className="btn w-full" disabled={busy || !u || !p}>{busy ? "Signing in…" : "Sign in"}</button>
        <div className="text-xs text-neutral-500">Roles: admin, supervisor, officer, analyst. Access is logged.</div>
      </form>
    </div>
  );
}
