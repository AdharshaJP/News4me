import type { InfiniteData, QueryClient } from "@tanstack/react-query";
import type { CommentPage, DiscussionComment, DiscussionPost, PostPage } from "../types";

/** Pure helpers for the optimistic updates. Each returns new data and never changes what it was given. */

export const keys = {
  all: ["discussion"] as const,
  posts: (articleId: string, sort: string) => ["discussion", "posts", articleId, sort] as const,
  postsOf: ["discussion", "posts"] as const,
  post: (id: string) => ["discussion", "post", id] as const,
  postOne: ["discussion", "post"] as const,
  comments: (postId: string, sort: string, focus = "") => ["discussion", "comments", postId, sort, focus] as const,
  commentsOf: (postId: string) => ["discussion", "comments", postId] as const,
};

/** A vote of `value` replaces the reader's current vote, so the score moves by the difference. */
export function withVote<T extends { score: number; my_vote: number }>(item: T, value: number): T {
  return { ...item, score: item.score + value - item.my_vote, my_vote: value };
}

export function mapTree(items: DiscussionComment[], id: string, fn: (c: DiscussionComment) => DiscussionComment): DiscussionComment[] {
  return items.map((c) => (c.id === id ? fn(c) : c.replies.length ? { ...c, replies: mapTree(c.replies, id, fn) } : c));
}

export function insertReply(items: DiscussionComment[], parentId: string | null, node: DiscussionComment): DiscussionComment[] {
  if (parentId === null) return [node, ...items];
  return mapTree(items, parentId, (p) => ({ ...p, replies: [node, ...p.replies] }));
}

export function removeNode(items: DiscussionComment[], id: string): DiscussionComment[] {
  return items.filter((c) => c.id !== id).map((c) => (c.replies.length ? { ...c, replies: removeNode(c.replies, id) } : c));
}

export const mapPostPages = (d: InfiniteData<PostPage>, fn: (items: DiscussionPost[]) => DiscussionPost[], totalDelta = 0): InfiniteData<PostPage> => ({
  ...d,
  pages: d.pages.map((p, i) => ({ ...p, items: fn(p.items), total: i === 0 ? Math.max(0, p.total + totalDelta) : p.total })),
});

export const mapCommentPages = (d: InfiniteData<CommentPage>, fn: (items: DiscussionComment[]) => DiscussionComment[], totalDelta = 0): InfiniteData<CommentPage> => ({
  ...d,
  pages: d.pages.map((p, i) => ({ ...p, items: fn(p.items), total: i === 0 ? Math.max(0, p.total + totalDelta) : p.total })),
});

/** The text and standing a deleted contribution keeps on screen (replies below it stay put). */
export function asDeleted<T extends { status: string; body: string | null; author: unknown }>(item: T): T {
  return { ...item, status: "deleted", body: null, author: null };
}

/** Apply `fn` to every cached query under `key` and return an undo that puts each one back exactly as it was. */
export function patchQueries<T>(qc: QueryClient, key: readonly unknown[], fn: (data: T) => T): () => void {
  const snapshot = qc.getQueriesData<T>({ queryKey: key });
  for (const [k, data] of snapshot) if (data !== undefined) qc.setQueryData<T>(k, fn(data));
  return () => {
    for (const [k, data] of snapshot) qc.setQueryData(k, data);
  };
}

let counter = 0;
export const tempId = () => `pending-${Date.now()}-${++counter}`;
export const isTemp = (id: string) => id.startsWith("pending-");
