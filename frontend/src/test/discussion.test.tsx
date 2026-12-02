import { QueryClient } from "@tanstack/react-query";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DiscussionSection } from "../components/discussion/DiscussionSection";
import { insertReply, mapTree, patchQueries, removeNode, withVote } from "../discussion/cache";
import { DiscussionPostPage } from "../pages/DiscussionPostPage";
import type { DiscussionComment, DiscussionPost } from "../types";
import { renderWithProviders, user } from "./utils";

const auth = vi.hoisted(() => ({ name: "Asha" as string | null, setUser: vi.fn() }));
vi.mock("../context/AuthContext", () => ({ useAuth: () => ({ user: { ...user, display_name: auth.name }, setUser: auth.setUser }) }));
vi.mock("../services/endpoints", () => ({
  userApi: { setDisplayName: vi.fn() },
  discussionApi: {
    posts: vi.fn(), post: vi.fn(), comments: vi.fn(), createPost: vi.fn(), createComment: vi.fn(), editPost: vi.fn(), editComment: vi.fn(),
    deletePost: vi.fn(), deleteComment: vi.fn(), vote: vi.fn(), report: vi.fn(),
  },
}));
vi.mock("../services/api", () => ({
  errorMessage: (e: { response?: { data?: { detail?: string } }; message?: string }, fallback?: string) => e?.response?.data?.detail ?? e?.message ?? fallback ?? "Something went wrong.",
}));

import { discussionApi, userApi } from "../services/endpoints";

const api = vi.mocked(discussionApi);
const refuse = (detail: string, status = 403) => Object.assign(new Error(detail), { response: { status, data: { detail } } });

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const post = (over: Partial<DiscussionPost> = {}): DiscussionPost => ({
  id: "p1", article_id: "a1", title: "Is $20 a seat fair?", body: "The pricing looks steep for small teams.", author: { name: "Bala", is_you: false },
  created_at: new Date(Date.now() - 3600_000).toISOString(), edited_at: null, status: "ok", score: 3, my_vote: 0, comment_count: 2, is_mine: false, ...over,
});

const comment = (over: Partial<DiscussionComment> = {}): DiscussionComment => ({
  id: "c1", post_id: "p1", parent_id: null, depth: 1, body: "I think it depends on the team.", author: { name: "Bala", is_you: false },
  created_at: new Date(Date.now() - 1800_000).toISOString(), edited_at: null, status: "ok", score: 2, my_vote: 0, is_mine: false, can_reply: true, replies: [], ...over,
});

beforeEach(() => {
  vi.clearAllMocks();
  auth.name = "Asha";
  api.posts.mockResolvedValue({ items: [post()], next_cursor: null, total: 1 });
  api.post.mockResolvedValue(post());
  api.comments.mockResolvedValue({ items: [comment()], next_cursor: null, total: 1 });
});

// ------------------------------------------------------------------ cache helpers

describe("optimistic cache helpers", () => {
  it("move the score by the difference between your old and new vote", () => {
    const base = { score: 5, my_vote: 0 };
    expect(withVote(base, 1)).toEqual({ score: 6, my_vote: 1 });
    expect(withVote({ score: 6, my_vote: 1 }, -1)).toEqual({ score: 4, my_vote: -1 });
    expect(withVote({ score: 4, my_vote: -1 }, 0)).toEqual({ score: 5, my_vote: 0 });
    expect(base).toEqual({ score: 5, my_vote: 0 }); // the original is never changed
  });

  it("find, add and remove nodes anywhere in a thread without touching the original", () => {
    const leaf = comment({ id: "leaf", depth: 3 });
    const mid = comment({ id: "mid", depth: 2, replies: [leaf] });
    const root = comment({ id: "root", replies: [mid] });
    const tree = [root];
    const added = insertReply(tree, "mid", comment({ id: "new", depth: 3 }));
    expect(added[0].replies[0].replies.map((c) => c.id)).toEqual(["new", "leaf"]);
    expect(insertReply(tree, null, comment({ id: "top" })).map((c) => c.id)).toEqual(["top", "root"]);
    expect(mapTree(tree, "leaf", (c) => ({ ...c, body: "edited" }))[0].replies[0].replies[0].body).toBe("edited");
    expect(removeNode(tree, "mid")[0].replies).toEqual([]);
    expect(tree[0].replies[0].replies.map((c) => c.id)).toEqual(["leaf"]); // untouched
  });

  it("patchQueries applies a change to every cached query and its undo restores them exactly", () => {
    const qc = new QueryClient();
    qc.setQueryData(["x", "a"], { n: 1 });
    qc.setQueryData(["x", "b"], { n: 2 });
    qc.setQueryData(["y"], { n: 9 });
    const undo = patchQueries<{ n: number }>(qc, ["x"], (d) => ({ n: d.n * 10 }));
    expect(qc.getQueryData(["x", "a"])).toEqual({ n: 10 });
    expect(qc.getQueryData(["x", "b"])).toEqual({ n: 20 });
    expect(qc.getQueryData(["y"])).toEqual({ n: 9 });
    undo();
    expect([qc.getQueryData(["x", "a"]), qc.getQueryData(["x", "b"])]).toEqual([{ n: 1 }, { n: 2 }]);
  });
});

