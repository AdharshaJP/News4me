import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DiscussionSection } from "../components/discussion/DiscussionSection";
import { withMentions } from "../components/discussion/parts";
import { DiscussionPostPage } from "../pages/DiscussionPostPage";
import { NotificationText } from "../pages/SocialPages";
import { SavedPage } from "../pages/SavedPage";
import type { AppNotification, DiscussionComment, DiscussionPost } from "../types";
import { Route, Routes } from "react-router-dom";
import { renderWithProviders, user } from "./utils";

vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ user: { ...user, display_name: "Asha" }, setUser: vi.fn() }) }));
vi.mock("../services/endpoints", () => ({
  userApi: { setDisplayName: vi.fn() },
  savedApi: { list: vi.fn() },
  discussionApi: {
    posts: vi.fn(), post: vi.fn(), comments: vi.fn(), createPost: vi.fn(), createComment: vi.fn(), editPost: vi.fn(), editComment: vi.fn(),
    deletePost: vi.fn(), deleteComment: vi.fn(), vote: vi.fn(), report: vi.fn(), react: vi.fn(), bookmark: vi.fn(), bookmarks: vi.fn(), followDiscussion: vi.fn(),
  },
}));
vi.mock("../hooks/useSaved", () => ({ useSaved: () => ({ isSaved: () => false, toggle: vi.fn() }) }));
vi.mock("../services/api", () => ({
  errorMessage: (e: { response?: { data?: { detail?: string } }; message?: string }, fallback?: string) => e?.response?.data?.detail ?? e?.message ?? fallback ?? "Something went wrong.",
}));

import { discussionApi, savedApi } from "../services/endpoints";

const api = vi.mocked(discussionApi);
const refuse = (detail: string, status = 403) => Object.assign(new Error(detail), { response: { status, data: { detail } } });

const post = (over: Partial<DiscussionPost> = {}): DiscussionPost => ({
  id: "p1", article_id: "a1", title: "Is $20 a seat fair?", body: "The pricing looks steep for small teams.", author: { name: "Bala", is_you: false },
  created_at: new Date(Date.now() - 3600_000).toISOString(), edited_at: null, status: "ok", score: 3, my_vote: 0, comment_count: 2, is_mine: false,
  reactions: { insightful: 2, helpful: 0, interesting: 0 }, my_reactions: [], bookmarked: false, mentions: [], follow_level: null, ...over,
});

const comment = (over: Partial<DiscussionComment> = {}): DiscussionComment => ({
  id: "c1", post_id: "p1", parent_id: null, depth: 1, body: "I think it depends on the team.", author: { name: "Bala", is_you: false },
  created_at: new Date(Date.now() - 1800_000).toISOString(), edited_at: null, status: "ok", score: 2, my_vote: 0, is_mine: false, can_reply: true, replies: [],
  reactions: {}, my_reactions: [], bookmarked: false, mentions: [], ...over,
});

function page(path = "/app/discussion/p1") {
  return renderWithProviders(
    <Routes>
      <Route path="/app/discussion/:postId" element={<DiscussionPostPage />} />
    </Routes>,
    path,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  api.posts.mockResolvedValue({ items: [post()], next_cursor: null, total: 1 });
  api.post.mockResolvedValue(post());
  api.comments.mockResolvedValue({ items: [comment()], next_cursor: null, total: 1 });
});

// ------------------------------------------------------------------ mentions

describe("@mentions in words", () => {

  it("link only the readers the server confirmed, and leave everything else as plain text", () => {
    renderWithProviders(<p>{withMentions("Thanks @Bea and @Nobody, also email a@bea.com", ["Bea"])}</p>);
    const link = screen.getByRole("link", { name: "@Bea" });
    expect(link).toHaveAttribute("href", "/app/readers/Bea");
    expect(screen.queryByRole("link", { name: "@Nobody" })).toBeNull();
    expect(screen.getByText(/Thanks/)).toHaveTextContent("Thanks @Bea and @Nobody, also email a@bea.com");
  });

  it("prefer the longest name, ignore case, and never treat a longer word as a mention", () => {
    renderWithProviders(<p>{withMentions("@ann lee yes, @Ann and @Anna", ["Ann Lee", "Ann"])}</p>);
    expect(screen.getByRole("link", { name: "@ann lee" })).toHaveAttribute("href", "/app/readers/Ann%20Lee");
    expect(screen.getByRole("link", { name: "@Ann" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "@Anna" })).toBeNull(); // "Anna" is someone else
  });

  it("show text exactly when nobody was mentioned", () => {
    renderWithProviders(<p>{withMentions("Plain text with @someone", [])}</p>);
    expect(screen.getByText("Plain text with @someone")).toBeInTheDocument();
  });
});

// ------------------------------------------------------------------ reactions

