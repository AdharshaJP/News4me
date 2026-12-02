import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LanguagePicker } from "../components/LanguagePicker";
import { TranslationNotice } from "../components/SummaryNote";
import { InterestStory, MainStory } from "../components/StoryViews";
import { WhatChangedBlock } from "../components/WhatChangedBlock";
import { AppearanceProvider } from "../context/AppearanceContext";
import { ArticlePage } from "../pages/ArticlePage";
import { NewspaperPage } from "../pages/NewspaperPage";
import type { ArticleDetail, Edition, Language, Story } from "../types";
import { summaryLabel } from "../utils/language";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { makeEdition, renderWithProviders, story, user } from "./utils";

const read = (rel: string) => readFileSync(resolve(__dirname, rel), "utf8");
const css = read("../index.css");
const html = read("../../index.html");
const tailwind = read("../../tailwind.config.js");

const auth = vi.hoisted(() => ({ language: "en" as string, setUser: vi.fn() }));
vi.mock("../context/AuthContext", () => ({
  useAuth: () => ({ user: { ...user, language: auth.language }, setUser: auth.setUser, refreshUser: vi.fn() }),
}));
vi.mock("../services/endpoints", () => ({
  userApi: { setLanguage: vi.fn() },
  editionApi: { today: vi.fn(), regenerate: vi.fn() },
  geoApi: { countries: vi.fn().mockResolvedValue([]) },
  prefApi: { setBudget: vi.fn().mockResolvedValue({}) },
  savedApi: { ids: vi.fn().mockResolvedValue([]), save: vi.fn(), unsave: vi.fn() },
  interactionApi: { record: vi.fn().mockResolvedValue({}) },
  threadApi: { articleIds: vi.fn().mockResolvedValue({}), follow: vi.fn(), unfollow: vi.fn() },
  newsApi: { detail: vi.fn() },
}));
vi.mock("../services/api", () => ({
  errorMessage: (e: { message?: string }) => e?.message ?? "Something went wrong.",
  api: { put: vi.fn().mockResolvedValue({ data: {} }) },
}));

import { editionApi, newsApi, userApi } from "../services/endpoints";

const h = { isSaved: () => false, onSave: vi.fn(), reactions: {}, onReact: vi.fn() };
const translated = (over: Partial<Story> = {}): Story =>
  story("MAIN_STORY", "Lumen Labs opens Atlas-2 registration", {
    summary: "லூமென் லேப்ஸ் Atlas-2 பதிவைத் திறந்தது.", why_it_matters: "இது விலையை நிர்ணயிக்கிறது.",
    summary_language: "ta", translated_by: "sample", summary_source: "publisher", ...over,
  });

beforeEach(() => {
  vi.clearAllMocks();
  auth.language = "en";
  vi.mocked(editionApi.today).mockImplementation(async (b) => ({ ...makeEdition(b ?? 10), edition_date: "2026-10-02" }));
});

describe("summary label", () => {
  const cases: [Parameters<typeof summaryLabel>[0], string][] = [
    [{ language: "en", source: "publisher" }, "English · publisher's text"],
    [{ language: "en", source: "ai" }, "English · AI-written"],
    [{ language: "en", source: null }, "English"],
    [{}, "English"],
    [{ language: "ta", source: "publisher", translatedBy: "ai" }, "Tamil · AI-translated from the publisher's text"],
    [{ language: "hi", source: "ai", translatedBy: "ai" }, "Hindi · AI-translated from an AI summary"],
    [{ language: "hi", source: null, translatedBy: "ai" }, "Hindi · AI-translated from the English summary"],
    [{ language: "ta", source: "publisher", translatedBy: "sample" }, "Tamil · sample translation (demo)"],
    [{ language: "en", source: "publisher", failed: true, requested: "hi" }, "English · publisher's text · Hindi translation unavailable right now"],
    [{ language: "en", source: "ai", failed: true, requested: "ta" }, "English · AI-written · Tamil translation unavailable right now"],
    [{ language: "en", source: "publisher", failed: true, requested: "en" }, "English · publisher's text"],
  ];
  it.each(cases)("%j", (input, expected) => expect(summaryLabel(input)).toBe(expected));
});

