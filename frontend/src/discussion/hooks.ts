import { InfiniteData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../context/AuthContext";
import { discussionApi } from "../services/endpoints";
import type { CommentPage, DiscussionComment, DiscussionPost, DiscussionSort, FollowLevel, PostPage, PostSort, ReactionKind, ReportReason } from "../types";
import { asDeleted, insertReply, keys, mapCommentPages, mapPostPages, mapTree, patchQueries, tempId, withVote } from "./cache";

// ---------------------------------------------------------------- reading

export function usePosts(articleId: string, sort: PostSort) {
  return useInfiniteQuery({
    queryKey: keys.posts(articleId, sort),
    queryFn: ({ pageParam }) => discussionApi.posts(articleId, sort, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last: PostPage) => last.next_cursor ?? undefined,
  });
}

export function usePost(postId: string) {
  return useQuery({ queryKey: keys.post(postId), queryFn: () => discussionApi.post(postId), retry: false });
}

/** `focus` is a reply someone linked to: its thread is brought to the top of the first page. */
export function useComments(postId: string, sort: DiscussionSort, focus?: string) {
  return useInfiniteQuery({
    queryKey: keys.comments(postId, sort, focus),
    queryFn: ({ pageParam }) => discussionApi.comments(postId, sort, pageParam, focus),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last: CommentPage) => last.next_cursor ?? undefined,
  });
}

// ---------------------------------------------------------------- shared patchers
// Every optimistic change returns an undo. If the server refuses, the undo puts the screen back exactly as it was.

type PostLists = InfiniteData<PostPage>;
type CommentLists = InfiniteData<CommentPage>;

const patchPostEverywhere = (qc: ReturnType<typeof useQueryClient>, id: string, fn: (p: DiscussionPost) => DiscussionPost) => {
  const undoLists = patchQueries<PostLists>(qc, keys.postsOf, (d) => mapPostPages(d, (items) => items.map((p) => (p.id === id ? fn(p) : p))));
  const undoOne = patchQueries<DiscussionPost>(qc, keys.postOne, (p) => (p.id === id ? fn(p) : p));
  return () => {
    undoLists();
    undoOne();
  };
};

const patchComment = (qc: ReturnType<typeof useQueryClient>, id: string, fn: (c: DiscussionComment) => DiscussionComment) =>
  patchQueries<CommentLists>(qc, ["discussion", "comments"], (d) => mapCommentPages(d, (items) => mapTree(items, id, fn)));

// ---------------------------------------------------------------- votes

export function useVote(kind: "post" | "comment") {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, value }: { id: string; value: -1 | 0 | 1 }) => discussionApi.vote(kind, id, value),
    onMutate: async ({ id, value }) => {
      await qc.cancelQueries({ queryKey: keys.all });
      return { undo: kind === "post" ? patchPostEverywhere(qc, id, (p) => withVote(p, value)) : patchComment(qc, id, (c) => withVote(c, value)) };
    },
    onError: (_e, _v, ctx) => ctx?.undo(),
    // the server has the final say on the number
    onSuccess: (res, { id }) => {
      const set = <T extends { score: number; my_vote: number }>(x: T): T => ({ ...x, score: res.score, my_vote: res.my_vote });
      if (kind === "post") patchPostEverywhere(qc, id, set);
      else patchComment(qc, id, set);
    },
  });
}

// ---------------------------------------------------------------- reactions, saving and following a discussion

/** One kind of reaction on or off. The screen changes at once; the server's counts replace the guess when they arrive. */
export function useReact(kind: "post" | "comment") {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reaction, on }: { id: string; reaction: ReactionKind; on: boolean }) => discussionApi.react(kind, id, reaction, on),
    onMutate: async ({ id, reaction, on }) => {
      await qc.cancelQueries({ queryKey: keys.all });
      const flip = <T extends { reactions?: Partial<Record<ReactionKind, number>>; my_reactions?: ReactionKind[] }>(x: T): T => {
        const mine = new Set(x.my_reactions ?? []);
        if (on) mine.add(reaction);
        else mine.delete(reaction);
        return { ...x, my_reactions: [...mine], reactions: { ...x.reactions, [reaction]: Math.max(0, (x.reactions?.[reaction] ?? 0) + (on ? 1 : -1)) } };
      };
      return { undo: kind === "post" ? patchPostEverywhere(qc, id, flip) : patchComment(qc, id, flip) };
    },
    onError: (_e, _v, ctx) => ctx?.undo(),
    onSuccess: (res, { id }) => {
      const set = <T extends object>(x: T): T => ({ ...x, reactions: res.reactions, my_reactions: res.my_reactions });
      if (kind === "post") patchPostEverywhere(qc, id, set);
      else patchComment(qc, id, set);
    },
  });
}

export function useBookmark(kind: "post" | "comment") {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, on }: { id: string; on: boolean }) => discussionApi.bookmark(kind, id, on),
    onMutate: async ({ id, on }) => {
      await qc.cancelQueries({ queryKey: keys.all });
      return { undo: kind === "post" ? patchPostEverywhere(qc, id, (p) => ({ ...p, bookmarked: on })) : patchComment(qc, id, (c) => ({ ...c, bookmarked: on })) };
    },
    onError: (_e, _v, ctx) => ctx?.undo(),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["discussion-bookmarks"] }),
  });
}

export function useFollowDiscussion() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, level }: { id: string; level: FollowLevel | null }) => discussionApi.followDiscussion(id, level),
    onMutate: async ({ id, level }) => {
      await qc.cancelQueries({ queryKey: keys.all });
      return { undo: patchPostEverywhere(qc, id, (p) => ({ ...p, follow_level: level })) };
    },
    onError: (_e, _v, ctx) => ctx?.undo(),
  });
}

