import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ReportPage } from "../pages/ReportPage";
import type { WeeklyReport } from "../types";
import { renderWithProviders, user } from "./utils";

const auth = vi.hoisted(() => ({ language: "en" as string }));
vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ user: { ...user, language: auth.language } }) }));
vi.mock("../services/endpoints", () => ({ reportApi: { weekly: vi.fn() } }));
vi.mock("../services/api", () => ({ errorMessage: (e: { message?: string }, fallback?: string) => e?.message ?? fallback ?? "Something went wrong." }));

import { reportApi } from "../services/endpoints";

const full = (over: Partial<WeeklyReport> = {}): WeeklyReport => ({
  period_start: "2026-10-05", period_end: "2026-10-11", status: "ok", opened: 9, min_required: 5, message: null,
  reading: {
    headline: "Your reading was spread across 3 topics, led by Technology (4 stories).",
    topics: [{ topic: "Technology", count: 4, amount: "a good share" }, { topic: "Startups", count: 2, amount: "some" }, { topic: "Science", count: 1, amount: "some" }],
  },
  shifts: {
    headline: "Here is what changed compared with last week.",
    items: [
      { topic: "Sports", direction: "dropped", this_week: 0, last_week: 3, text: "You read no Sports this week, after 3 stories the week before." },
      { topic: "Technology", direction: "new", this_week: 4, last_week: 0, text: "Technology is new in your reading this week (4 stories)." },
    ],
  },
  edition: {
    headline: "Across 5 editions you opened, we printed 33 stories.", editions: 5, stories: 33, followed_topics: ["Technology", "AI"],
    drivers: [
      { kind: "followed_story", count: 1, text: "1 story came from ongoing stories you follow." },
      { kind: "followed_topic", count: 11, text: "11 stories came from topics you follow." },
      { kind: "beyond_bubble", count: 3, text: "3 stories were beyond your usual topics, included because they were significant." },
    ],
  },
  sources: { headline: "You read stories from 4 different outlets, a wide spread.", outlets: 4, verdict: "wide", top: [{ name: "Harbor Wire", count: 3 }, { name: "Deccan Dispatch", count: 1 }] },
  blind_spots: {
    headline: "Blind spots", note: "These are topics with big stories in your editions that you opened less than usual. You may have good reasons to skip them, and nothing here changes your edition.",
    items: [{
      topic: "World", shown: 2, opened: 0, text: "2 big stories about World appeared in your editions and you opened none of them.",
      examples: [{ id: "w1", title: "Six nations sign trade corridor deal", source_name: "Meridian Post" }, { id: "w2", title: "Ceasefire talks resume", source_name: "Northlight Times" }],
    }],
  },
  ...over,
});

beforeEach(() => {
  vi.clearAllMocks();
  auth.language = "en";
});