describe("story cards", () => {
  it("tag translated text with its language and say plainly how it was produced", () => {
    renderWithProviders(<MainStory story={translated()} h={h} />);
    const card = screen.getByTestId("main-story");
    expect(within(card).getByText("லூமென் லேப்ஸ் Atlas-2 பதிவைத் திறந்தது.")).toHaveAttribute("lang", "ta");
    expect(within(card).getByText(/இது விலையை நிர்ணயிக்கிறது/)).toHaveAttribute("lang", "ta");
    expect(within(card).getByTestId("summary-note")).toHaveTextContent("Tamil · sample translation (demo)");
    expect(within(card).getByRole("heading", { level: 3 })).toHaveTextContent("Lumen Labs opens Atlas-2 registration"); // headline untouched
    expect(within(card).getByRole("link", { name: /read original/i })).toHaveAttribute("href", expect.stringMatching(/^https:/));
  });

  it("label AI translations as AI-translated", () => {
    renderWithProviders(<InterestStory story={translated({ translated_by: "ai", summary_language: "hi" })} h={h} />);
    expect(screen.getByTestId("summary-note")).toHaveTextContent("Hindi · AI-translated from the publisher's text");
  });

  it("show English with a plain note when the translation failed", () => {
    auth.language = "ta";
    const s = story("MAIN_STORY", "Failed card", { summary: "English summary.", summary_source: "publisher", summary_language: "en", translation_failed: true });
    renderWithProviders(<MainStory story={s} h={h} />);
    expect(screen.getByText("English summary.")).toHaveAttribute("lang", "en");
    expect(screen.getByTestId("summary-note")).toHaveTextContent("English · publisher's text · Tamil translation unavailable right now");
  });

  it("make no claim about the source when it is unknown (older editions)", () => {
    const s = story("MAIN_STORY", "Old card", { summary: "Old summary.", summary_source: null });
    renderWithProviders(<MainStory story={s} h={h} />);
    expect(screen.getByTestId("summary-note")).toHaveTextContent(/^English$/);
  });

  it("label a translated What Changed card as a whole", () => {
    const s = story("WHAT_CHANGED", "Orbital Dynamics delays flyby", {
      translated_by: "sample",
      what_changed: { previous_article_id: "x", previous_title: "Earlier", yesterday: "முன்பு.", today: "இன்று.", new: "புதியது.", still_unclear: "", ai_generated: false, language: "ta" },
    });
    renderWithProviders(<WhatChangedBlock story={s} h={h} />);
    expect(screen.getByText("புதியது.")).toHaveAttribute("lang", "ta");
    expect(screen.getByTestId("change-language-note")).toHaveTextContent("Tamil · sample translation (demo)");
  });
});

describe("translation notice", () => {
  const ed = (language: Language, status: Edition["translation_status"]): Edition => ({ ...makeEdition(), language, translation_status: status });
  it("explains partial and unavailable translations in plain words", () => {
    const { unmount } = renderWithProviders(<TranslationNotice edition={ed("hi", "unavailable")} />);
    expect(screen.getByTestId("translation-notice")).toHaveTextContent("The Hindi translation isn't available right now, so summaries are shown in English.");
    unmount();
    renderWithProviders(<TranslationNotice edition={ed("ta", "partial")} />);
    expect(screen.getByTestId("translation-notice")).toHaveTextContent("Some summaries are shown in English because their Tamil translation isn't available right now.");
  });
  it("is silent for English readers and fully translated editions", () => {
    for (const e of [ed("en", "off"), ed("ta", "ok"), ed("en", "unavailable")]) {
      const { unmount } = renderWithProviders(<TranslationNotice edition={e} />);
      expect(screen.queryByTestId("translation-notice")).not.toBeInTheDocument();
      unmount();
    }
  });
});

