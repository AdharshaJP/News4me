import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { refreshSession, setAccessToken, setSessionExpiredHandler, api } from "../services/api";
import { authApi } from "../services/endpoints";
import type { User } from "../types";

interface AuthState {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (name: string, email: string, password: string, confirm: string) => Promise<User>;
  logout: () => Promise<void>;
  setUser: (u: User) => void;
  refreshUser: () => Promise<void>;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const qc = useQueryClient();

  const clear = useCallback(() => {
    setAccessToken(null);
    setUser(null);
    qc.clear(); // never leave one user's data cached for the next
  }, [qc]);

  // Restore the session from the httpOnly refresh cookie on first load.
  useEffect(() => {
    let alive = true;
    (async () => {
      const token = await refreshSession();
      if (token) {
        try {
          const me = await api.get<User>("/api/users/me");
          if (alive) setUser(me.data);
        } catch {
          setAccessToken(null);
        }
      }
      if (alive) setLoading(false);
    })();
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    setSessionExpiredHandler(clear);
    return () => setSessionExpiredHandler(null);
  }, [clear]);

  const value = useMemo<AuthState>(
    () => ({
      user,
      loading,
      setUser,
      login: async (email, password) => {
        const r = await authApi.login({ email, password });
        setAccessToken(r.access_token);
        setUser(r.user);
        return r.user;
      },
      register: async (name, email, password, confirm) => {
        const r = await authApi.register({ name, email, password, confirm_password: confirm });
        setAccessToken(r.access_token);
        setUser(r.user);
        return r.user;
      },
      logout: async () => {
        try {
          await authApi.logout();
        } finally {
          clear();
        }
      },
      refreshUser: async () => {
        const me = await api.get<User>("/api/users/me");
        setUser(me.data);
      },
    }),
    [user, loading, clear],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth must be used inside AuthProvider");
  return v;
}