describe("weekly report", () => {
  it("shows every section in plain words, with the week's dates", async () => {
    vi.mocked(reportApi.weekly).mockResolvedValue(full());
    renderWithProviders(<ReportPage />);
    expect(await screen.findByRole("heading", { level: 1, name: "Your week in reading" })).toBeInTheDocument();
    expect(screen.getByText("October 5 to October 11")).toBeInTheDocument();
    const names = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(names).toEqual(["What you read", "How your reading shifted", "What shaped your editions", "Where it came from", "Blind spots", "It's yours to change"]);

    const topics = within(screen.getByTestId("reading-topics"));
    expect(topics.getByText("4 stories · a good share")).toBeInTheDocument();
    expect(topics.getByText("1 story · some")).toBeInTheDocument(); // singular is correct
    expect(screen.getByText("You read no Sports this week, after 3 stories the week before.")).toBeInTheDocument();
    expect(within(screen.getByTestId("drivers")).getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByText(/Topics you follow that appeared most: Technology, AI\./)).toBeInTheDocument();
    expect(within(screen.getByTestId("sources")).getByText("Harbor Wire")).toBeInTheDocument();
  });

  it("never shows a score, percentage or decimal number", async () => {
    vi.mocked(reportApi.weekly).mockResolvedValue(full());
    renderWithProviders(<ReportPage />);
    await screen.findByRole("heading", { level: 1 });
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/%|score|\b\d+\.\d+\b/i);
  });

  it("names blind spots gently, links to the unopened stories, and says nothing changes by itself", async () => {
    vi.mocked(reportApi.weekly).mockResolvedValue(full());
    renderWithProviders(<ReportPage />);
    const list = await screen.findByTestId("blind-spots");
    expect(within(list).getByText("2 big stories about World appeared in your editions and you opened none of them.")).toBeInTheDocument();
    expect(within(list).getByRole("link", { name: "Six nations sign trade corridor deal" })).toHaveAttribute("href", "/app/article/w1");
    expect(screen.getByTestId("blind-note")).toHaveTextContent(/may have good reasons to skip them, and nothing here changes your edition/);
    expect(screen.queryByText(/should|must|you need to|failing/i)).not.toBeInTheDocument(); // no scolding
  });

  it("says plainly when there are no blind spots", async () => {
    vi.mocked(reportApi.weekly).mockResolvedValue(full({ blind_spots: { headline: "No blind spots this week", note: "No blind spots this week: you opened stories across the big topics in your editions.", items: [] } }));
    renderWithProviders(<ReportPage />);
    expect(await screen.findByRole("region", { name: "Blind spots" })).toHaveTextContent("No blind spots this week");
    expect(screen.queryByTestId("blind-spots")).not.toBeInTheDocument();
  });

  it("is honest when last week is too thin to compare, and when nothing shifted", async () => {
    vi.mocked(reportApi.weekly).mockResolvedValue(full({ shifts: { headline: "There isn't enough reading from last week to compare with yet.", items: [] } }));
    const { unmount } = renderWithProviders(<ReportPage />);
    expect(await screen.findByText("There isn't enough reading from last week to compare with yet.")).toBeInTheDocument();
    expect(screen.queryByTestId("shifts")).not.toBeInTheDocument();
    unmount();
    vi.mocked(reportApi.weekly).mockResolvedValue(full({ shifts: { headline: "Your reading was steady compared with last week.", items: [] } }));
    renderWithProviders(<ReportPage />);
    expect(await screen.findByText("Your reading was steady compared with last week.")).toBeInTheDocument();
  });

  it("leaves out sections it has no data for instead of showing empty boxes", async () => {
    vi.mocked(reportApi.weekly).mockResolvedValue(full({ edition: null, blind_spots: null, sources: null }));
    renderWithProviders(<ReportPage />);
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("region", { name: "What shaped your editions" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Blind spots" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Where it came from" })).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "What you read" })).toBeInTheDocument();
  });

  it("explains 'not enough reading yet' and points back to the edition", async () => {
    vi.mocked(reportApi.weekly).mockResolvedValue({
      period_start: "2026-10-05", period_end: "2026-10-11", status: "not_enough", opened: 3, min_required: 5,
      message: "Open a few more stories and your report will fill in. You've opened 3 this week, and we need at least 5.",
      reading: null, shifts: null, edition: null, sources: null, blind_spots: null,
    });
    renderWithProviders(<ReportPage />);
    const box = await screen.findByTestId("not-enough");
    expect(box).toHaveTextContent("Not enough reading yet");
    expect(box).toHaveTextContent("You've opened 3 this week, and we need at least 5.");
    expect(within(box).getByRole("link", { name: /open today's edition/i })).toHaveAttribute("href", "/app");
    expect(screen.queryByRole("region", { name: "What you read" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: /what news4me knows about you/i })).toBeInTheDocument(); // controls are always reachable
  });

  it("links to the controls that change what the paper does", async () => {
    vi.mocked(reportApi.weekly).mockResolvedValue(full());
    renderWithProviders(<ReportPage />);
    const controls = await screen.findByRole("region", { name: "Your controls" });
    expect(within(controls).getByRole("link", { name: "What News4me knows about you" })).toHaveAttribute("href", "/app/profile");
    expect(within(controls).getByRole("link", { name: /settings/i })).toHaveAttribute("href", "/app/preferences");
    expect(controls).toHaveTextContent("Nothing in this report changes your newspaper by itself");
  });

  it("tells Tamil and Hindi readers the report is English for now, and no one else", async () => {
    vi.mocked(reportApi.weekly).mockResolvedValue(full());
    auth.language = "ta";
    const { unmount } = renderWithProviders(<ReportPage />);
    expect(await screen.findByText("The headings are translated, but the sentences in this report are still written in English for now.")).toBeInTheDocument();
    unmount();
    auth.language = "en";
    renderWithProviders(<ReportPage />);
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByText("The headings are translated, but the sentences in this report are still written in English for now.")).not.toBeInTheDocument();
  });

  it("shows a retryable error instead of a blank page", async () => {
    vi.mocked(reportApi.weekly).mockRejectedValueOnce(new Error("We couldn't reach the server.")).mockResolvedValue(full());
    renderWithProviders(<ReportPage />);
    expect(await screen.findByText("We couldn't reach the server.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(await screen.findByRole("heading", { level: 1, name: "Your week in reading" })).toBeInTheDocument();
  });
});
