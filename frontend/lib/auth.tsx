"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, setToken } from "./api";

export type Role = "super_admin" | "manager" | "executive" | "candidate";
export type User = { id: number; email: string; full_name: string; role: Role; daily_target: number | null };

type Ctx = {
  user: User | null;
  loading: boolean;
  login: (e: string, p: string) => Promise<User>;
  register: (body: Record<string, unknown>) => Promise<User>;
  setupAdmin: (body: Record<string, unknown>) => Promise<User>;
  logout: () => Promise<void>;
};
const AuthCtx = createContext<Ctx>({
  user: null, loading: true,
  login: async () => { throw new Error(); },
  register: async () => { throw new Error(); },
  setupAdmin: async () => { throw new Error(); },
  logout: async () => {},
});

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setToken(null);
    api.get<User>("/auth/me").then(setUser).catch(() => setUser(null)).finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const r = await api.post<{ token: string; user: User }>("/auth/login", { email, password });
    setUser(r.user);
    return r.user;
  }, []);

  const register = useCallback(async (body: Record<string, unknown>) => {
    const r = await api.post<{ token: string; user: User }>("/auth/register", body);
    setUser(r.user);
    return r.user;
  }, []);

  const setupAdmin = useCallback(async (body: Record<string, unknown>) => {
    const r = await api.post<{ token: string; user: User }>("/auth/setup", body);
    setUser(r.user);
    return r.user;
  }, []);

  const logout = useCallback(async () => {
    await api.post("/auth/logout").catch(() => {});
    setToken(null);
    setUser(null);
    window.location.href = "/login";
  }, []);

  return <AuthCtx.Provider value={{ user, loading, login, register, setupAdmin, logout }}>{children}</AuthCtx.Provider>;
}

export const useAuth = () => useContext(AuthCtx);
export const isManager = (u: User | null) => !!u && (u.role === "super_admin" || u.role === "manager");
export const homeFor = (r: Role) => (r === "candidate" ? "/portal" : r === "executive" ? "/dashboard" : "/admin");

export const ROLE_LABEL: Record<Role, string> = {
  super_admin: "Super Admin", manager: "Agency Manager", executive: "Executive", candidate: "Candidate",
};
