import { useEffect, useRef, useState } from "react";
import { useCreateComment, useDeleteComment, useEditComment, useVote } from "../../discussion/hooks";
import { useT } from "../../i18n";
import { errorMessage } from "../../services/api";
import type { DiscussionComment } from "../../types";
import { CopyLink, ReactionBar, SaveToggle } from "./engage";
import { Byline, Composer, LIMITS, NameGate, ReportBox, VoteControl, Words } from "./parts";

const action = "text-xs font-medium text-ink-soft underline-offset-4 hover:text-accent hover:underline";

/** One reader's comment and everything beneath it. Nesting is drawn with thin rules, like a letters page. */
/** Is the linked-to reply this comment or somewhere beneath it? Such threads open by themselves. */
const holds = (c: DiscussionComment, id: string | undefined): boolean => !!id && (c.id === id || c.replies.some((r) => holds(r, id)));

/** Replies this deep, and beneath, start folded so a long thread stays readable. */
const FOLD_FROM_DEPTH = 3;

const countBelow = (x: DiscussionComment): number => x.replies.reduce((n, r) => n + 1 + countBelow(r), 0);

export function CommentNode({ c, postId, focusId }: { c: DiscussionComment; postId: string; focusId?: string }) {
  const t = useT();
  const vote = useVote("comment");
  const create = useCreateComment(postId);
  const edit = useEditComment();
  const del = useDeleteComment();
  const [reply, setReply] = useState<{ text: string; error?: string } | null>(null);
  const [editing, setEditing] = useState<{ text: string; error?: string } | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [reporting, setReporting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const ok = c.status === "ok" && !c.pending;
  const linked = c.id === focusId;
  const [folded, setFolded] = useState(() => c.depth >= FOLD_FROM_DEPTH && c.replies.length > 0 && !holds(c, focusId));
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (linked) ref.current?.scrollIntoView?.({ block: "center", behavior: "smooth" }); // the reply someone pointed you to
  }, [linked]);

  function submitReply(body: string) {
    setReply(null); // the reply appears straight away; if the server refuses, it comes back here with the words intact
    create.mutate({ body, parent: c }, { onError: (e) => setReply({ text: body, error: errorMessage(e) }) });
  }

  function saveEdit(body: string) {
    setEditing(null);
    edit.mutate({ id: c.id, body }, { onError: (e) => setEditing({ text: body, error: errorMessage(e) }) });
  }

  return (
    <article ref={ref} id={`comment-${c.id}`} data-testid="comment" aria-current={linked ? "location" : undefined} className={`${c.pending ? "opacity-70" : ""} ${linked ? "-mx-2 border-l-2 border-accent bg-paper-deep px-2 py-1" : ""}`}>
      <Byline author={c.author} createdAt={c.created_at} editedAt={c.edited_at} pending={c.pending} status={c.status} />

      {editing ? (
        <div className="mt-1">
          <Composer label="Edit your comment" placeholder="" bodyMax={LIMITS.comment} initialBody={editing.text} submitLabel="Save" error={editing.error} autoFocus onSubmit={(v) => saveEdit(v.body)} onCancel={() => setEditing(null)} />
        </div>
      ) : (
        <div className="mt-1">
          <Words text={c.body} status={c.status} mentions={c.mentions} />
        </div>
      )}

      {ok && !editing && (
        <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1" data-testid="comment-actions">
          <VoteControl
            noun="comment"
            score={c.score}
            myVote={c.my_vote}
            disabled={c.is_mine}
            reason={t("You can't vote on your own comment.")}
            onVote={(value) => {
              setError(null);
              vote.mutate({ id: c.id, value }, { onError: (e) => setError(errorMessage(e)) });
            }}
          />
          <ReactionBar kind="comment" id={c.id} item={c} own={c.is_mine} />
          {c.can_reply && (
            <button className={action} onClick={() => setReply({ text: "" })}>
              {t("Reply")}
            </button>
          )}
          {c.is_mine && (
            <>
              <button className={action} onClick={() => setEditing({ text: c.body ?? "" })}>
                {t("Edit")}
              </button>
              {confirming ? (
                <span className="text-xs">
                  {t("Delete this comment?")}{" "}
                  <button
                    className="font-semibold text-accent underline underline-offset-4"
                    onClick={() => {
                      setConfirming(false);
                      setError(null);
                      del.mutate({ id: c.id }, { onError: (e) => setError(errorMessage(e)) });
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
          )}
          <SaveToggle kind="comment" id={c.id} saved={!!c.bookmarked} />
          <CopyLink postId={postId} commentId={c.id} />
          {!c.is_mine && (
            <button className={action} onClick={() => setReporting((r) => !r)}>
              {t("Report")}
            </button>
          )}
        </div>
      )}

      {error && (
        <p role="alert" className="mt-1 text-xs text-accent">
          {t(error)}
        </p>
      )}
      {reporting && <ReportBox kind="comment" id={c.id} onClose={() => setReporting(false)} />}

      {reply && (
        <div className="mt-3">
          <NameGate>
            <Composer label={c.author?.name ? t("Reply to {name}", { name: c.author.name }) : t("Reply to this comment")} placeholder="Write a reply" bodyMax={LIMITS.comment} initialBody={reply.text} submitLabel="Reply" error={reply.error} autoFocus onSubmit={(v) => submitReply(v.body)} onCancel={() => setReply(null)} />
          </NameGate>
        </div>
      )}

      {c.replies.length > 0 && (
        <button className={`${action} mt-2 block`} aria-expanded={!folded} onClick={() => setFolded((f) => !f)}>
          {folded ? t("Show {n} replies", { n: countBelow(c) }) : t("Hide replies")}
        </button>
      )}
      {c.replies.length > 0 && !folded && (
        <div className="mt-3 space-y-5 border-l border-rule pl-3 sm:pl-5" data-testid="replies">
          {c.replies.map((r) => (
            <CommentNode key={r.id} c={r} postId={postId} focusId={focusId} />
          ))}
        </div>
      )}
    </article>
  );
}