// ---------------------------------------------------------------- posts

export function useCreatePost(articleId: string) {
  const qc = useQueryClient();
  const { user } = useAuth();
  return useMutation({
    mutationFn: (v: { title: string; body: string }) => discussionApi.createPost(articleId, v),
    onMutate: async (v) => {
      await qc.cancelQueries({ queryKey: keys.all });
      const id = tempId();
      const temp: DiscussionPost = {
        id, article_id: articleId, title: v.title.trim(), body: v.body.trim(), author: { name: user?.display_name ?? "You", is_you: true },
        created_at: new Date().toISOString(), edited_at: null, status: "ok", score: 0, my_vote: 0, comment_count: 0, is_mine: true, pending: true,
      };
      const undo = patchQueries<PostLists>(qc, ["discussion", "posts", articleId], (d) => ({ ...mapPostPages(d, (items) => items), pages: d.pages.map((p, i) => (i === 0 ? { ...p, items: [temp, ...p.items], total: p.total + 1 } : p)) }));
      return { id, undo };
    },
    onError: (_e, _v, ctx) => ctx?.undo(),
    onSuccess: (server, _v, ctx) => {
      patchQueries<PostLists>(qc, ["discussion", "posts", articleId], (d) => mapPostPages(d, (items) => items.map((p) => (p.id === ctx?.id ? server : p))));
    },
  });
}

export function useEditPost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...b }: { id: string; title?: string; body?: string }) => discussionApi.editPost(id, b),
    onMutate: async ({ id, title, body }) => {
      await qc.cancelQueries({ queryKey: keys.all });
      return { undo: patchPostEverywhere(qc, id, (p) => ({ ...p, title: title?.trim() ?? p.title, body: body?.trim() ?? p.body, edited_at: new Date().toISOString() })) };
    },
    onError: (_e, _v, ctx) => ctx?.undo(),
    onSuccess: (server) => patchPostEverywhere(qc, server.id, () => server),
  });
}

export function useDeletePost() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id }: { id: string }) => discussionApi.deletePost(id),
    onMutate: async ({ id }) => {
      await qc.cancelQueries({ queryKey: keys.all });
      const undoLists = patchQueries<PostLists>(qc, keys.postsOf, (d) => mapPostPages(d, (items) => items.filter((p) => p.id !== id), -1));
      const undoOne = patchQueries<DiscussionPost>(qc, keys.postOne, (p) => (p.id === id ? asDeleted({ ...p, title: null }) : p));
      return { undo: () => { undoLists(); undoOne(); } };
    },
    onError: (_e, _v, ctx) => ctx?.undo(),
  });
}

// ---------------------------------------------------------------- comments

export function useCreateComment(postId: string) {
  const qc = useQueryClient();
  const { user } = useAuth();
  return useMutation({
    mutationFn: ({ body, parent }: { body: string; parent: DiscussionComment | null }) => discussionApi.createComment(postId, body, parent?.id ?? null),
    onMutate: async ({ body, parent }) => {
      await qc.cancelQueries({ queryKey: keys.all });
      const id = tempId();
      const temp: DiscussionComment = {
        id, post_id: postId, parent_id: parent?.id ?? null, depth: parent ? parent.depth + 1 : 1, body: body.trim(),
        author: { name: user?.display_name ?? "You", is_you: true }, created_at: new Date().toISOString(), edited_at: null, status: "ok",
        score: 0, my_vote: 0, is_mine: true, can_reply: false, replies: [], pending: true,
      };
      const undoTree = patchQueries<CommentLists>(qc, keys.commentsOf(postId), (d) => mapCommentPages(d, (items) => insertReply(items, parent?.id ?? null, temp), 1));
      const undoCount = patchPostEverywhere(qc, postId, (p) => ({ ...p, comment_count: p.comment_count + 1 }));
      return { id, undo: () => { undoTree(); undoCount(); } };
    },
    onError: (_e, _v, ctx) => ctx?.undo(),
    onSuccess: (server, _v, ctx) => {
      patchQueries<CommentLists>(qc, keys.commentsOf(postId), (d) => mapCommentPages(d, (items) => mapTree(items, ctx?.id ?? "", () => server)));
    },
  });
}

export function useEditComment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: string }) => discussionApi.editComment(id, body),
    onMutate: async ({ id, body }) => {
      await qc.cancelQueries({ queryKey: keys.all });
      return { undo: patchComment(qc, id, (c) => ({ ...c, body: body.trim(), edited_at: new Date().toISOString() })) };
    },
    onError: (_e, _v, ctx) => ctx?.undo(),
    onSuccess: (server) => patchComment(qc, server.id, (c) => ({ ...c, body: server.body, edited_at: server.edited_at })),
  });
}

export function useDeleteComment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id }: { id: string }) => discussionApi.deleteComment(id),
    onMutate: async ({ id }) => {
      await qc.cancelQueries({ queryKey: keys.all });
      return { undo: patchComment(qc, id, (c) => ({ ...asDeleted(c), can_reply: false })) };
    },
    onError: (_e, _v, ctx) => ctx?.undo(),
  });
}

// ---------------------------------------------------------------- reports (not optimistic: there is nothing to show until it is received)

export function useReport(kind: "post" | "comment") {
  return useMutation({ mutationFn: ({ id, reason, note }: { id: string; reason: ReportReason; note?: string }) => discussionApi.report(kind, id, { reason, note }) });
}

