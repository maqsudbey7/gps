import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { ApiError, api, refreshOnce, tokens } from "../api/client";

export interface Me { id: string; email: string; full_name: string; role_code: string; organization_id: string | null; permissions: string[] }
interface Ctx {
  user: Me | null; ready: boolean; can(perm: string): boolean; can(perm: string): boolean;
  login(email: string, password: string, code?: string): Promise<void>;
  logout(): Promise<void>;
}
const AuthCtx = createContext<Ctx | null>(null);


export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);

  const loadMe = useCallback(async () => {
    setUser(await api<Me>("/auth/me"));
  }, []);

  useEffect(() => {
    (async () => {
      if (tokens.hasRefresh() && (await refreshOnce())) {
        try { await loadMe(); } catch { tokens.clear(); }
      }
      setReady(true);
    })();
  }, [loadMe]);

  const login = useCallback(async (email: string, password: string, code?: string) => {
    const d = await api<{ access_token: string; refresh_token: string }>("/auth/login", {
      method: "POST", body: JSON.stringify({ email, password, code: code || null }),
    });
    tokens.set(d.access_token, d.refresh_token);
    await loadMe();
  }, [loadMe]);

  const logout = useCallback(async () => {
    try { await api("/auth/logout", { method: "POST" }, false); } catch (e) { if (!(e instanceof ApiError)) throw e; }
    tokens.clear();
    setUser(null);
  }, []);

  return <AuthCtx.Provider value={{ user, ready, login, logout, can: (p: string) => !!user?.permissions.includes(p) }}>{children}</AuthCtx.Provider>;
}

export function useAuth() {
  const c = useContext(AuthCtx);
  if (!c) throw new Error("AuthProvider kerak");
  return c;
}
