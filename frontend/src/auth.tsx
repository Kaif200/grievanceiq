import { createContext, useContext, useEffect, useState } from "react";
import { api, setToken, getToken } from "./api";

type User = { username: string; role: string } | null;
type Scope = { period: string; asof: string };
const Ctx = createContext<any>(null);
export const useApp = () => useContext(Ctx);

const DEFAULT_ASOF: Record<string, string> = { val: "2026-01-20T12:00", test: "2026-03-15T12:00", live: "" };

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User>(null);
  const [ready, setReady] = useState(false);
  const [scope, setScope] = useState<Scope>({ period: "val", asof: DEFAULT_ASOF.val });
  useEffect(() => {
    if (getToken()) api("/api/auth/me").then(setUser).catch(() => setToken(null)).finally(() => setReady(true));
    else setReady(true);
  }, []);
  const login = async (username: string, password: string) => {
    const r = await api("/api/auth/login", { body: { username, password } });
    setToken(r.token); setUser(r.user);
  };
  const logout = async () => { try { await api("/api/auth/logout", { method: "POST", body: {} }); } catch {} setToken(null); setUser(null); };
  const setPeriod = (period: string) => setScope({ period, asof: DEFAULT_ASOF[period] ?? "" });
  return <Ctx.Provider value={{ user, ready, login, logout, scope, setScope, setPeriod }}>{children}</Ctx.Provider>;
}
