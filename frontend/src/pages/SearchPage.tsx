import { useInfiniteQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { FormEvent, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ArticleList } from "../components/ArticleList";
import { ErrorState, PageHeading, Spinner } from "../components/common";
import { CountryPicker } from "../components/CountryPicker";
import { useAuth } from "../context/AuthContext";
import { useSaved } from "../hooks/useSaved";
import { useT } from "../i18n";
import { errorMessage } from "../services/api";
import { newsApi } from "../services/endpoints";

export function SearchPage() {
  const t = useT();
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const q = params.get("q")?.trim() ?? "";
  const sort = (params.get("sort") as "relevance" | "recent" | null) ?? "relevance";
  const [text, setText] = useState(q);
  const { isSaved, toggle } = useSaved();

  const query = useInfiniteQuery({
    queryKey: ["search", q, sort, user?.country, user?.region],
    queryFn: ({ pageParam }) => (q ? newsApi.search(q, pageParam, sort) : newsApi.browse(pageParam)),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.has_more ? last.page + 1 : undefined),
  });
  const items = query.data?.pages.flatMap((p) => p.items) ?? [];

  function submit(e: FormEvent) {
    e.preventDefault();
    const next = new URLSearchParams(params);
    if (text.trim()) next.set("q", text.trim());
    else next.delete("q");
    setParams(next);
  }

  return (
    <div>
      <PageHeading kicker="Search" title={q ? t("Results for “{q}”", { q }) : "All the news"}>
        {q ? "Keyword and meaning-based matches, newest and most relevant first." : "Browse everything we've gathered. Your personalized edition lives on the front page."}
      </PageHeading>

      <div className="mb-5">
        <CountryPicker />
      </div>

      <form onSubmit={submit} className="mb-8 flex flex-col gap-3 sm:flex-row" role="search">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3.5 top-3.5 h-4 w-4 text-ink-mute" aria-hidden />
          <input className="input !pl-10" placeholder={t("Try “AI agents”, “Tesla”, “Indian startups”…")} aria-label={t("Search news")} value={text} onChange={(e) => setText(e.target.value)} />
        </div>
        <button className="btn">{t("Search")}</button>
        {q && (
          <select
            aria-label={t("Sort")}
            className="input sm:!w-auto"
            value={sort}
            onChange={(e) => {
              const next = new URLSearchParams(params);
              next.set("sort", e.target.value);
              setParams(next);
            }}
          >
            <option value="relevance">{t("Most relevant")}</option>
            <option value="recent">{t("Most recent")}</option>
          </select>
        )}
      </form>

      {query.isLoading && <Spinner label="Searching" />}
      {query.isError && <ErrorState message={errorMessage(query.error)} onRetry={() => query.refetch()} />}
      {!query.isLoading && !query.isError && items.length === 0 && (
        <p className="py-12 text-center text-ink-soft">{t("No stories matched “{q}”. Try a broader term or a different spelling.", { q })}</p>
      )}
      {items.length > 0 && <ArticleList items={items} isSaved={isSaved} onSave={toggle} />}
      {query.hasNextPage && (
        <div className="mt-8 text-center">
          <button className="btn-ghost" disabled={query.isFetchingNextPage} onClick={() => query.fetchNextPage()}>
            {query.isFetchingNextPage ? t("Loading…") : t("Show more")}
          </button>
        </div>
      )}
    </div>
  );
}
