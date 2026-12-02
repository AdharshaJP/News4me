import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FollowButton, FollowPhraseButton } from "../components/FollowButton";
import { WhatChangedBlock } from "../components/WhatChangedBlock";
import { ThreadPage, ThreadsPage } from "../pages/ThreadPages";
import type { ThreadDetail, ThreadSummary } from "../types";
import { renderWithProviders, story } from "./utils";

vi.mock("../services/endpoints", () => ({
  threadApi: { list: vi.fn(), detail: vi.fn(), articleIds: vi.fn(), follow: vi.fn(), unfollow: vi.fn() },
}));
vi.mock("../services/api", () => ({ errorMessage: (e: { message?: string }) => e?.message ?? "Something went wrong." }));

import { threadApi } from "../services/endpoints";

const art = (id: string, title: string, iso: string) => ({
  id, title, description: null, source_name: "Harbor Wire", url: `https://example.com/${id}`, image_url: null,
  category: "technology", published_at: iso, coverage_count: 1,
});
const summary: ThreadSummary = {
  id: "t1", title: "Lumen Labs", last_updated: new Date(Date.now() - 3 * 3600_000).toISOString(), article_count: 3,
  latest_article: art("a3", "Lumen Labs opens Atlas-2 registration", new Date().toISOString()),
  open_questions: ["International availability."], has_new: true, followed_at: "2026-10-01T00:00:00Z",
};
const detail: ThreadDetail = {
  ...summary,
  header: { article: summary.latest_article, note: { yesterday: "Lumen Labs announced Atlas-2.", today: "Registration opened.", new: "Pricing was published.", still_unclear: "International availability.", ai_generated: false } },
  timeline: [
    { article: summary.latest_article, note: { yesterday: "", today: "", new: "Pricing was published.", still_unclear: "", ai_generated: false }, significant: true, is_new: true },
    { article: art("a2", "Lumen Labs unveils Atlas-2", "2026-09-30T10:00:00Z"), note: null, significant: false, is_new: false },
    { article: art("a1", "Lumen Labs teases Atlas-2", "2026-09-29T10:00:00Z"), note: null, significant: false, is_new: false },
  ],
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(threadApi.articleIds).mockResolvedValue({});
});