describe("language picker", () => {
  it("shows the current language and saves a change to the account", async () => {
    const updated = { ...user, language: "ta" as const };
    vi.mocked(userApi.setLanguage).mockResolvedValue(updated);
    renderWithProviders(<LanguagePicker />);
    expect(screen.getByRole("radio", { name: /English/ })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByText("தமிழ்")).toHaveAttribute("lang", "ta");
    expect(screen.getByText("हिन्दी")).toHaveAttribute("lang", "hi");
    await userEvent.click(screen.getByRole("radio", { name: /தமிழ்/ }));
    await waitFor(() => expect(userApi.setLanguage).toHaveBeenCalledWith("ta"));
    expect(auth.setUser).toHaveBeenCalledWith(updated);
  });

  it("does nothing when you pick the language you already have", async () => {
    renderWithProviders(<LanguagePicker />);
    await userEvent.click(screen.getByRole("radio", { name: /English/ }));
    expect(userApi.setLanguage).not.toHaveBeenCalled();
  });

  it("shows a plain error and keeps the old choice when saving fails", async () => {
    vi.mocked(userApi.setLanguage).mockRejectedValue(new Error("We couldn't reach the server."));
    renderWithProviders(<LanguagePicker />);
    await userEvent.click(screen.getByRole("radio", { name: /हिन्दी/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn't reach the server.");
    expect(auth.setUser).not.toHaveBeenCalled();
  });
});

describe("front page in another language", () => {
  it("renders translated cards with labels and the unavailable notice, never a blank page", async () => {
    auth.language = "hi";
    const base = makeEdition();
    vi.mocked(editionApi.today).mockResolvedValue({
      ...base, language: "hi", translation_status: "partial",
      sections: base.sections.map((sec, i) => ({
        ...sec,
        stories: sec.stories.map((st) => (i === 0
          ? { ...st, summary: "हिंदी सारांश।", summary_language: "hi", translated_by: "sample", summary_source: "publisher" }
          : { ...st, summary_language: "en", translation_failed: true, summary_source: "publisher" })),
      })),
    });
    renderWithProviders(<AppearanceProvider><NewspaperPage /></AppearanceProvider>);
    const main = await screen.findByTestId("main-story");
    expect(within(main).getByText("हिंदी सारांश।")).toHaveAttribute("lang", "hi");
    expect(screen.getByTestId("translation-notice")).toHaveTextContent(/Some summaries are shown in English because their Hindi translation/);
    expect(within(screen.getAllByTestId("interest-story")[0]).getByTestId("summary-note")).toHaveTextContent("Hindi translation unavailable right now");
    expect(screen.getByTestId("end-of-edition")).toBeInTheDocument();
  });
});

describe("article page", () => {
  const detail = (over: Partial<ArticleDetail> = {}): ArticleDetail => ({
    id: "a1", title: "Lumen Labs unveils Atlas-2", description: null, source_name: "Harbor Wire", url: "https://example.com/a1", image_url: null,
    category: "technology", published_at: new Date().toISOString(), coverage_count: 1, author: null, ai_summary: "Summary text.", summary_is_ai: false,
    topics: [], reasons: [], related: [], other_coverage: [], is_saved: false, reaction: null, thread: null, ...over,
  });
  const renderArticle = () => renderWithProviders(<Routes><Route path="/app/article/:id" element={<ArticlePage />} /></Routes>, "/app/article/a1");

  it("labels a translated summary and keeps the original link", async () => {
    auth.language = "ta";
    vi.mocked(newsApi.detail).mockResolvedValue(detail({ ai_summary: "தமிழ் சுருக்கம்.", summary_language: "ta", summary_translated_by: "ai" }));
    renderArticle();
    expect(await screen.findByText("தமிழ் சுருக்கம்.")).toHaveAttribute("lang", "ta");
    expect(screen.getByTestId("summary-note")).toHaveTextContent("Tamil · AI-translated from the publisher's text");
    expect(screen.getByRole("link", { name: /read original article/i })).toHaveAttribute("href", "https://example.com/a1");
  });

  it("falls back to English with a note when translation fails", async () => {
    auth.language = "hi";
    vi.mocked(newsApi.detail).mockResolvedValue(detail({ summary_translation_failed: true }));
    renderArticle();
    expect(await screen.findByText("Summary text.")).toHaveAttribute("lang", "en");
    expect(screen.getByText(/The Hindi translation isn't available right now, so this summary is shown in English/)).toBeInTheDocument();
  });
});

describe("Tamil and Devanagari typography in every theme", () => {
  const themes = ["classic", "evening", "sepia", "modern", "contrast"];

  it("defines Noto and platform Indic font fallbacks once, shared by all themes", () => {
    for (const family of ["Noto Serif Tamil", "Noto Serif Devanagari", "Noto Sans Tamil", "Noto Sans Devanagari", "Nirmala UI"]) {
      expect(css).toContain(`"${family}"`);
    }
  });

  it.each(themes)("%s theme font stacks end with Indic fallbacks", (theme) => {
    const block = css.split("}").find((b) => b.includes(`[data-theme="${theme}"] {`));
    expect(block, theme).toBeTruthy();
    const head = block!.match(/--font-headline:([^;]+);/)![1];
    const body = block!.match(/--font-body:([^;]+);/)![1];
    expect(head).toContain("var(--font-indic-");
    expect(body).toContain("var(--font-indic-");
  });

  it("loads the Tamil and Devanagari webfonts, and the UI sans stack falls back to them too", () => {
    for (const f of ["Noto+Sans+Tamil", "Noto+Serif+Tamil", "Noto+Sans+Devanagari", "Noto+Serif+Devanagari"]) expect(html).toContain(f);
    expect(tailwind).toContain("var(--font-indic-sans)");
  });

  it("removes letter-spacing, upper-casing and fake italics, and adds line height, for translated text", () => {
    const rule = css.slice(css.indexOf(":lang(ta),"), css.indexOf("}", css.indexOf(":lang(ta),")));
    for (const decl of ["letter-spacing: normal", "text-transform: none", "font-style: normal", "line-height: 1.85"]) expect(rule).toContain(decl);
    expect(rule).toContain(":lang(hi)");
  });
});