describe("reactions", () => {
  it("show counts only, change at once, and take back a refused reaction", async () => {
    api.react.mockRejectedValueOnce(refuse("This can no longer be reacted to.", 409));
    page();
    const row = (await screen.findAllByTestId("reactions"))[0]; // the post's own row comes first
    const insightful = within(row).getByRole("button", { name: /Insightful/ });
    expect(insightful).toHaveTextContent("Insightful2");
    expect(insightful).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(insightful);
    await waitFor(() => expect(api.react).toHaveBeenCalledWith("post", "p1", "insightful", true));
    await waitFor(() => expect(within(row).getByRole("button", { name: /Insightful/ })).toHaveTextContent("Insightful2")); // rolled back
    expect(await screen.findByText("This can no longer be reacted to.")).toBeInTheDocument();

    api.react.mockResolvedValueOnce({ reactions: { insightful: 3, helpful: 0, interesting: 0 }, my_reactions: ["insightful"] });
    await userEvent.click(within(row).getByRole("button", { name: /Insightful/ }));
    await waitFor(() => expect(within(row).getByRole("button", { name: /Insightful/ })).toHaveAttribute("aria-pressed", "true"));
    expect(within(row).getByRole("button", { name: /Insightful/ })).toHaveTextContent("Insightful3");
  });

  it("are switched off on your own words", async () => {
    api.post.mockResolvedValue(post({ is_mine: true, author: { name: "Asha", is_you: true }, reactions: { insightful: 1 } }));
    page();
    const row = (await screen.findAllByTestId("reactions"))[0];
    expect(within(row).getByRole("button", { name: /Insightful/ })).toBeDisabled();
    expect(within(row).queryByRole("button", { name: /Helpful/ })).toBeNull(); // nothing to show for zero
  });
});

// ------------------------------------------------------------------ saving, following, copying

