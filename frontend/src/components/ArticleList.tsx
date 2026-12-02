import { Bookmark, BookmarkCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { track } from "../hooks/useInteractions";
import type { ArticleBrief } from "../types";
import { useAgo, useT } from "../i18n";
import { ArticleImage } from "./common";

export function ArticleList({ items, isSaved, onSave }: { items: ArticleBrief[]; isSaved: (id: string) => boolean; onSave: (id: string) => void }) {
  const t = useT();
  const ago = useAgo();
  return (
    <ul className="divide-y divide-rule border-y border-rule">
      {items.map((a) => (
        <li key={a.id} className="flex gap-4 py-5 sm:gap-6" data-testid="article-row">
          <div className="min-w-0 flex-1">
            <p className="label">
              {a.source_name} · {ago(a.published_at)}
              {a.category && <span> · {t(a.category)}</span>}
            </p>
            <h3 className="mt-1.5 font-serif text-xl font-bold leading-snug sm:text-2xl" lang={a.title_language ?? "en"} title={a.original_title ?? undefined}>
              <Link to={`/app/article/${a.id}`} onClick={() => track(a.id, "OPEN")} className="headline-link">
                {a.title}
              </Link>
            </h3>
            {a.description && <p className="mt-2 line-clamp-2 font-text text-[0.9375rem] text-ink-soft">{a.description}</p>}
            <button
              onClick={() => onSave(a.id)}
              aria-pressed={isSaved(a.id)}
              className={`mt-2 inline-flex items-center gap-1.5 text-xs ${isSaved(a.id) ? "text-accent" : "text-ink-mute hover:text-ink"}`}
            >
              {isSaved(a.id) ? <BookmarkCheck className="h-4 w-4" /> : <Bookmark className="h-4 w-4" />}
              {isSaved(a.id) ? t("Saved") : t("Save")}
            </button>
          </div>
          <div className="hidden w-36 shrink-0 sm:block">
            <ArticleImage src={a.image_url} ratio="aspect-[4/3]" />
          </div>
        </li>
      ))}
    </ul>
  );
}
