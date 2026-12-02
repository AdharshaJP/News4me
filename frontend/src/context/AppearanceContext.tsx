import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useAuth } from "./AuthContext";
import { api } from "../services/api";
import type { Appearance, User } from "../types";

export const DEFAULT_APPEARANCE: Appearance = { theme: "classic", layout: "broadsheet", text_size: "medium" };
const STORAGE_KEY = "n4m-appearance";

const THEMES: Appearance["theme"][] = ["classic", "evening", "sepia", "modern", "contrast"];
const LAYOUTS: Appearance["layout"][] = ["broadsheet", "magazine", "compact", "reader"];
const SIZES: Appearance["text_size"][] = ["small", "medium", "large"];

/** Accept only known values, so stale or tampered storage can never break the page. */
export function sanitize(raw: unknown): Appearance {
  const r = (raw && typeof raw === "object" ? raw : {}) as Partial<Appearance>;
  return {
    theme: THEMES.includes(r.theme as never) ? (r.theme as Appearance["theme"]) : DEFAULT_APPEARANCE.theme,
    layout: LAYOUTS.includes(r.layout as never) ? (r.layout as Appearance["layout"]) : DEFAULT_APPEARANCE.layout,
    text_size: SIZES.includes(r.text_size as never) ? (r.text_size as Appearance["text_size"]) : DEFAULT_APPEARANCE.text_size,
  };
}

export function readStored(): Appearance {
  try {
    return sanitize(JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null"));
  } catch {
    return DEFAULT_APPEARANCE;
  }
}

export function applyToDocument(a: Appearance) {
  const el = document.documentElement;
  el.dataset.theme = a.theme;
  el.dataset.textSize = a.text_size;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", a.theme === "evening" ? "#0F1726" : "#EFECE3");
}

interface Ctx {
  appearance: Appearance;
  update: (patch: Partial<Appearance>) => void;
  reset: () => void;
}
const AppearanceCtx = createContext<Ctx | null>(null);

export function AppearanceProvider({ children }: { children: ReactNode }) {
  const { user, setUser } = useAuth();
  const [appearance, setAppearance] = useState<Appearance>(readStored);

  useEffect(() => applyToDocument(appearance), [appearance]);

  // The account's saved choice wins once we know who is signed in (so it follows you across devices).
  const serverValue = user?.appearance;
  useEffect(() => {
    if (serverValue) {
      const next = sanitize(serverValue);
      setAppearance(next);
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } catch {
        /* storage may be blocked; the choice still applies for this session */
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.id]);

  const persist = useCallback(
    (next: Appearance) => {
      setAppearance(next);
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
      } catch {
        /* ignore */
      }
      if (user) {
        api
          .put<User>("/api/users/me/appearance", next)
          .then((r) => setUser(r.data))
          .catch(() => undefined); // the local choice stays applied even if syncing fails
      }
    },
    [user, setUser],
  );

  const value = useMemo<Ctx>(
    () => ({
      appearance,
      update: (patch) => persist(sanitize({ ...appearance, ...patch })),
      reset: () => persist(DEFAULT_APPEARANCE),
    }),
    [appearance, persist],
  );
  return <AppearanceCtx.Provider value={value}>{children}</AppearanceCtx.Provider>;
}

export function useAppearance(): Ctx {
  const v = useContext(AppearanceCtx);
  if (!v) throw new Error("useAppearance must be used inside AppearanceProvider");
  return v;
}
