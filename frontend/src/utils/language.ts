import type { TFn } from "../i18n";
import type { Language } from "../types";

export const LANGUAGES: { id: Language; english: string; native: string }[] = [
  { id: "en", english: "English", native: "English" },
  { id: "ta", english: "Tamil", native: "தமிழ்" },
  { id: "hi", english: "Hindi", native: "हिन्दी" },
];

export const languageName = (l: Language | undefined): string => LANGUAGES.find((x) => x.id === l)?.english ?? "English";

interface LabelInput {
  language?: Language;
  source?: "publisher" | "ai" | null;
  translatedBy?: "ai" | "sample" | null;
  failed?: boolean;
  requested?: Language;
  t?: TFn;
}

/** One plain line saying which language a summary is in, and whether it is publisher text, AI-written, or AI-translated. */
const identity: TFn = (x, v) => (v ? x.replace(/\{(\w+)\}/g, (m, k) => String(v[k] ?? m)) : x);

export function summaryLabel({ language = "en", source, translatedBy, failed, requested, t = identity }: LabelInput): string {
  const name = (l: Language | undefined) => t(languageName(l));
  if (language !== "en" && translatedBy) {
    if (translatedBy === "sample") return `${name(language)} · ${t("sample translation (demo)")}`;
    const origin = t(source === "publisher" ? "the publisher's text" : source === "ai" ? "an AI summary" : "the English summary");
    return `${name(language)} · ${t("AI-translated from {origin}", { origin })}`;
  }
  const base = source === "publisher" ? `${name("en")} · ${t("publisher's text")}` : source === "ai" ? `${name("en")} · ${t("AI-written")}` : name("en");
  return failed && requested && requested !== "en" ? `${base} · ${t("{name} translation unavailable right now", { name: name(requested) })}` : base;
}
