import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ArticleList } from "../components/ArticleList";
import { ErrorState, PageHeading, Spinner } from "../components/common";
import { useSaved } from "../hooks/useSaved";
import { useT } from "../i18n";
import { errorMessage } from "../services/api";
import { discussionApi, savedApi } from "../services/endpoints";
import { useAgo } from "../i18n";

/** Posts and replies you saved to come back to. Private to you; withdrawn or hidden words drop out of the list. */
function SavedDiscussions() {
  const t = useT();
  const ago = useAgo();
  const q = useInfiniteQuery({
    queryKey: ["discussion-bookmarks"],
    queryFn: ({ pageParam }) => discussionApi.bookmarks(pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const items = q.data?.pages.flatMap((p) => p.items) ?? [];
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />;
  if (items.length === 0) return <p className="py-12 text-center text-ink-soft">{t("You haven't saved any discussions yet. Use Save under a post or reply.")}</p>;
  return (
    <div data-testid="saved-discussions">
      <ul className="divide-y divide-rule border-y border-rule">
        {items.map((s) => (
          <li key={s.id} className="py-4">
            <Link to={s.link} className="headline-link font-serif text-lg font-bold leading-snug">
              {s.post_title}
            </Link>
            <p className="mt-1 line-clamp-2 font-text text-[0.9375rem] text-ink-soft">{s.text}</p>
            <p className="mt-1 text-xs text-ink-mute">
              {s.kind === "comment" ? t("A reply") : t("A post")}
              {s.author ? ` · ${s.author}` : ""} · {t("saved {when}", { when: ago(s.created_at) })} · {s.story_title}
            </p>
          </li>
        ))}
      </ul>
      {q.hasNextPage && (
        <div className="mt-6 text-center">
          <button className="btn-ghost" disabled={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>
            {q.isFetchingNextPage ? t("Loading…") : t("Show more")}
          </button>
        </div>
      )}
    </div>
  );
}

export function SavedPage() {
  const t = useT();
  const [tab, setTab] = useState<"stories" | "discussions">("stories");
  const [q, setQ] = useState("");
  const { isSaved, toggle } = useSaved();
  const query = useQuery({ queryKey: ["saved-list", q], queryFn: () => savedApi.list(q), placeholderData: (prev) => prev });
  const items = query.data?.items ?? [];

  return (
    <div>
      <PageHeading kicker="Your library" title="My Saved News" />
      <div role="tablist" aria-label={t("Saved")} className="mb-6 inline-flex border border-ink text-sm">
        {(["stories", "discussions"] as const).map((id, i) => (
          <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)} className={`px-4 py-1.5 font-semibold ${i > 0 ? "border-l border-ink" : ""} ${tab === id ? "bg-ink text-paper" : "hover:bg-paper-deep"}`}>
            {id === "stories" ? t("Stories") : t("Discussions")}
          </button>
        ))}
      </div>
      {tab === "discussions" ? <SavedDiscussions /> : <>
      <input className="input mb-8" placeholder={t("Search your saved stories")} aria-label={t("Search saved")} value={q} onChange={(e) => setQ(e.target.value)} />
      {query.isLoading && <Spinner />}
      {query.isError && <ErrorState message={errorMessage(query.error)} onRetry={() => query.refetch()} />}
      {query.isSuccess && items.length === 0 && (
        <div className="py-12 text-center text-ink-soft">
          {q ? (
            <p>{t("Nothing saved matches “{q}”.", { q })}</p>
          ) : (
            <>
              <p>{t("You haven't saved anything yet.")}</p>
              <Link to="/app" className="mt-3 inline-block underline underline-offset-4 hover:text-accent">
                {t("Open today's edition")}
              </Link>
            </>
          )}
        </div>
      )}
      {items.length > 0 && <ArticleList items={items} isSaved={isSaved} onSave={toggle} />}
      </>}
    </div>
  );
}
