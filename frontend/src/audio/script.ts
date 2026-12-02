import type { Edition, Language, SectionKey } from "../types";
import type { VoiceInfo } from "./provider";

/** One thing the player reads: the intro, one story (with its section announcement if it opens a section), or the outro. */
export interface Part {
  text: string;
  lang: Language; // the language this text is actually written in (decides which voice reads it)
}

export interface Segment {
  kind: "intro" | "story" | "outro";
  parts: Part[];
  label: string; // shown while it is being read
  storyNumber: number | null; // 1-based, stories only
}

export const BCP47: Record<Language, string> = { en: "en-US", ta: "ta-IN", hi: "hi-IN" };

interface Strings {
  intro: (date: string, count: number) => string;
  source: (name: string) => string;
  outro: string;
  sections: Record<SectionKey, string>;
}

// Short fixed phrases, read aloud around the edition. The Tamil and Hindi wording should be reviewed by a native speaker.
const STRINGS: Record<Language, Strings> = {
  en: {
    intro: (date, n) => `Your daily edition. ${date}. ${n} ${n === 1 ? "story" : "stories"}.`,
    source: (name) => `From ${name}.`,
    outro: "That is the end of today's edition. Come back tomorrow for your next paper.",
    sections: { MAIN_STORY: "The main story.", YOUR_INTERESTS: "Your interests.", WHAT_CHANGED: "What changed today.", QUICK_READS: "Quick reads.", BEYOND_YOUR_BUBBLE: "Beyond your bubble." },
  },
  ta: {
    intro: (date, n) => `உங்கள் தினசரிப் பதிப்பு. ${date}. ${n} செய்திகள்.`,
    source: (name) => `ஆதாரம்: ${name}.`,
    outro: "இன்றைய பதிப்பு முடிந்தது. அடுத்த பதிப்புக்கு நாளை வாருங்கள்.",
    sections: { MAIN_STORY: "முக்கியச் செய்தி.", YOUR_INTERESTS: "உங்கள் ஆர்வங்கள்.", WHAT_CHANGED: "இன்று என்ன மாறியது.", QUICK_READS: "சுருக்கமான செய்திகள்.", BEYOND_YOUR_BUBBLE: "உங்கள் வட்டத்துக்கு அப்பால்." },
  },
  hi: {
    intro: (date, n) => `आपका दैनिक संस्करण। ${date}। ${n} खबरें।`,
    source: (name) => `स्रोत: ${name}।`,
    outro: "आज का संस्करण समाप्त हुआ। अगले संस्करण के लिए कल लौटिए।",
    sections: { MAIN_STORY: "मुख्य खबर।", YOUR_INTERESTS: "आपकी रुचियाँ।", WHAT_CHANGED: "आज क्या बदला।", QUICK_READS: "त्वरित खबरें।", BEYOND_YOUR_BUBBLE: "आपके दायरे से बाहर।" },
  },
};

const DATE_LOCALE: Record<Language, string> = { en: "en-US", ta: "ta-IN", hi: "hi-IN" };

/** The language the edition is really in: the requested one unless translation failed, then English. */
export function scriptLanguage(edition: Edition): Language {
  const requested = edition.language ?? "en";
  return requested !== "en" && (edition.translation_status === "ok" || edition.translation_status === "partial") ? requested : "en";
}

/** Turn an edition into what is read aloud: intro, then each story in section order, then the outro. Finite, like the paper. */
export function buildScript(edition: Edition): Segment[] {
  const lang = scriptLanguage(edition);
  const t = STRINGS[lang];
  const date = new Date(`${edition.edition_date}T12:00:00`).toLocaleDateString(DATE_LOCALE[lang], { weekday: "long", month: "long", day: "numeric" });
  const stories = edition.sections.flatMap((s) => s.stories.map((st, i) => ({ st, first: i === 0, section: s.section })));
  const segments: Segment[] = [{ kind: "intro", parts: [{ text: t.intro(date, stories.length), lang }], label: "Your daily edition", storyNumber: null }];

  stories.forEach(({ st, first, section }, i) => {
    const parts: Part[] = [];
    if (first) parts.push({ text: t.sections[section], lang });
    parts.push({ text: st.article.title.replace(/\s+/g, " ").trim(), lang: st.article.title_language ?? "en" }); // read in the language it is written in
    parts.push({ text: t.source(st.article.source_name), lang });
    if (st.summary) parts.push({ text: st.summary, lang: st.summary_language ?? "en" });
    segments.push({ kind: "story", parts, label: st.article.title, storyNumber: i + 1 });
  });

  segments.push({ kind: "outro", parts: [{ text: t.outro, lang }], label: "End of today's edition", storyNumber: null });
  return segments;
}

export const storyCount = (segments: Segment[]) => segments.filter((s) => s.kind === "story").length;

/** Split text into pieces of at most `max` characters, at sentence ends where possible.
 *  Browsers cut off long utterances (Chrome stops after ~15 s), so we speak in small pieces. */
export function chunkText(text: string, max = 180): string[] {
  const clean = text.replace(/\s+/g, " ").trim();
  if (!clean) return [];
  const sentences = clean.split(/(?<=[.!?।])\s+/);
  const chunks: string[] = [];
  let buf = "";
  const flush = () => {
    if (buf) chunks.push(buf);
    buf = "";
  };
  for (const s of sentences) {
    if (s.length > max) {
      flush();
      let line = "";
      for (const word of s.split(" ")) {
        if (line && line.length + word.length + 1 > max) {
          chunks.push(line);
          line = word;
        } else line = line ? `${line} ${word}` : word;
      }
      buf = line;
    } else if (buf && buf.length + s.length + 1 > max) {
      flush();
      buf = s;
    } else buf = buf ? `${buf} ${s}` : s;
  }
  flush();
  return chunks;
}

/** Best installed voice for a language, preferring on-device voices. null when the device has none. */
export function pickVoice(voices: VoiceInfo[], lang: Language): VoiceInfo | null {
  const matches = voices.filter((v) => v.lang.toLowerCase().replace("_", "-").split("-")[0] === lang);
  if (matches.length === 0) return null;
  const exact = matches.filter((v) => v.lang.toLowerCase() === BCP47[lang].toLowerCase());
  const pool = exact.length ? exact : matches;
  return pool.find((v) => v.local) ?? pool[0];
}

/** Languages this script needs a voice for that the device cannot provide. English is never reported: every
 *  speech engine has a default voice, and a wrong accent is better than silence. */
export function missingVoices(segments: Segment[], voices: VoiceInfo[]): Language[] {
  const needed = new Set<Language>(segments.flatMap((s) => s.parts.map((p) => p.lang)));
  return [...needed].filter((l) => l !== "en" && !pickVoice(voices, l));
}

/** Rough listening time in minutes (about 150 words a minute). */
export function estimateMinutes(segments: Segment[]): number {
  const words = segments.reduce((n, s) => n + s.parts.reduce((m, p) => m + p.text.split(/\s+/).filter(Boolean).length, 0), 0);
  return Math.max(1, Math.round(words / 150));
}
