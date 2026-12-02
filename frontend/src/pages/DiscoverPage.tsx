import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { ErrorState, PageHeading, Spinner } from "../components/common";
import { Byline } from "../components/discussion/parts";
import { useT } from "../i18n";
import { errorMessage } from "../services/api";
import { discoverApi } from "../services/endpoints";
import type { DiscoverItem, DiscoverMode, DiscoverPeriod, FeedSort } from "../types";

type Tab = DiscoverMode | "following";

const TABS: { id: Tab; label: string; hint: string }[] = [
  { id: "trending", label: "Trending", hint: "Conversations many different readers are joining right now" },
  { id: "top", label: "Top", hint: "The best conversations of the period" },
  { id: "active", label: "Most active", hint: "Newest replies first" },
  { id: "discussed", label: "Most discussed", hint: "Most replies first" },
  { id: "following", label: "Following", hint: "What the people you follow are writing and joining" },
];
const PERIODS: { id: DiscoverPeriod; label: string }[] = [
  { id: "day", label: "Today" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
];
const FEED_SORTS: { id: FeedSort; label: string }[] = [
  { id: "latest", label: "Latest" },
  { id: "active", label: "Most active" },
  { id: "relevant", label: "Most relevant" },
];
const EMPTY: Record<Tab, string> = {
  trending: "Nothing is trending yet. A discussion trends when several different readers join it.",
  top: "No standout discussions in this period yet.",
  active: "No one has replied to anything in this period yet.",
  discussed: "No discussions with replies in this period yet.",
  following: "Nothing from the people you follow yet. Follow readers from their profile or the People page.",
};

function Row({ item }: { item: DiscoverItem }) {
  const t = useT();
  const p = item.post;
  const snippet = (p.body ?? "").replace(/\s+/g, " ").slice(0, 180);
  return (
    <li className="py-5" data-testid="discover-row">
      <h3 className="font-serif text-xl font-bold leading-snug">
        <Link to={`/app/discussion/${p.id}`} className="headline-link">
          {p.title}
        </Link>
      </h3>
      <div className="mt-1">
        <Byline author={p.author} createdAt={p.created_at} editedAt={p.edited_at} status={p.status} />
      </div>
      {snippet && <p className="mt-2 line-clamp-2 font-text text-[0.9375rem] text-ink-soft">{snippet}</p>}
      <p className="mt-2 text-xs text-ink-mute">
        {t("On the story")}:{" "}
        <Link to={`/app/article/${p.article_id}`} className="underline underline-offset-4 hover:text-accent">
          {item.story_title}
        </Link>
        {item.category ? ` · ${item.category}` : ""}
      </p>
      <p className="mt-1 text-xs text-ink-mute">
        {p.comment_count} {p.comment_count === 1 ? t("reply") : t("replies")}
        {item.why.length > 0 && <> · {t("{names} took part", { names: item.why.slice(0, 3).join(", ") + (item.why.length > 3 ? ` +${item.why.length - 3}` : "") })}</>}
      </p>
    </li>
  );
}

/** Where readers' conversations are browsed. It is separate from Today's Edition and never changes what is in it. */
export function DiscoverPage() {
  const t = useT();
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((x) => x.id === params.get("tab"))?.id ?? "trending") as Tab;
  const period = (PERIODS.find((x) => x.id === params.get("period"))?.id ?? "day") as DiscoverPeriod;
  const sort = (FEED_SORTS.find((x) => x.id === params.get("sort"))?.id ?? "latest") as FeedSort;
  const category = params.get("category") ?? "";
  const set = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) v ? next.set(k, v) : next.delete(k);
    setParams(next, { replace: true });
  };

  const cats = useQuery({ queryKey: ["discover-categories"], queryFn: discoverApi.categories, staleTime: 5 * 60_000 });
  const q = useInfiniteQuery({
    queryKey: ["discover", tab, tab === "following" ? sort : period, tab === "following" ? "" : category],
    queryFn: ({ pageParam }) => (tab === "following" ? discoverApi.following(sort, pageParam) : discoverApi.discussions({ mode: tab, period, category: category || undefined, cursor: pageParam })),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const items = q.data?.pages.flatMap((p) => p.items) ?? [];
  const select = "border border-rule bg-paper px-2 py-1 text-sm";

  return (
    <div className="mx-auto max-w-3xl" style={{ maxWidth: "48rem" }}>
      <PageHeading kicker="Community" title="Discover">
        {t("What readers are talking about. This is separate from your edition and never changes it.")}
      </PageHeading>

      <div role="tablist" aria-label={t("Discover")} className="mb-4 inline-flex flex-wrap border border-ink text-sm">
        {TABS.map((x, i) => (
          <button key={x.id} role="tab" aria-selected={tab === x.id} title={t(x.hint)} onClick={() => set({ tab: x.id === "trending" ? "" : x.id })} className={`px-3 py-1.5 font-semibold ${i > 0 ? "border-l border-ink" : ""} ${tab === x.id ? "bg-ink text-paper" : "hover:bg-paper-deep"}`}>
            {t(x.label)}
          </button>
        ))}
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-3">
        {tab === "following" ? (
          <label className="flex items-center gap-2 text-sm">
            {t("Sort")}
            <select className={select} value={sort} onChange={(e) => set({ sort: e.target.value === "latest" ? "" : e.target.value })}>
              {FEED_SORTS.map((s) => (
                <option key={s.id} value={s.id}>
                  {t(s.label)}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <>
            {tab !== "trending" && (
              <label className="flex items-center gap-2 text-sm">
                {t("Period")}
                <select className={select} value={period} onChange={(e) => set({ period: e.target.value === "day" ? "" : e.target.value })}>
                  {PERIODS.map((x) => (
                    <option key={x.id} value={x.id}>
                      {t(x.label)}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="flex items-center gap-2 text-sm">
              {t("Topic")}
              <select className={select} value={category} onChange={(e) => set({ category: e.target.value })}>
                <option value="">{t("All topics")}</option>
                {(cats.data ?? []).map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
      </div>

      {q.isLoading && <Spinner />}
      {q.isError && <ErrorState message={errorMessage(q.error, "We couldn't load the discussions.")} onRetry={() => q.refetch()} />}
      {q.isSuccess && items.length === 0 && <p className="py-12 text-center text-ink-soft">{t(EMPTY[tab])}</p>}
      {items.length > 0 && (
        <ul className="divide-y divide-rule border-y border-rule" data-testid="discover-list">
          {items.map((it) => (
            <Row key={it.post.id} item={it} />
          ))}
        </ul>
      )}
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
