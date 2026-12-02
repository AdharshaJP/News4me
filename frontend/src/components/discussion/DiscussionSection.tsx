import { useState } from "react";
import { Link } from "react-router-dom";
import { useCreatePost, usePosts, useVote } from "../../discussion/hooks";
import { useT } from "../../i18n";
import { errorMessage } from "../../services/api";
import type { DiscussionPost, PostSort } from "../../types";
import { Notice, Spinner } from "../common";
import { Byline, Composer, LIMITS, NameGate, POST_SORTS, SortPicker, VoteControl } from "./parts";
import { ReactionBar, SaveToggle } from "./engage";

function PostRow({ p }: { p: DiscussionPost }) {
  const t = useT();
  const vote = useVote("post");
  const [error, setError] = useState<string | null>(null);
  const snippet = (p.body ?? "").replace(/\s+/g, " ").slice(0, 180);
  return (
    <li className={`py-5 ${p.pending ? "opacity-70" : ""}`} data-testid="post-row">
      <h3 className="font-serif text-xl font-bold leading-snug">
        {p.pending ? (
          p.title
        ) : (
          <Link to={`/app/discussion/${p.id}`} className="headline-link">
            {p.title}
          </Link>
        )}
      </h3>
      <div className="mt-1">
        <Byline author={p.author} createdAt={p.created_at} editedAt={p.edited_at} pending={p.pending} status={p.status} />
      </div>
      {snippet && <p className="mt-2 line-clamp-2 font-text text-[0.9375rem] text-ink-soft">{snippet}</p>}
      <div className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-ink-mute">
        {!p.pending && (
          <VoteControl
            noun="post"
            score={p.score}
            myVote={p.my_vote}
            disabled={p.is_mine}
            reason={t("You can't vote on your own post.")}
            onVote={(value) => {
              setError(null);
              vote.mutate({ id: p.id, value }, { onError: (e) => setError(errorMessage(e)) });
            }}
          />
        )}
        {!p.pending && <ReactionBar kind="post" id={p.id} item={p} own={p.is_mine} />}
        <span>
          {p.comment_count} {p.comment_count === 1 ? t("reply") : t("replies")}
        </span>
        {!p.pending && <SaveToggle kind="post" id={p.id} saved={!!p.bookmarked} />}
        {!p.pending && (
          <Link to={`/app/discussion/${p.id}`} className="font-medium text-ink-soft underline underline-offset-4 hover:text-accent">
            {t("Read and reply")}
          </Link>
        )}
      </div>
      {error && (
        <p role="alert" className="mt-1 text-xs text-accent">
          {t(error)}
        </p>
      )}
    </li>
  );
}

/** Reader discussion under a story. These are readers' opinions; the reporting is the publisher's. */
export function DiscussionSection({ articleId }: { articleId: string }) {
  const t = useT();
  const [sort, setSort] = useState<PostSort>("relevant");
  const q = usePosts(articleId, sort);
  const create = useCreatePost(articleId);
  const [composer, setComposer] = useState<{ title: string; body: string; error?: string } | null>(null);
  const items = q.data?.pages.flatMap((p) => p.items) ?? [];
  const total = q.data?.pages[0]?.total ?? 0;

  function submit(title: string, body: string) {
    setComposer(null); // the post shows up at once; if the server says no, the draft comes back with the reason
    create.mutate({ title, body }, { onError: (e) => setComposer({ title, body, error: errorMessage(e) }) });
  }

  return (
    <section className="mt-14" aria-label={t("Readers' discussion")} data-testid="discussion">
      <h2 className="section-title sec-rule">{t("Readers' discussion")}</h2>
      <p className="mt-2 max-w-2xl text-sm text-ink-soft">{t("Posts here are readers' opinions, not News4me's reporting. Please keep it civil and to the story.")}</p>

      <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
        <SortPicker value={sort} onChange={setSort} sorts={POST_SORTS} />
        {!composer && (
          <button className="btn-ghost !py-1.5" onClick={() => setComposer({ title: "", body: "" })}>
            {t("Start a post")}
          </button>
        )}
      </div>

      {composer && (
        <div className="mt-4 border border-rule bg-paper-deep p-4" data-testid="post-composer">
          <NameGate>
            <Composer withTitle label="Post" placeholder="What do you want to say about this story?" bodyMax={LIMITS.post} initialTitle={composer.title} initialBody={composer.body} submitLabel="Post" error={composer.error} autoFocus onSubmit={(v) => submit(v.title, v.body)} onCancel={() => setComposer(null)} />
          </NameGate>
        </div>
      )}

      {q.isLoading && <Spinner label="Loading the discussion" />}
      {q.isError && (
        <div className="mt-4">
          <Notice tone="error">
            {t(errorMessage(q.error, "We couldn't load the discussion."))}{" "}
            <button className="font-medium underline underline-offset-4" onClick={() => q.refetch()}>
              {t("Try again")}
            </button>
          </Notice>
        </div>
      )}
      {q.isSuccess && items.length === 0 && !composer && <p className="py-8 text-center text-ink-soft">{t("No one has started a discussion on this story yet. Be the first.")}</p>}

      {items.length > 0 && (
        <>
          <p className="mt-4 text-xs text-ink-mute">
            {total} {total === 1 ? t("post") : t("posts")}
          </p>
          <ul className="divide-y divide-rule border-y border-rule" data-testid="post-list">
            {items.map((p) => (
              <PostRow key={p.id} p={p} />
            ))}
          </ul>
        </>
      )}
      {q.hasNextPage && (
        <div className="mt-6 text-center">
          <button className="btn-ghost" disabled={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>
            {q.isFetchingNextPage ? t("Loading…") : t("Show more posts")}
          </button>
        </div>
      )}
    </section>
  );
}
