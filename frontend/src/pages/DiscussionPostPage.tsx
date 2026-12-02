import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ErrorState, Spinner } from "../components/common";
import { CommentNode } from "../components/discussion/CommentNode";
import { CopyLink, FollowDiscussion, ReactionBar, SaveToggle } from "../components/discussion/engage";
import { Byline, Composer, LIMITS, NameGate, ReportBox, SortPicker, VoteControl, Words } from "../components/discussion/parts";
import { useComments, useCreateComment, useDeletePost, useEditPost, usePost, useVote } from "../discussion/hooks";
import { useT } from "../i18n";
import { errorMessage } from "../services/api";
import type { DiscussionSort } from "../types";

const action = "text-xs font-medium text-ink-soft underline-offset-4 hover:text-accent hover:underline";

/** One post with its whole conversation. */
export function DiscussionPostPage() {
  const t = useT();
  const { postId = "" } = useParams();
  const navigate = useNavigate();
  const [sort, setSort] = useState<DiscussionSort>("relevant");
  const [params] = useSearchParams();
  const focusId = params.get("comment") || undefined; // a link to one reply
  const post = usePost(postId);
  const comments = useComments(postId, sort, focusId);
  const vote = useVote("post");
  const edit = useEditPost();
  const del = useDeletePost();
  const create = useCreateComment(postId);
  const [editing, setEditing] = useState<{ title: string; body: string; error?: string } | null>(null);
  // `n` changes whenever the box should start over (after sending, or when a refused comment comes back), so the old text never lingers
  const [draft, setDraft] = useState<{ text: string; error?: string; n: number }>({ text: "", n: 0 });
  const [confirming, setConfirming] = useState(false);
  const [reporting, setReporting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (post.isLoading) return <Spinner label="Opening the post" />;
  if (post.isError || !post.data) {
    const missing = (post.error as { response?: { status?: number } } | null)?.response?.status === 404;
    return <ErrorState message={missing ? "That post could not be found." : errorMessage(post.error)} onRetry={missing ? () => navigate("/app") : () => post.refetch()} />;
  }
  const p = post.data;
  // a linked reply's thread is placed first and would also come up in its normal position, so show each thread once
  const items = [...new Map((comments.data?.pages.flatMap((pg) => pg.items) ?? []).map((c) => [c.id, c])).values()];
  const total = comments.data?.pages[0]?.total ?? 0;
  const open = p.status === "ok";

  function saveEdit(title: string, body: string) {
    setEditing(null);
    edit.mutate({ id: p.id, title, body }, { onError: (e) => setEditing({ title, body, error: errorMessage(e) }) });
  }

  function addComment(body: string) {
    setDraft((d) => ({ text: "", n: d.n + 1 }));
    create.mutate({ body, parent: null }, { onError: (e) => setDraft((d) => ({ text: body, error: errorMessage(e), n: d.n + 1 })) });
  }

  return (
    <article className="mx-auto max-w-reading" style={{ maxWidth: "44rem" }} data-testid="discussion-post">
      <Link to={`/app/article/${p.article_id}`} className="mb-6 inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-accent">
        <ArrowLeft className="h-4 w-4" aria-hidden /> {t("Back to the story")}
      </Link>

      {editing ? (
        <Composer withTitle label="Post" placeholder="" bodyMax={LIMITS.post} initialTitle={editing.title} initialBody={editing.body} submitLabel="Save changes" error={editing.error} autoFocus onSubmit={(v) => saveEdit(v.title, v.body)} onCancel={() => setEditing(null)} />
      ) : (
        <>
          <p className="label">{t("Readers' discussion")}</p>
          <h1 className="mt-2 font-serif text-3xl font-black leading-tight sm:text-4xl">{open ? p.title : t("This post is not available")}</h1>
          <div className="mt-2">
            <Byline author={p.author} createdAt={p.created_at} editedAt={p.edited_at} pending={p.pending} status={p.status} />
          </div>
          <div className="mt-4">
            <Words text={p.body} status={p.status} mentions={p.mentions} />
          </div>
        </>
      )}

      {open && !editing && (
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1">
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
          <ReactionBar kind="post" id={p.id} item={p} own={p.is_mine} />
          <SaveToggle kind="post" id={p.id} saved={!!p.bookmarked} />
          <CopyLink postId={p.id} />
          {p.is_mine ? (
            <>
              <button className={action} onClick={() => setEditing({ title: p.title ?? "", body: p.body ?? "" })}>
                {t("Edit")}
              </button>
              {confirming ? (
                <span className="text-xs">
                  {t("Delete this post?")}{" "}
                  <button
                    className="font-semibold text-accent underline underline-offset-4"
                    onClick={() => {
                      setConfirming(false);
                      setError(null);
                      del.mutate({ id: p.id }, { onSuccess: () => navigate(`/app/article/${p.article_id}`), onError: (e) => setError(errorMessage(e)) });
                    }}
                  >
                    {t("Delete")}
                  </button>{" "}
                  <button className="underline underline-offset-4" onClick={() => setConfirming(false)}>
                    {t("Keep")}
                  </button>
                </span>
              ) : (
                <button className={action} onClick={() => setConfirming(true)}>
                  {t("Delete")}
                </button>
              )}
            </>
          ) : (
            <button className={action} onClick={() => setReporting((r) => !r)}>
              {t("Report")}
            </button>
          )}
        </div>
      )}
      {open && !editing && (
        <div className="mt-3">
          <FollowDiscussion postId={p.id} level={p.follow_level} />
        </div>
      )}
      {error && (
        <p role="alert" className="mt-1 text-xs text-accent">
          {t(error)}
        </p>
      )}
      {reporting && <ReportBox kind="post" id={p.id} onClose={() => setReporting(false)} />}

      <section className="mt-10" aria-label={t("Replies")}>
        <h2 className="section-title sec-rule">
          {total} {total === 1 ? t("reply") : t("replies")}
        </h2>

        {open && (
          <div className="mt-4">
            <NameGate>
              <Composer key={draft.n} label="Add a comment" placeholder="Add your comment" bodyMax={LIMITS.comment} initialBody={draft.text} submitLabel="Comment" error={draft.error} onSubmit={(v) => addComment(v.body)} />
            </NameGate>
          </div>
        )}

        <div className="mt-5">
          <SortPicker value={sort} onChange={setSort} />
        </div>

        {comments.isLoading && <Spinner label="Loading replies" />}
        {comments.isError && <ErrorState message={errorMessage(comments.error, "We couldn't load the replies.")} onRetry={() => comments.refetch()} />}
        {comments.isSuccess && items.length === 0 && <p className="py-8 text-center text-ink-soft">{t("No replies yet.")}</p>}
        <div className="mt-6 space-y-6" data-testid="comments">
          {items.map((c) => (
            <CommentNode key={c.id} c={c} postId={p.id} focusId={focusId} />
          ))}
        </div>
        {comments.hasNextPage && (
          <div className="mt-8 text-center">
            <button className="btn-ghost" disabled={comments.isFetchingNextPage} onClick={() => comments.fetchNextPage()}>
              {comments.isFetchingNextPage ? t("Loading…") : t("Show more replies")}
            </button>
          </div>
        )}
      </section>
    </article>
  );
}
