import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { useAuth } from "../context/AuthContext";
import type { Language } from "../types";
import { hi } from "./hi";
import { ta } from "./ta";

/**
 * Interface translations. Every visible string is written in English at the place it is used and looked up here by that
 * English text, so a missing translation shows the English instead of a blank or a key. Placeholders look like {name}.
 * Dictionaries are hand-written; they have not been reviewed by a native speaker yet (see the changelog).
 */
const TABLES: Record<Language, Record<string, string>> = { en: {}, ta, hi };
const STORAGE_KEY = "n4m-language";
export const LOCALES: Record<Language, string> = { en: "en-US", ta: "ta-IN", hi: "hi-IN" };

export type TFn = (text: string, vars?: Record<string, string | number>) => string;

/** Sentences the server writes in English around a name, e.g. "You follow AI". Matched here so they can be translated too. */
const PATTERNS: [RegExp, string, string[]][] = [
  [/^You follow this story: “(.+)”$/, "You follow this story: “{title}”", ["title"]],
  [/^You follow (.+)$/, "You follow {topic}", ["topic"]],
  [/^You've shown interest in (.+)$/, "You've shown interest in {topic}", ["topic"]],
  [/^It follows up on a story you read: “(.+)”$/, "It follows up on a story you read: “{title}”", ["title"]],
  [/^It is being reported by (\d+) outlets$/, "It is being reported by {n} outlets", ["n"]],
  [/^Only 1 recent story is from (.+) so far, so this edition is shorter\.$/, "Only 1 recent story is from {place} so far, so this edition is shorter.", ["place"]],
  [/^Only (\d+) recent stories are from (.+) so far, so this edition is shorter\.$/, "Only {n} recent stories are from {place} so far, so this edition is shorter.", ["n", "place"]],
  [/^There are no recent stories from (.+) yet\. Check back soon, or switch to Global\.$/, "There are no recent stories from {place} yet. Check back soon, or switch to Global.", ["place"]],
];

function fill(template: string, vars?: Record<string, string | number>): string {
  return vars ? template.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? String(vars[k]) : m)) : template;
}

export function translate(language: Language, text: string, vars?: Record<string, string | number>): string {
  const table = TABLES[language];
  const hit = table?.[text];
  if (hit !== undefined) return fill(hit, vars);
  if (language !== "en" && !vars) {
    for (const [re, key, names] of PATTERNS) {
      const m = text.match(re);
      if (m && table[key]) {
        const found: Record<string, string> = {};
        names.forEach((n, i) => (found[n] = n === "topic" || n === "place" ? translate(language, m[i + 1]) : m[i + 1]));
        return fill(table[key], found);
      }
    }
    // The one-line "Because ...; ..." fallback built from the same reasons.
    const because = text.match(/^Because (.+)\.$/);
    if (because) {
      const parts = because[1].split("; ").map((p) => translate(language, p.charAt(0).toUpperCase() + p.slice(1)));
      return fill(table["Because {reasons}."] ?? text, { reasons: parts.join("; ") });
    }
  }
  return fill(text, vars);
}

export function readStoredLanguage(): Language {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    return v === "ta" || v === "hi" ? v : "en";
  } catch {
    return "en";
  }
}

const LanguageCtx = createContext<Language>("en");
const GuestLanguageCtx = createContext<(l: Language) => void>(() => undefined);

/** The signed-in reader's language wins; signed-out pages use the last choice made on this device. */
export function LanguageProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [guest, setGuest] = useState<Language>(readStoredLanguage);
  const language: Language = user?.language ?? guest;
  useEffect(() => {
    document.documentElement.lang = language;
    try {
      localStorage.setItem(STORAGE_KEY, language);
    } catch {
      /* storage may be blocked; the language still applies for this session */
    }
  }, [language]);
  return (
    <GuestLanguageCtx.Provider value={setGuest}>
      <LanguageCtx.Provider value={language}>{children}</LanguageCtx.Provider>
    </GuestLanguageCtx.Provider>
  );
}

/** Lets a signed-out visitor pick a language; signed-in readers change it in Settings. */
export function useGuestLanguage(): (l: Language) => void {
  return useContext(GuestLanguageCtx);
}

export function useLanguage(): Language {
  return useContext(LanguageCtx);
}

export function useT(): TFn {
  const language = useLanguage();
  return useCallback<TFn>((text, vars) => translate(language, text, vars), [language]);
}

/** Dates in the reader's language ("गुरुवार · 5 नवंबर 2026"). */
export function useDateLine(): (iso: string) => string {
  const language = useLanguage();
  return useMemo(
    () => (iso: string) => {
      const d = new Date(`${iso}T12:00:00`);
      const locale = LOCALES[language];
      const weekday = d.toLocaleDateString(locale, { weekday: "long" });
      const rest = d.toLocaleDateString(locale, { month: "long", day: "numeric", year: "numeric" });
      return `${weekday} · ${rest}`;
    },
    [language],
  );
}

/** "5 min ago", "yesterday" and so on, in the reader's language. */
export function useAgo(): (iso: string) => string {
  const t = useT();
  return useCallback(
    (iso: string) => {
      const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
      if (mins < 1) return t("just now");
      if (mins < 60) return t("{n} min ago", { n: mins });
      const hrs = Math.round(mins / 60);
      if (hrs < 24) return t("{n}h ago", { n: hrs });
      const days = Math.round(hrs / 24);
      return days === 1 ? t("yesterday") : t("{n} days ago", { n: days });
    },
    [t],
  );
}

/** "Printed 8:00 AM" / "Reprint 2:15 PM". */
export function useVersionLabel(): (kind: "printed" | "reprint", generatedAt: string) => string {
  const language = useLanguage();
  const t = useT();
  return useCallback(
    (kind, generatedAt) => {
      const time = new Date(generatedAt).toLocaleTimeString(LOCALES[language], { hour: "numeric", minute: "2-digit" });
      return t(kind === "printed" ? "Printed {time}" : "Reprint {time}", { time });
    },
    [language, t],
  );
}