describe("follow button", () => {
  it("follows a story, confirms plainly, then shows Following", async () => {
    vi.mocked(threadApi.follow).mockResolvedValue({ thread: summary, newly_followed: true, message: "Added to your next edition." });
    vi.mocked(threadApi.articleIds).mockResolvedValueOnce({}).mockResolvedValue({ a1: "t1" });
    renderWithProviders(<FollowButton articleId="a1" variant="button" />);
    await userEvent.click(await screen.findByRole("button", { name: /follow this story/i }));
    expect(threadApi.follow).toHaveBeenCalledWith({ article_id: "a1" });
    expect(await screen.findByText("Added to your next edition.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: /stop following this story/i })).toHaveAttribute("aria-pressed", "true");
  });

  it("unfollows from the Following state", async () => {
    vi.mocked(threadApi.articleIds).mockResolvedValue({ a1: "t1" });
    vi.mocked(threadApi.unfollow).mockResolvedValue({} as never);
    renderWithProviders(<FollowButton articleId="a1" variant="button" />);
    await userEvent.click(await screen.findByRole("button", { name: /stop following this story/i }));
    expect(threadApi.unfollow).toHaveBeenCalledWith("t1");
  });

  it("shows a calm error instead of failing silently", async () => {
    vi.mocked(threadApi.follow).mockRejectedValue(new Error("Article not found"));
    renderWithProviders(<FollowButton articleId="a9" variant="button" />);
    await userEvent.click(await screen.findByRole("button", { name: /follow this story/i }));
    expect(await screen.findByText("Article not found")).toBeInTheDocument();
  });

  it("follows a recently-explored phrase and links to the new thread", async () => {
    vi.mocked(threadApi.follow).mockResolvedValue({ thread: summary, newly_followed: true, message: "Added to your next edition." });
    renderWithProviders(<FollowPhraseButton phrase="Lumen Labs" />);
    await userEvent.click(screen.getByRole("button", { name: /follow the story: lumen labs/i }));
    expect(threadApi.follow).toHaveBeenCalledWith({ query: "Lumen Labs" });
    const link = await screen.findByRole("link", { name: /added to your next edition/i });
    expect(link).toHaveAttribute("href", "/app/threads/t1");
  });

  it("says so when no story matches the phrase", async () => {
    vi.mocked(threadApi.follow).mockRejectedValue(new Error("We couldn't find a recent story matching that."));
    renderWithProviders(<FollowPhraseButton phrase="Nonsense" />);
    await userEvent.click(screen.getByRole("button", { name: /follow the story: nonsense/i }));
    expect(await screen.findByText("Not found")).toBeInTheDocument();
  });
});

describe("threads list", () => {
  it("lists followed threads with last update and open questions, no badges", async () => {
    vi.mocked(threadApi.list).mockResolvedValue([summary]);
    renderWithProviders(<ThreadsPage />);
    const list = await screen.findByTestId("thread-list");
    expect(within(list).getByRole("link", { name: "Lumen Labs" })).toHaveAttribute("href", "/app/threads/t1");
    expect(within(list).getByText(/Updated 3h ago/)).toBeInTheDocument();
    expect(within(list).getByText("International availability.")).toBeInTheDocument();
    expect(within(list).getByText(/new since you last looked/)).toBeInTheDocument();
  });

  it("has a helpful empty state", async () => {
    vi.mocked(threadApi.list).mockResolvedValue([]);
    renderWithProviders(<ThreadsPage />);
    expect(await screen.findByText(/aren't following any stories yet/i)).toBeInTheDocument();
  });

  it("shows a retryable error", async () => {
    vi.mocked(threadApi.list).mockRejectedValueOnce(new Error("boom")).mockResolvedValue([summary]);
    renderWithProviders(<ThreadsPage />);
    await userEvent.click(await screen.findByRole("button", { name: /try again/i }));
    expect(await screen.findByTestId("thread-list")).toBeInTheDocument();
  });
});

describe("thread page", () => {
  const renderThread = () =>
    renderWithProviders(
      <Routes>
        <Route path="/app/threads/:id" element={<ThreadPage />} />
        <Route path="/app/threads" element={<p>threads index</p>} />
      </Routes>,
      "/app/threads/t1",
    );

  it("shows where the story stands, then a newest-first timeline with original links", async () => {
    vi.mocked(threadApi.detail).mockResolvedValue(detail);
    renderThread();
    const header = await screen.findByTestId("thread-header");
    expect(within(header).getByText("Lumen Labs announced Atlas-2.")).toBeInTheDocument();
    expect(within(header).getByText("Pricing was published.")).toBeInTheDocument();
    expect(within(header).getByText("Still unclear")).toBeInTheDocument();
    expect(header).toHaveTextContent(/publishers' own text/);

    const items = within(screen.getByTestId("timeline")).getAllByRole("listitem");
    expect(items.map((i) => within(i).getByRole("heading", { level: 3 }).textContent)).toEqual([
      "Lumen Labs opens Atlas-2 registration", "Lumen Labs unveils Atlas-2", "Lumen Labs teases Atlas-2",
    ]);
    expect(within(items[0]).getByText(/Pricing was published/)).toBeInTheDocument();
    items.forEach((i) => expect(within(i).getByRole("link", { name: /read original/i })).toHaveAttribute("href", expect.stringMatching(/^https:\/\/example\.com\//)));
  });

  it("is honest when there are no developments yet", async () => {
    vi.mocked(threadApi.detail).mockResolvedValue({ ...detail, header: null, open_questions: [], timeline: [detail.timeline[2]] });
    renderThread();
    expect(await screen.findByText(/No new developments yet/i)).toBeInTheDocument();
  });

  it("stopping follows returns to the list", async () => {
    vi.mocked(threadApi.detail).mockResolvedValue(detail);
    vi.mocked(threadApi.unfollow).mockResolvedValue({} as never);
    renderThread();
    await userEvent.click(await screen.findByRole("button", { name: /stop following this story/i }));
    await waitFor(() => expect(threadApi.unfollow).toHaveBeenCalledWith("t1"));
    expect(await screen.findByText("threads index")).toBeInTheDocument();
  });

  it("explains when the thread is not one you follow", async () => {
    vi.mocked(threadApi.detail).mockRejectedValue(Object.assign(new Error("nope"), { response: { status: 404 } }));
    renderThread();
    expect(await screen.findByText(/isn't one you follow/i)).toBeInTheDocument();
  });
});

describe("what changed card", () => {
  const h = { isSaved: () => false, onSave: vi.fn(), reactions: {}, onReact: vi.fn() };
  it("links to the thread when the update comes from a followed story", () => {
    const s = story("WHAT_CHANGED", "Lumen Labs opens registration", {
      what_changed: { previous_article_id: "x", previous_title: "Earlier", yesterday: "Before.", today: "Now.", new: "Pricing.", still_unclear: "", ai_generated: false, thread_id: "t1", thread_title: "Lumen Labs" },
      reasons: ["You follow this story: Lumen Labs"],
    });
    renderWithProviders(<WhatChangedBlock story={s} h={h} />);
    expect(screen.getByRole("link", { name: /part of a story you follow: lumen labs/i })).toHaveAttribute("href", "/app/threads/t1");
  });
  it("has no thread link for inferred follow-ups", () => {
    const s = story("WHAT_CHANGED", "X", { what_changed: { previous_article_id: "x", previous_title: "E", yesterday: "B.", today: "N.", new: "P.", still_unclear: "", ai_generated: false } });
    renderWithProviders(<WhatChangedBlock story={s} h={h} />);
    expect(screen.queryByText(/part of a story you follow/i)).not.toBeInTheDocument();
  });
});
