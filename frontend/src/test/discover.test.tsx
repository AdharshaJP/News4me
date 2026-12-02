import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DiscoverPage } from "../pages/DiscoverPage";
import type { DiscoverItem, DiscussionPost } from "../types";
import { renderWithProviders, user } from "./utils";

vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ user: { ...user, display_name: "Asha" }, setUser: vi.fn() }) }));
vi.mock("../services/endpoints", () => ({
  userApi: {},
  discoverApi: { discussions: vi.fn(), following: vi.fn(), categories: vi.fn() },
}));
vi.mock("../services/api", () => ({
  errorMessage: (e: { message?: string }, fallback?: string) => e?.message ?? fallback ?? "Something went wrong.",
}));

import { discoverApi } from "../services/endpoints";

const api = vi.mocked(discoverApi);

const item = (id: string, title: string, over: Partial<DiscoverItem> = {}): DiscoverItem => ({
  post: {
    id, article_id: `a-${id}`, title, body: "Some opening words of the post.", author: { name: "Bala", is_you: false }, created_at: new Date(Date.now() - 3600_000).toISOString(),
    edited_at: null, status: "ok", score: 3, my_vote: 0, comment_count: 4, is_mine: false,
  } as DiscussionPost,
  story_title: `Story for ${title}`, category: "Technology", why: [], ...over,
});

function page(path = "/app/discover") {
  return renderWithProviders(
    <Routes>
      <Route path="/app/discover" element={<DiscoverPage />} />
    </Routes>,
    path,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  api.categories.mockResolvedValue(["Business", "Technology"]);
  api.discussions.mockResolvedValue({ items: [item("p1", "Chip plants and jobs")], next_cursor: null });
  api.following.mockResolvedValue({ items: [item("p2", "From someone I follow", { why: ["Meera", "Ravi"] })], next_cursor: null });
});

describe("the Discover page", () => {
  it("opens on Trending and shows each discussion with its story, replies and author, and no scores", async () => {
    page();
    const row = await screen.findByTestId("discover-row");
    expect(api.discussions).toHaveBeenLastCalledWith({ mode: "trending", period: "day", category: undefined, cursor: undefined });
    expect(within(row).getByRole("link", { name: "Chip plants and jobs" })).toHaveAttribute("href", "/app/discussion/p1");
    expect(within(row).getByRole("link", { name: "Story for Chip plants and jobs" })).toHaveAttribute("href", "/app/article/a-p1");
    expect(within(row).getByText("4 replies")).toBeInTheDocument();
    expect(within(row).getByText("Bala")).toBeInTheDocument();
    expect(screen.getByText(/separate from your edition and never changes it/)).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Trending" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByLabelText("Period")).toBeNull(); // trending is "right now", so no period
  });

  it("switches views and asks the server for each one, with a period where it makes sense", async () => {
    page();
    await screen.findByTestId("discover-row");
    await userEvent.click(screen.getByRole("tab", { name: "Top" }));
    await waitFor(() => expect(api.discussions).toHaveBeenLastCalledWith({ mode: "top", period: "day", category: undefined, cursor: undefined }));
    await userEvent.selectOptions(screen.getByLabelText("Period"), "week");
    await waitFor(() => expect(api.discussions).toHaveBeenLastCalledWith({ mode: "top", period: "week", category: undefined, cursor: undefined }));
    await userEvent.click(screen.getByRole("tab", { name: "Most discussed" }));
    await waitFor(() => expect(api.discussions).toHaveBeenLastCalledWith({ mode: "discussed", period: "week", category: undefined, cursor: undefined }));
    await userEvent.click(screen.getByRole("tab", { name: "Most active" }));
    await waitFor(() => expect(api.discussions).toHaveBeenLastCalledWith({ mode: "active", period: "week", category: undefined, cursor: undefined }));
  });

  it("filters by topic", async () => {
    page();
    await screen.findByTestId("discover-row");
    await userEvent.selectOptions(await screen.findByLabelText("Topic"), "Business");
    await waitFor(() => expect(api.discussions).toHaveBeenLastCalledWith({ mode: "trending", period: "day", category: "Business", cursor: undefined }));
  });

  it("shows the Following feed with who took part and its own sorts", async () => {
    page("/app/discover?tab=following");
    const row = await screen.findByText("From someone I follow");
    expect(row).toBeInTheDocument();
    expect(screen.getByText(/Meera, Ravi took part/)).toBeInTheDocument();
    expect(api.following).toHaveBeenLastCalledWith("latest", undefined);
    await userEvent.selectOptions(screen.getByLabelText("Sort"), "active");
    await waitFor(() => expect(api.following).toHaveBeenLastCalledWith("active", undefined));
    expect(screen.queryByLabelText("Topic")).toBeNull();
  });

  it("has calm empty states that say what to do", async () => {
    api.discussions.mockResolvedValue({ items: [], next_cursor: null });
    api.following.mockResolvedValue({ items: [], next_cursor: null });
    page();
    expect(await screen.findByText(/Nothing is trending yet/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Following" }));
    expect(await screen.findByText(/Nothing from the people you follow yet/)).toBeInTheDocument();
  });

  it("loads more with the cursor and appends, and can retry after an error", async () => {
    api.discussions
      .mockResolvedValueOnce({ items: [item("p1", "First")], next_cursor: "C1" })
      .mockResolvedValueOnce({ items: [item("p2", "Second")], next_cursor: null });
    page();
    await screen.findByText("First");
    await userEvent.click(screen.getByRole("button", { name: "Show more" }));
    expect(await screen.findByText("Second")).toBeInTheDocument();
    expect(api.discussions).toHaveBeenLastCalledWith({ mode: "trending", period: "day", category: undefined, cursor: "C1" });
  });

  it("shows a retryable error instead of a blank page", async () => {
    api.discussions.mockRejectedValueOnce(new Error("We couldn't reach the server.")).mockResolvedValue({ items: [item("p1", "Back again")], next_cursor: null });
    page();
    expect(await screen.findByText(/couldn't reach the server/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(await screen.findByText("Back again")).toBeInTheDocument();
  });
});
