import { Bookmark, Link2 } from "lucide-react";
import { useState } from "react";
import { useBookmark, useFollowDiscussion, useReact } from "../../discussion/hooks";
import { useT } from "../../i18n";
import { errorMessage } from "../../services/api";
import type { Engagement, FollowLevel, ReactionKind } from "../../types";

const action = "inline-flex items-center gap-1 text-xs font-medium text-ink-soft underline-offset-4 hover:text-accent hover:underline";

export const REACTIONS: { id: ReactionKind; label: string; hint: string }[] = [
  { id: "insightful", label: "Insightful", hint: "Made me think differently" },
  { id: "helpful", label: "Helpful", hint: "Cleared something up" },
  { id: "interesting", label: "Interesting", hint: "Worth a closer look" },
];

/** Three quiet reactions. Only counts are shown: never who gave them, and never a total for a person. */
export function ReactionBar({ kind, id, item, own }: { kind: "post" | "comment"; id: string; item: Engagement; own: boolean }) {
  const t = useT();
  const react = useReact(kind);
  const [error, setError] = useState<string | null>(null);
  const mine = new Set(item.my_reactions ?? []);
  return (
    <span className="inline-flex flex-wrap items-center gap-1.5" role="group" aria-label={t("Reactions")} data-testid="reactions">
      {REACTIONS.map((r) => {
        const n = item.reactions?.[r.id] ?? 0;
        if (own && n === 0) return null; // your own words can't be reacted to; there is nothing to show
        const on = mine.has(r.id);
        return (
          <button
            key={r.id}
            type="button"
            aria-pressed={on}
            disabled={own}
            title={own ? t("You can't react to your own words.") : t(r.hint)}
            onClick={() => {
              setError(null);
              react.mutate({ id, reaction: r.id, on: !on }, { onError: (e) => setError(errorMessage(e)) });
            }}
            className={`rounded-full border px-2 py-0.5 text-xs transition disabled:cursor-default ${on ? "border-accent bg-accent/10 text-accent" : "border-rule text-ink-soft hover:border-ink hover:text-ink"}`}
          >
            {t(r.label)}
            {n > 0 && <span className="ml-1 tabular-nums">{n}</span>}
          </button>
        );
      })}
      {error && (
        <span role="alert" className="text-xs text-accent">
          {t(error)}
        </span>
      )}
    </span>
  );
}

export function SaveToggle({ kind, id, saved }: { kind: "post" | "comment"; id: string; saved: boolean }) {
  const t = useT();
  const bookmark = useBookmark(kind);
  return (
    <button type="button" className={action} aria-pressed={saved} onClick={() => bookmark.mutate({ id, on: !saved })} title={saved ? t("Remove from your saved discussions") : t("Save this to read again")}>
      <Bookmark className={`h-3.5 w-3.5 ${saved ? "fill-current text-accent" : ""}`} aria-hidden />
      {saved ? t("Saved") : t("Save for later")}
    </button>
  );
}

/** The address of exactly this post or reply. Only signed-in readers can open it. */
export function discussionUrl(postId: string, commentId?: string): string {
  return `${window.location.origin}/app/discussion/${postId}${commentId ? `?comment=${commentId}` : ""}`;
}

export function CopyLink({ postId, commentId }: { postId: string; commentId?: string }) {
  const t = useT();
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  async function copy() {
    try {
      await navigator.clipboard.writeText(discussionUrl(postId, commentId));
      setState("done");
    } catch {
      setState("failed");
    }
    setTimeout(() => setState("idle"), 2500);
  }
  return (
    <button type="button" className={action} onClick={copy} title={t("Copy a link to this")}>
      <Link2 className="h-3.5 w-3.5" aria-hidden />
      <span aria-live="polite">{state === "done" ? t("Link copied") : state === "failed" ? t("Couldn't copy") : t("Copy link")}</span>
    </button>
  );
}

const LEVELS: { id: FollowLevel | "none"; label: string; hint: string }[] = [
  { id: "none", label: "Not following", hint: "No notifications from this discussion" },
  { id: "important", label: "Important replies", hint: "Replies to you, mentions, and people you follow" },
  { id: "all", label: "All replies", hint: "Every new reply" },
];

export function FollowDiscussion({ postId, level }: { postId: string; level: FollowLevel | null | undefined }) {
  const t = useT();
  const follow = useFollowDiscussion();
  const [error, setError] = useState<string | null>(null);
  const current = level ?? "none";
  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <label className="text-xs text-ink-soft" htmlFor={`follow-${postId}`}>
        {t("Follow this discussion")}
      </label>
      <select
        id={`follow-${postId}`}
        className="border border-rule bg-paper px-1.5 py-0.5 text-xs"
        value={current}
        title={t(LEVELS.find((l) => l.id === current)?.hint ?? "")}
        onChange={(e) => {
          setError(null);
          const v = e.target.value as FollowLevel | "none";
          follow.mutate({ id: postId, level: v === "none" ? null : v }, { onError: (err) => setError(errorMessage(err)) });
        }}
      >
        {LEVELS.map((l) => (
          <option key={l.id} value={l.id}>
            {t(l.label)}
          </option>
        ))}
      </select>
      {error && (
        <span role="alert" className="text-xs text-accent">
          {t(error)}
        </span>
      )}
    </span>
  );
}
