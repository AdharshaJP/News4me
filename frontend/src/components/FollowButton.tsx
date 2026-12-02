import { Check, Route } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useThreadFollows } from "../hooks/useThreads";
import { useT } from "../i18n";

const CONFIRMATION = "Added to your next edition.";

/** Calm confirmation: plain text for a few seconds, no toast stack, no counters. */
function useConfirmation() {
  const [shown, setShown] = useState<string | null>(null);
  useEffect(() => {
    if (!shown) return;
    const t = window.setTimeout(() => setShown(null), 5000);
    return () => window.clearTimeout(t);
  }, [shown]);
  return { shown, show: setShown };
}

export function FollowButton({ articleId, compact, variant = "icon" }: { articleId: string; compact?: boolean; variant?: "icon" | "button" }) {
  const t = useT();
  const { threadFor, follow, unfollow, error } = useThreadFollows();
  const { shown, show } = useConfirmation();
  const threadId = threadFor(articleId);
  const busy = follow.isPending || unfollow.isPending;

  function toggle() {
    if (threadId) unfollow.mutate(threadId);
    else follow.mutate({ article_id: articleId }, { onSuccess: (r) => show(r.message ?? CONFIRMATION) });
  }

  const label = threadId ? t("Following") : t("Follow story");
  const cls =
    variant === "button"
      ? `btn-ghost ${threadId ? "!bg-ink !text-paper" : ""}`
      : `inline-flex items-center gap-1.5 p-1.5 transition hover:text-ink ${threadId ? "text-accent" : "text-ink-mute"}`;
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <button type="button" className={cls} onClick={toggle} disabled={busy} aria-pressed={!!threadId} aria-label={threadId ? t("Stop following this story") : t("Follow this story")}>
        {threadId ? <Check className="h-4 w-4" aria-hidden /> : <Route className="h-4 w-4" aria-hidden />}
        {(variant === "button" || !compact) && <span>{label}</span>}
      </button>
      <span role="status" aria-live="polite" className="text-xs text-ink-soft">
        {shown ? t(shown) : null}
        {error && !shown && <span className="text-accent">{t(error)}</span>}
      </span>
    </span>
  );
}

/** Follow an ongoing story from a "Recently explored" phrase. */
export function FollowPhraseButton({ phrase }: { phrase: string }) {
  const t = useT();
  const { follow, error } = useThreadFollows();
  const { shown, show } = useConfirmation();
  const result = follow.data;
  return (
    <span className="inline-flex items-center">
      {result ? (
        <Link to={`/app/threads/${result.thread.id}`} className="border-l border-rule px-2.5 py-1.5 text-xs text-accent hover:underline">
          {t(shown ?? "Following")} →
        </Link>
      ) : (
        <button
          type="button"
          className="border-l border-rule px-2.5 py-1.5 text-xs text-ink-soft hover:text-accent disabled:opacity-50"
          disabled={follow.isPending}
          aria-label={t("Follow the story: {phrase}", { phrase })}
          onClick={() => follow.mutate({ query: phrase }, { onSuccess: (r) => show(r.message ?? CONFIRMATION) })}
          title={error ?? undefined}
        >
          {error ? t("Not found") : t("+ Follow")}
        </button>
      )}
    </span>
  );
}