// ------------------------------------------------------------------ under a story

describe("discussion under a story", () => {
  const section = () => renderWithProviders(<DiscussionSection articleId="a1" />);

  it("lists posts with author, time, replies and votes, and says they are opinions", async () => {
    section();
    const row = await screen.findByTestId("post-row");
    expect(within(row).getByRole("link", { name: "Is $20 a seat fair?" })).toHaveAttribute("href", "/app/discussion/p1");
    expect(within(row).getByText("Bala")).toBeInTheDocument();
    expect(within(row).getByText("2 replies")).toBeInTheDocument();
    expect(within(row).getByLabelText("Net votes: 3")).toBeInTheDocument();
    expect(screen.getByText(/readers' opinions, not News4me's reporting/i)).toBeInTheDocument();
    expect(screen.getByText("1 post")).toBeInTheDocument();
  });

  it("has a friendly empty state and a retryable error", async () => {
    api.posts.mockResolvedValueOnce({ items: [], next_cursor: null, total: 0 });
    const { unmount } = section();
    expect(await screen.findByText(/No one has started a discussion on this story yet/)).toBeInTheDocument();
    unmount();
    api.posts.mockRejectedValueOnce(new Error("We couldn't reach the server.")).mockResolvedValue({ items: [post()], next_cursor: null, total: 1 });
    section();
    expect(await screen.findByText(/couldn't reach the server/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByTestId("post-row")).toBeInTheDocument();
  });

  it("sorts by relevance by default, then newest and most upvoted", async () => {
    section();
    await screen.findByTestId("post-row");
    expect(api.posts).toHaveBeenLastCalledWith("a1", "relevant", undefined);
    expect(screen.getByRole("radio", { name: "Most relevant" })).toHaveAttribute("aria-checked", "true");
    await userEvent.click(screen.getByRole("radio", { name: "Newest" }));
    await waitFor(() => expect(api.posts).toHaveBeenLastCalledWith("a1", "new", undefined));
    await userEvent.click(screen.getByRole("radio", { name: "Most upvoted" }));
    await waitFor(() => expect(api.posts).toHaveBeenLastCalledWith("a1", "top", undefined));
    expect(screen.getByRole("radio", { name: "Most upvoted" })).toHaveAttribute("aria-checked", "true");
  });

  it("loads more with the cursor and appends", async () => {
    api.posts
      .mockResolvedValueOnce({ items: [post({ id: "p1", title: "First" })], next_cursor: "CUR1", total: 2 })
      .mockResolvedValueOnce({ items: [post({ id: "p2", title: "Second" })], next_cursor: null, total: 2 });
    section();
    await screen.findByText("First");
    await userEvent.click(screen.getByRole("button", { name: "Show more posts" }));
    expect(await screen.findByText("Second")).toBeInTheDocument();
    expect(api.posts).toHaveBeenLastCalledWith("a1", "relevant", "CUR1");
    expect(screen.getAllByTestId("post-row")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Show more posts" })).not.toBeInTheDocument();
  });

  it("asks for a display name before you can post, and then lets you", async () => {
    auth.name = null;
    vi.mocked(userApi.setDisplayName).mockResolvedValue({ ...user, display_name: "Asha K" });
    section();
    await userEvent.click(await screen.findByRole("button", { name: "Start a post" }));
    const form = await screen.findByTestId("display-name-form");
    expect(form).toHaveTextContent(/isn't your account name or email/);
    expect(screen.queryByLabelText("Title")).not.toBeInTheDocument();
    await userEvent.type(within(form).getByRole("textbox"), "Asha K");
    await userEvent.click(within(form).getByRole("button", { name: "Save name" }));
    await waitFor(() => expect(userApi.setDisplayName).toHaveBeenCalledWith("Asha K"));
    expect(auth.setUser).toHaveBeenCalledWith(expect.objectContaining({ display_name: "Asha K" }));
  });

  it("shows a name that was refused, in plain words", async () => {
    auth.name = null;
    vi.mocked(userApi.setDisplayName).mockRejectedValue(refuse("That display name is already taken. Please pick another.", 409));
    section();
    await userEvent.click(await screen.findByRole("button", { name: "Start a post" }));
    await userEvent.type(within(await screen.findByTestId("display-name-form")).getByRole("textbox"), "Taken");
    await userEvent.click(screen.getByRole("button", { name: "Save name" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already taken");
  });

  it("shows your new post at once, then swaps in the saved one", async () => {
    const save = deferred<DiscussionPost>();
    api.createPost.mockReturnValue(save.promise);
    api.posts.mockResolvedValue({ items: [], next_cursor: null, total: 0 });
    section();
    await userEvent.click(await screen.findByRole("button", { name: "Start a post" }));
    await userEvent.type(screen.getByLabelText("Title"), "My new post");
    await userEvent.type(screen.getByRole("textbox", { name: "Post" }), "Some thoughts.");
    await userEvent.click(screen.getByRole("button", { name: "Post" }));
    const row = await screen.findByTestId("post-row"); // visible before the server has answered
    expect(row).toHaveTextContent("My new post");
    expect(row).toHaveTextContent("saving…");
    expect(within(row).getByText("Asha")).toBeInTheDocument();
    expect(screen.queryByTestId("post-composer")).not.toBeInTheDocument();
    expect(within(row).queryByRole("link", { name: "My new post" })).not.toBeInTheDocument(); // not openable until it exists
    save.resolve(post({ id: "real-1", title: "My new post", body: "Some thoughts.", author: { name: "Asha", is_you: true }, is_mine: true, score: 0, comment_count: 0 }));
    await waitFor(() => expect(screen.getByRole("link", { name: "My new post" })).toHaveAttribute("href", "/app/discussion/real-1"));
    expect(screen.queryByText("saving…")).not.toBeInTheDocument();
    expect(api.createPost).toHaveBeenCalledWith("a1", { title: "My new post", body: "Some thoughts." });
  });

  it("takes a refused post back out and hands the draft back with the reason", async () => {
    api.createPost.mockRejectedValue(refuse("The post is too long: 6000 characters, and the limit is 5000.", 422));
    api.posts.mockResolvedValue({ items: [], next_cursor: null, total: 0 });
    section();
    await userEvent.click(await screen.findByRole("button", { name: "Start a post" }));
    await userEvent.type(screen.getByLabelText("Title"), "Draft title");
    await userEvent.type(screen.getByRole("textbox", { name: "Post" }), "Draft body");
    await userEvent.click(screen.getByRole("button", { name: "Post" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("too long");
    expect(screen.queryByTestId("post-row")).not.toBeInTheDocument(); // rolled back
    expect(screen.getByLabelText("Title")).toHaveValue("Draft title"); // nothing the reader wrote is lost
    expect(screen.getByRole("textbox", { name: "Post" })).toHaveValue("Draft body");
    expect(screen.queryByTestId("post-list")).not.toBeInTheDocument(); // and the list is back to empty
  });

  it("will not submit an empty post", async () => {
    section();
    await userEvent.click(await screen.findByRole("button", { name: "Start a post" }));
    expect(screen.getByRole("button", { name: "Post" })).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Title"), "Only a title");
    expect(screen.getByRole("button", { name: "Post" })).toBeDisabled();
    await userEvent.type(screen.getByRole("textbox", { name: "Post" }), "   ");
    expect(screen.getByRole("button", { name: "Post" })).toBeDisabled();
  });

  it("votes at once, keeps the server's number, and cannot vote on your own post", async () => {
    const save = deferred<{ score: number; my_vote: number }>();
    api.vote.mockReturnValue(save.promise);
    section();
    const row = await screen.findByTestId("post-row");
    await userEvent.click(within(row).getByRole("button", { name: "Upvote this post" }));
    expect(within(row).getByLabelText("Net votes: 4")).toBeInTheDocument(); // before the server replies
    expect(within(row).getByRole("button", { name: "Upvote this post" })).toHaveAttribute("aria-pressed", "true");
    save.resolve({ score: 5, my_vote: 1 }); // someone else voted meanwhile: the server's number wins
    await waitFor(() => expect(within(row).getByLabelText("Net votes: 5")).toBeInTheDocument());
    expect(api.vote).toHaveBeenCalledWith("post", "p1", 1);
  });

  it("puts a vote back and says why when the server refuses it", async () => {
    api.vote.mockRejectedValue(refuse("You can't vote on your own contribution."));
    section();
    const row = await screen.findByTestId("post-row");
    await userEvent.click(within(row).getByRole("button", { name: "Downvote this post" }));
    expect(await within(row).findByRole("alert")).toHaveTextContent("own contribution");
    expect(within(row).getByLabelText("Net votes: 3")).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Downvote this post" })).toHaveAttribute("aria-pressed", "false");
  });

  it("disables voting on your own post", async () => {
    api.posts.mockResolvedValue({ items: [post({ is_mine: true, author: { name: "Asha", is_you: true } })], next_cursor: null, total: 1 });
    section();
    const row = await screen.findByTestId("post-row");
    expect(within(row).getByRole("button", { name: "Upvote this post" })).toBeDisabled();
    expect(within(row).getByRole("button", { name: "Downvote this post" })).toBeDisabled();
    expect(within(row).getByText("(you)")).toBeInTheDocument();
  });
});

// ------------------------------------------------------------------ one post and its replies

describe("a post and its conversation", () => {
  const page = (url = "/app/discussion/p1") =>
    renderWithProviders(
      <Routes>
        <Route path="/app/discussion/:postId" element={<DiscussionPostPage />} />
        <Route path="/app/article/:id" element={<p>story page</p>} />
        <Route path="/app" element={<p>front page</p>} />
      </Routes>,
      url,
    );

  const tree = () => {
    const deep = comment({ id: "c3", parent_id: "c2", depth: 3, body: "Level three", author: { name: "Chitra", is_you: false }, can_reply: false });
    const mid = comment({ id: "c2", parent_id: "c1", depth: 2, body: "Level two", author: { name: "Asha", is_you: true }, is_mine: true, replies: [deep] });
    return comment({ id: "c1", body: "Level one", replies: [mid] });
  };

  it("shows the post and the whole nested thread, each with author, time and words", async () => {
    api.comments.mockResolvedValue({ items: [tree()], next_cursor: null, total: 3 });
    page();
    expect(await screen.findByRole("heading", { level: 1, name: "Is $20 a seat fair?" })).toBeInTheDocument();
    expect(screen.getByText("The pricing looks steep for small teams.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "3 replies" })).toBeInTheDocument();
    const all = await screen.findAllByTestId("comment");
    expect(all.map((c) => within(c).getAllByText(/Level (one|two|three)/)[0].textContent)).toEqual(["Level one", "Level two", "Level three"]);
    const three = all[2];
    expect(within(three).getByText("Chitra")).toBeInTheDocument();
    expect(three.querySelector("time")).toHaveAttribute("datetime");
    expect(within(all[1]).getByText("(you)")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /back to the story/i })).toHaveAttribute("href", "/app/article/a1");
  });

  it("offers no Reply where the thread is as deep as it can go", async () => {
    api.comments.mockResolvedValue({ items: [tree()], next_cursor: null, total: 3 });
    page();
    const all = await screen.findAllByTestId("comment");
    expect(within(all[0]).getAllByRole("button", { name: "Reply" }).length).toBeGreaterThan(0);
    const deepest = all[2];
    expect(within(deepest).queryByRole("button", { name: "Reply" })).not.toBeInTheDocument();
  });

  it("renders words literally: markup is text, never run", async () => {
    api.post.mockResolvedValue(post({ body: "<img src=x onerror=alert(1)> and <b>bold</b>" }));
    page();
    expect(await screen.findByText("<img src=x onerror=alert(1)> and <b>bold</b>")).toBeInTheDocument();
    expect(document.querySelector("img[onerror]")).toBeNull();
    expect(document.querySelector("article b")).toBeNull();
  });

  it("shows placeholders for withdrawn words but keeps the replies under them", async () => {
    const kids = comment({ id: "kid", parent_id: "d1", depth: 2, body: "Still here" });
    api.comments.mockResolvedValue({
      items: [
        comment({ id: "d1", status: "deleted", body: null, author: null, can_reply: false, replies: [kids] }),
        comment({ id: "h1", status: "hidden", body: null, author: null, can_reply: false }),
        comment({ id: "r1", status: "removed", body: null, author: null, can_reply: false }),
      ],
      next_cursor: null, total: 1,
    });
    page();
    expect(await screen.findByText("Deleted by the author.")).toBeInTheDocument();
    expect(screen.getByText("Hidden after reports, waiting for review.")).toBeInTheDocument();
    expect(screen.getByText("Removed by a moderator.")).toBeInTheDocument();
    expect(screen.getByText("Still here")).toBeInTheDocument();
    for (const text of ["Hidden after reports, waiting for review.", "Removed by a moderator."]) {
      const withdrawn = screen.getByText(text).closest("[data-testid=comment]") as HTMLElement;
      expect(within(withdrawn).queryByTestId("comment-actions")).not.toBeInTheDocument(); // nothing to vote on, reply to or report
    }
  });

  it("sorts replies and loads more of them with the cursor", async () => {
    api.comments
      .mockResolvedValueOnce({ items: [comment({ id: "c1", body: "First thread" })], next_cursor: "C1", total: 2 })
      .mockResolvedValue({ items: [comment({ id: "c9", body: "Second thread" })], next_cursor: null, total: 2 });
    page();
    await screen.findByText("First thread");
    await userEvent.click(screen.getByRole("button", { name: "Show more replies" }));
    expect(await screen.findByText("Second thread")).toBeInTheDocument();
    expect(api.comments).toHaveBeenCalledWith("p1", "relevant", "C1", undefined);
    await userEvent.click(screen.getByRole("radio", { name: "Newest" }));
    await waitFor(() => expect(api.comments).toHaveBeenLastCalledWith("p1", "new", undefined, undefined));
  });

  it("puts your reply under the one you answered straight away, and counts it", async () => {
    const save = deferred<DiscussionComment>();
    api.createComment.mockReturnValue(save.promise);
    api.comments.mockResolvedValue({ items: [comment({ id: "c1", body: "Level one" })], next_cursor: null, total: 1 });
    page();
    const root = await screen.findByTestId("comment");
    await userEvent.click(within(root).getByRole("button", { name: "Reply" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Reply to Bala" }), "Good point");
    await userEvent.click(within(screen.getByRole("form", { name: "Reply to Bala" })).getByRole("button", { name: "Reply" }));
    const mine = (await screen.findByText("Good point")).closest("[data-testid=comment]") as HTMLElement; // before the server answered
    expect(mine).toHaveTextContent("saving…");
    expect(within(root).getByTestId("replies")).toContainElement(mine); // nested beneath its parent
    expect(screen.getByRole("heading", { level: 2, name: "2 replies" })).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Reply to Bala" })).not.toBeInTheDocument();
    save.resolve(comment({ id: "real", parent_id: "c1", depth: 2, body: "Good point", author: { name: "Asha", is_you: true }, is_mine: true, score: 0 }));
    await waitFor(() => expect(screen.queryByText("saving…")).not.toBeInTheDocument());
    expect(api.createComment).toHaveBeenCalledWith("p1", "Good point", "c1");
    expect(screen.getByText("Good point")).toBeInTheDocument();
  });

  it("takes a refused reply back out, restores the count, and returns your words with the reason", async () => {
    api.createComment.mockRejectedValue(refuse("This thread is full. Please start a new reply to the post instead.", 409));
    api.comments.mockResolvedValue({ items: [comment({ id: "c1", body: "Level one" })], next_cursor: null, total: 1 });
    page();
    const root = await screen.findByTestId("comment");
    await userEvent.click(within(root).getByRole("button", { name: "Reply" }));
    await userEvent.type(screen.getByRole("textbox", { name: "Reply to Bala" }), "Please keep this");
    await userEvent.click(within(screen.getByRole("form", { name: "Reply to Bala" })).getByRole("button", { name: "Reply" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("thread is full");
    expect(screen.getByRole("textbox", { name: "Reply to Bala" })).toHaveValue("Please keep this");
    expect(screen.getAllByTestId("comment")).toHaveLength(1); // the optimistic copy is gone
    expect(screen.getByRole("heading", { level: 2, name: "1 reply" })).toBeInTheDocument();
  });

  it("adds a top-level comment from the box under the post", async () => {
    api.createComment.mockResolvedValue(comment({ id: "new", body: "Top level", author: { name: "Asha", is_you: true }, is_mine: true }));
    page();
    await screen.findByTestId("comment");
    await userEvent.type(screen.getByRole("textbox", { name: "Add a comment" }), "Top level");
    await userEvent.click(screen.getByRole("button", { name: "Comment" }));
    expect(await screen.findByText("Top level")).toBeInTheDocument();
    expect(api.createComment).toHaveBeenCalledWith("p1", "Top level", null);
    expect(screen.getByRole("textbox", { name: "Add a comment" })).toHaveValue(""); // cleared, ready for the next
  });

  it("toggles a comment vote off by pressing it again, and rolls back a refused vote", async () => {
    api.comments.mockResolvedValue({ items: [comment({ id: "c1", my_vote: 1, score: 3 })], next_cursor: null, total: 1 });
    api.vote.mockResolvedValueOnce({ score: 2, my_vote: 0 }).mockRejectedValueOnce(refuse("This can no longer be voted on.", 409));
    page();
    const c = await screen.findByTestId("comment");
    await userEvent.click(within(c).getByRole("button", { name: "Upvote this comment" }));
    expect(api.vote).toHaveBeenCalledWith("comment", "c1", 0); // pressing your own upvote takes it back
    await waitFor(() => expect(within(c).getByLabelText("Net votes: 2")).toBeInTheDocument());
    await userEvent.click(within(c).getByRole("button", { name: "Downvote this comment" }));
    expect(await within(c).findByRole("alert")).toHaveTextContent("can no longer be voted on");
    expect(within(c).getByLabelText("Net votes: 2")).toBeInTheDocument(); // back where it was
    expect(within(c).getByRole("button", { name: "Downvote this comment" })).toHaveAttribute("aria-pressed", "false");
  });

  it("gives Edit and Delete only on your own words, and Report only on other people's", async () => {
    api.comments.mockResolvedValue({ items: [tree()], next_cursor: null, total: 3 });
    page();
    const [theirs, mine] = await screen.findAllByTestId("comment");
    const own = (el: HTMLElement) => within(el.querySelector("[data-testid=comment-actions]") as HTMLElement); // a comment's own controls, apart from its replies'
    expect(own(theirs).getByRole("button", { name: "Report" })).toBeInTheDocument();
    expect(own(theirs).queryByRole("button", { name: "Edit" })).not.toBeInTheDocument();
    expect(own(theirs).queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
    expect(own(mine).getByRole("button", { name: "Edit" })).toBeInTheDocument();
    expect(own(mine).getByRole("button", { name: "Delete" })).toBeInTheDocument();
    expect(own(mine).queryByRole("button", { name: "Report" })).not.toBeInTheDocument();
    expect(own(mine).getByRole("button", { name: "Upvote this comment" })).toBeDisabled();
    // the post is someone else's, so it can be reported but not edited
    expect(screen.getAllByRole("button", { name: "Report" }).length).toBeGreaterThan(0);
  });

  it("edits your comment at once and rolls it back, with your new words returned, if refused", async () => {
    api.comments.mockResolvedValue({ items: [comment({ id: "c2", body: "Original words", author: { name: "Asha", is_you: true }, is_mine: true })], next_cursor: null, total: 1 });
    api.editComment.mockRejectedValueOnce(refuse("This comment can no longer be changed.", 409));
    page();
    const c = await screen.findByTestId("comment");
    await userEvent.click(within(c).getByRole("button", { name: "Edit" }));
    const box = screen.getByRole("textbox", { name: "Edit your comment" });
    await userEvent.clear(box);
    await userEvent.type(box, "Better words");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(api.editComment).toHaveBeenCalledWith("c2", "Better words");
    expect(await screen.findByRole("alert")).toHaveTextContent("can no longer be changed");
    expect(screen.getByRole("textbox", { name: "Edit your comment" })).toHaveValue("Better words"); // not lost
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByText("Original words")).toBeInTheDocument(); // the display went back to what the server has
  });

  it("shows an edit straight away and marks it edited", async () => {
    const save = deferred<DiscussionComment>();
    api.comments.mockResolvedValue({ items: [comment({ id: "c2", body: "Original words", author: { name: "Asha", is_you: true }, is_mine: true })], next_cursor: null, total: 1 });
    api.editComment.mockReturnValue(save.promise);
    page();
    const c = await screen.findByTestId("comment");
    await userEvent.click(within(c).getByRole("button", { name: "Edit" }));
    const box = screen.getByRole("textbox", { name: "Edit your comment" });
    await userEvent.clear(box);
    await userEvent.type(box, "Better words");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Better words")).toBeInTheDocument();
    expect(c).toHaveTextContent("· edited");
    save.resolve(comment({ id: "c2", body: "Better words", edited_at: new Date().toISOString(), is_mine: true }));
  });

  it("asks before deleting, shows the placeholder at once, and restores your comment if refused", async () => {
    api.comments.mockResolvedValue({ items: [comment({ id: "c2", body: "My words", author: { name: "Asha", is_you: true }, is_mine: true })], next_cursor: null, total: 1 });
    api.deleteComment.mockRejectedValueOnce(refuse("We couldn't reach the server."));
    page();
    const c = await screen.findByTestId("comment");
    await userEvent.click(within(c).getByRole("button", { name: "Delete" }));
    expect(api.deleteComment).not.toHaveBeenCalled(); // a second step first
    await userEvent.click(within(c).getByRole("button", { name: "Keep" }));
    expect(within(c).getByText("My words")).toBeInTheDocument();
    await userEvent.click(within(c).getByRole("button", { name: "Delete" }));
    await userEvent.click(within(c).getByRole("button", { name: "Delete" }));
    expect(api.deleteComment).toHaveBeenCalledWith("c2");
    expect(await within(c).findByRole("alert")).toHaveTextContent("couldn't reach the server");
    expect(within(c).getByText("My words")).toBeInTheDocument(); // rolled back
    api.deleteComment.mockResolvedValueOnce({} as never);
    await userEvent.click(within(c).getByRole("button", { name: "Delete" }));
    await userEvent.click(within(c).getByRole("button", { name: "Delete" }));
    expect(await within(c).findByText("Deleted by the author.")).toBeInTheDocument();
    expect(within(c).queryByText("My words")).not.toBeInTheDocument();
  });

  it("reports a comment with a reason and thanks you, and shows a refusal plainly", async () => {
    api.report.mockResolvedValueOnce({} as never).mockRejectedValueOnce(refuse("You've already reported this. Thank you; it's waiting for review.", 409));
    api.comments.mockResolvedValue({ items: [comment({ id: "c1" }), comment({ id: "c9", body: "Another" })], next_cursor: null, total: 2 });
    page();
    const [first, second] = await screen.findAllByTestId("comment");
    await userEvent.click(within(first).getByRole("button", { name: "Report" }));
    const form = screen.getByRole("form", { name: "Report this comment" });
    await userEvent.selectOptions(within(form).getByRole("combobox"), "misleading");
    await userEvent.type(within(form).getByLabelText(/Anything to add/), "It is wrong");
    await userEvent.click(within(form).getByRole("button", { name: "Send report" }));
    expect(await screen.findByTestId("report-done")).toHaveTextContent("Thank you. This was sent for review.");
    expect(api.report).toHaveBeenCalledWith("comment", "c1", { reason: "misleading", note: "It is wrong" });
    await userEvent.click(within(second).getByRole("button", { name: "Report" }));
    await userEvent.click(within(screen.getByRole("form", { name: "Report this comment" })).getByRole("button", { name: "Send report" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already reported this");
  });

  it("reports the post itself", async () => {
    api.report.mockResolvedValue({} as never);
    page();
    await screen.findByRole("heading", { level: 1 });
    const buttons = screen.getAllByRole("button", { name: "Report" });
    await userEvent.click(buttons[0]); // the post's own Report is the first one on the page
    await userEvent.click(within(screen.getByRole("form", { name: "Report this post" })).getByRole("button", { name: "Send report" }));
    await waitFor(() => expect(api.report).toHaveBeenCalledWith("post", "p1", { reason: "spam", note: undefined }));
  });

  it("lets the author edit the post, and sends the delete back to the story", async () => {
    const mine = post({ is_mine: true, author: { name: "Asha", is_you: true } });
    api.post.mockResolvedValue(mine);
    api.editPost.mockResolvedValue({ ...mine, title: "Sharper title", edited_at: new Date().toISOString() });
    api.deletePost.mockResolvedValue({} as never);
    page();
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("button", { name: /Upvote this post/ })).toBeDisabled();
    await userEvent.click(screen.getAllByRole("button", { name: "Edit" })[0]);
    const title = screen.getByLabelText("Title");
    await userEvent.clear(title);
    await userEvent.type(title, "Sharper title");
    await userEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Sharper title" })).toBeInTheDocument();
    expect(api.editPost).toHaveBeenCalledWith("p1", { title: "Sharper title", body: "The pricing looks steep for small teams." });
    await userEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    await userEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    expect(await screen.findByText("story page")).toBeInTheDocument();
    expect(api.deletePost).toHaveBeenCalledWith("p1");
  });

  it("stays on the post and says why when deleting it fails", async () => {
    api.post.mockResolvedValue(post({ is_mine: true, author: { name: "Asha", is_you: true } }));
    api.deletePost.mockRejectedValue(refuse("We couldn't reach the server."));
    page();
    await screen.findByRole("heading", { level: 1 });
    await userEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    await userEvent.click(screen.getAllByRole("button", { name: "Delete" })[0]);
    expect(await screen.findByRole("alert")).toHaveTextContent("couldn't reach the server");
    expect(screen.getByRole("heading", { level: 1, name: "Is $20 a seat fair?" })).toBeInTheDocument();
  });

  it("explains a missing post and a post that was withdrawn", async () => {
    api.post.mockRejectedValueOnce(Object.assign(new Error("nope"), { response: { status: 404 } }));
    const { unmount } = page();
    expect(await screen.findByText("That post could not be found.")).toBeInTheDocument();
    unmount();
    api.post.mockResolvedValue(post({ status: "deleted", title: null, body: null, author: null }));
    page();
    expect(await screen.findByRole("heading", { level: 1, name: "This post is not available" })).toBeInTheDocument();
    expect(screen.getByText("Deleted by the author.")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Add a comment" })).not.toBeInTheDocument(); // closed for new replies
  });
});
