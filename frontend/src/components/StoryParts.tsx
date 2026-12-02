import { Bookmark, BookmarkCheck, ExternalLink, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { useId, useState } from "react";
import type { Story } from "../types";
import { useT } from "../i18n";
import { FollowButton } from "./FollowButton";

export interface StoryHandlers {
  isSaved: (id: string) => boolean;
  onSave: (id: string) => void;
  reactions: Record<string, "LIKE" | "DISLIKE" | "SKIP">;
  onReact: (id: string, type: "LIKE" | "DISLIKE" | "SKIP") => void;
}

export function StoryActions({ story, h, compact }: { story: Story; h: StoryHandlers; compact?: boolean }) {
  const t = useT();
  const id = story.article.id;
  const saved = h.isSaved(id);
  const r = h.reactions[id];
  const btn = "inline-flex items-center gap-1.5 p-1.5 text-ink-mute transition hover:text-ink";
  return (
    <div className="flex items-center gap-1 text-xs">
      <button className={`${btn} ${saved ? "!text-accent" : ""}`} onClick={() => h.onSave(id)} aria-pressed={saved} aria-label={saved ? t("Remove from saved") : t("Save story")}>
        {saved ? <BookmarkCheck className="h-4 w-4" /> : <Bookmark className="h-4 w-4" />}
        {!compact && <span>{saved ? t("Saved") : t("Save")}</span>}
      </button>
      <FollowButton articleId={id} compact={compact} />
      <button className={`${btn} ${r === "LIKE" ? "!text-accent" : ""}`} onClick={() => h.onReact(id, "LIKE")} aria-pressed={r === "LIKE"} aria-label={t("More like this")}>
        <ThumbsUp className="h-4 w-4" />
      </button>
      <button className={`${btn} ${r === "DISLIKE" ? "!text-accent" : ""}`} onClick={() => h.onReact(id, "DISLIKE")} aria-pressed={r === "DISLIKE"} aria-label={t("Less like this")}>
        <ThumbsDown className="h-4 w-4" />
      </button>
      <button className={btn} onClick={() => h.onReact(id, "SKIP")} aria-label={t("Skip this story")}>
        <X className="h-4 w-4" />
      </button>
    </div>
  );
}

/** "Why this story?" — plain-language reasons, never raw scores. */
export function WhyThisStory({ reasons, summary }: { reasons: string[]; summary?: string | null }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const panel = useId();
  if (!reasons.length) return null;
  return (
    <div className="text-sm">
      <button type="button" aria-expanded={open} aria-controls={panel} onClick={() => setOpen((o) => !o)} className="label underline-offset-4 hover:text-accent hover:underline">
        {t("Why this story?")}
      </button>
      {open && (
        <div id={panel} className="mt-2 border-l-2 border-accent bg-paper-deep px-3.5 py-3">
          <p className="mb-1.5 font-semibold text-ink">{t("Why you're seeing this")}</p>
          <ul className="space-y-1 text-ink-soft">
            {reasons.map((x) => (
              <li key={x} className="flex gap-2">
                <span className="text-accent" aria-hidden>
                  ✓
                </span>
                <span>{t(x)}</span>
              </li>
            ))}
          </ul>
          {summary && <p className="mt-2 text-xs italic text-ink-mute">{t(summary)}</p>}
        </div>
      )}
    </div>
  );
}

export function SourceLine({ story, ago }: { story: Story; ago: string }) {
  const t = useT();
  const n = story.article.coverage_count;
  return (
    <p className="label">
      {story.article.source_name} · {ago}
      {n > 1 && <span className="text-accent"> · {t("{n} outlets", { n })}</span>}
    </p>
  );
}

export function OriginalLink({ url, className = "" }: { url: string; className?: string }) {
  const t = useT();
  return (
    <a href={url} target="_blank" rel="noopener noreferrer" className={`inline-flex items-center gap-1 text-xs font-medium text-ink-soft hover:text-accent ${className}`}>
      {t("Read original")} <ExternalLink className="h-3 w-3" aria-hidden />
    </a>
  );
}