describe("saving, following and sharing a discussion", () => {
  it("saves a post for later and shows it saved", async () => {
    api.bookmark.mockResolvedValue({ bookmarked: true });
    page();
    await screen.findByTestId("discussion-post");
    const save = screen.getAllByRole("button", { name: "Save for later" })[0];
    await userEvent.click(save);
    await waitFor(() => expect(api.bookmark).toHaveBeenCalledWith("post", "p1", true));
    expect((await screen.findAllByRole("button", { name: "Saved" })).length).toBeGreaterThan(0);
  });

  it("follows a discussion at a chosen level and stops again", async () => {
    api.followDiscussion.mockResolvedValue({ follow_level: "important" });
    page();
    const select = await screen.findByLabelText("Follow this discussion");
    expect(select).toHaveValue("none");
    await userEvent.selectOptions(select, "important");
    await waitFor(() => expect(api.followDiscussion).toHaveBeenCalledWith("p1", "important"));
    expect(select).toHaveValue("important");
    api.followDiscussion.mockResolvedValue({ follow_level: null });
    await userEvent.selectOptions(select, "none");
    await waitFor(() => expect(api.followDiscussion).toHaveBeenLastCalledWith("p1", null));
  });

  it("copies the address of exactly this reply", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    page();
    const thread = await screen.findByTestId("comment");
    await userEvent.click(within(thread).getByRole("button", { name: "Copy link" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/app/discussion/p1?comment=c1`));
    expect(await within(thread).findByText("Link copied")).toBeInTheDocument();
  });

  it("says so, calmly, when the browser won't let it copy", async () => {
    Object.defineProperty(navigator, "clipboard", { value: { writeText: vi.fn().mockRejectedValue(new Error("no")) }, configurable: true });
    page();
    const thread = await screen.findByTestId("comment");
    await userEvent.click(within(thread).getByRole("button", { name: "Copy link" }));
    expect(await within(thread).findByText("Couldn't copy")).toBeInTheDocument();
  });
});

// ------------------------------------------------------------------ threads: folding and linking

describe("long threads", () => {
  const deep = () =>
    comment({
      id: "c1", replies: [comment({ id: "c2", depth: 2, body: "Second level.", replies: [comment({ id: "c3", depth: 3, body: "Third level, folded.", replies: [comment({ id: "c4", depth: 4, body: "Fourth level.", can_reply: false })] })] })],
    });

  it("fold replies from the third level down, with a count, and open on request", async () => {
    api.comments.mockResolvedValue({ items: [deep()], next_cursor: null, total: 4 });
    page();
    await screen.findByText("Second level.");
    expect(screen.getByText("Third level, folded.")).toBeInTheDocument();
    expect(screen.queryByText("Fourth level.")).toBeNull(); // folded beneath the third level
    await userEvent.click(screen.getByRole("button", { name: "Show 1 replies" }));
    expect(await screen.findByText("Fourth level.")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Hide replies" })[0]);
    expect(screen.queryByText("Second level.")).toBeNull();
    expect(screen.getByRole("button", { name: "Show 3 replies" })).toHaveAttribute("aria-expanded", "false");
  });

  it("open a linked reply even when it is deep, and mark it", async () => {
    api.comments.mockResolvedValue({ items: [deep()], next_cursor: null, total: 4 });
    page("/app/discussion/p1?comment=c4");
    const linked = await screen.findByText("Fourth level.");
    expect(linked.closest("article")).toHaveAttribute("aria-current", "location");
    expect(api.comments).toHaveBeenCalledWith("p1", "relevant", undefined, "c4");
  });

  it("show a linked thread once, even if the next page repeats it", async () => {
    api.comments
      .mockResolvedValueOnce({ items: [comment({ id: "c9", body: "Linked thread." }), comment({ id: "c1", body: "Newest." })], next_cursor: "C1", total: 3 })
      .mockResolvedValueOnce({ items: [comment({ id: "c9", body: "Linked thread." })], next_cursor: null, total: 3 });
    page("/app/discussion/p1?comment=c9");
    await screen.findByText("Newest.");
    await userEvent.click(screen.getByRole("button", { name: "Show more replies" }));
    await waitFor(() => expect(api.comments).toHaveBeenCalledTimes(2));
    expect(screen.getAllByText("Linked thread.")).toHaveLength(1);
  });
});

// ------------------------------------------------------------------ sorting under a story

describe("post sorting", () => {
  it("offers most replied and most active, and asks the server for them", async () => {
    renderWithProviders(<DiscussionSection articleId="a1" />);
    await screen.findByTestId("post-row");
    await userEvent.click(screen.getByRole("radio", { name: "Most replied" }));
    await waitFor(() => expect(api.posts).toHaveBeenLastCalledWith("a1", "replied", undefined));
    await userEvent.click(screen.getByRole("radio", { name: "Most active" }));
    await waitFor(() => expect(api.posts).toHaveBeenLastCalledWith("a1", "active", undefined));
  });

  it("keeps the three simple sorts for replies inside a post", async () => {
    page();
    await screen.findByTestId("comment");
    expect(screen.queryByRole("radio", { name: "Most replied" })).toBeNull();
    expect(screen.getByRole("radio", { name: "Most upvoted" })).toBeInTheDocument();
  });
});

// ------------------------------------------------------------------ saved discussions and notifications

describe("saved discussions", () => {
  it("lists what you saved, newest first, and links straight to the reply", async () => {
    vi.mocked(savedApi.list).mockResolvedValue({ items: [] } as never);
    api.bookmarks.mockResolvedValue({
      items: [{ id: "b1", kind: "comment", post_id: "p1", comment_id: "c1", post_title: "Is $20 a seat fair?", story_title: "Atlas-2", text: "A reply worth keeping.", author: "Bala", created_at: new Date().toISOString(), link: "/app/discussion/p1?comment=c1" }],
      next_cursor: null,
    });
    renderWithProviders(<SavedPage />);
    await userEvent.click(screen.getByRole("tab", { name: "Discussions" }));
    const link = await screen.findByRole("link", { name: "Is $20 a seat fair?" });
    expect(link).toHaveAttribute("href", "/app/discussion/p1?comment=c1");
    expect(screen.getByText("A reply worth keeping.")).toBeInTheDocument();
  });

  it("has a gentle empty state", async () => {
    vi.mocked(savedApi.list).mockResolvedValue({ items: [] } as never);
    api.bookmarks.mockResolvedValue({ items: [], next_cursor: null });
    renderWithProviders(<SavedPage />);
    await userEvent.click(screen.getByRole("tab", { name: "Discussions" }));
    expect(await screen.findByText(/haven't saved any discussions yet/)).toBeInTheDocument();
  });
});

describe("notification wording", () => {
  const n = (kind: string, comment_id: string | null = "c1"): AppNotification => ({
    id: "n1", kind, actor: { name: "Bea", avatar: { initial: "B", color: "ink" }, bio: null, followers: 0, i_follow: false } as never,
    story_title: "Atlas-2", post_id: "p1", post_title: "Is it fair?", comment_id, created_at: new Date().toISOString(), read: false, link: "/x",
  });

  it.each([
    ["mention", "Bea mentioned you in the discussion about Atlas-2"],
    ["reply", "Bea replied to you in the discussion about Atlas-2"],
    ["thread_activity", "Bea replied in a discussion you follow, about Atlas-2"],
    ["follow_post", "Bea added a new contribution to the discussion about Atlas-2"],
  ])("say what happened for %s", (kind, text) => {
    renderWithProviders(<NotificationText n={n(kind)} />);
    expect(screen.getByText(text)).toBeInTheDocument();
  });
});
