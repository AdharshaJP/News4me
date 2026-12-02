import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ErrorState, PageHeading, Spinner } from "../components/common";
import { OriginalLink } from "../components/StoryParts";
import { LOCALES, useAgo, useLanguage, useT } from "../i18n";
import { errorMessage } from "../services/api";
import { threadApi } from "../services/endpoints";
import type { ThreadNote } from "../types";

function NoteRows({ note }: { note: ThreadNote }) {
  const t = useT();
  const rows: [string, string, boolean][] = [
    ["Before", note.yesterday, false],
    ["Latest", note.today, false],
    ["New", note.new, true],
    ["Still unclear", note.still_unclear, false],
  ];
  return (
    <dl className="space-y-2.5">
      {rows
        .filter(([, text]) => text)
        .map(([label, text, strong]) => (
          <div key={label} className="grid gap-1 sm:grid-cols-[110px_1fr] sm:gap-4">
            <dt className={`label pt-0.5 ${strong ? "!text-accent" : ""}`}>{t(label)}</dt>
            <dd className={`font-text text-[0.9375rem] leading-relaxed ${strong ? "font-semibold text-ink" : "text-ink-soft"}`}>{text}</dd>
          </div>
        ))}
    </dl>
  );
}

/** Followed threads, newest development first. Plain text only: no counts, no badges. */
export function ThreadsPage() {
  const t = useT();
  const ago = useAgo();
  const q = useQuery({ queryKey: ["threads"], queryFn: threadApi.list });
  if (q.isLoading) return <Spinner />;
  if (q.isError) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />;
  const threads = q.data ?? [];

  return (
    <div className="mx-auto max-w-3xl" style={{ maxWidth: "48rem" }}>
      <PageHeading kicker="Stories you follow" title="Threads">
        {t("Ongoing stories, with what was known, what is new, and what is still unclear. Updates that matter appear in your edition.")}
      </PageHeading>
      {threads.length === 0 ? (
        <div className="py-10 text-center text-ink-soft">
          <p>{t("You aren't following any stories yet.")}</p>
          <p className="mt-1 text-sm">{t("Use “Follow story” on any article, or “+ Follow” on a subject in your profile.")}</p>
          <Link to="/app" className="mt-4 inline-block underline underline-offset-4 hover:text-accent">
            {t("Open today's edition")}
          </Link>
        </div>
      ) : (
        <ul className="divide-y divide-rule border-y border-rule" data-testid="thread-list">
          {threads.map((th) => (
            <li key={th.id} className="py-6">
              <p className="label">
                {t("Updated {when}", { when: ago(th.last_updated) })} · {th.article_count} {th.article_count === 1 ? t("article") : t("articles")}
                {th.has_new && <span className="not-italic text-accent"> · {t("new since you last looked")}</span>}
              </p>
              <h2 className="mt-1.5 font-serif text-2xl font-bold leading-tight">
                <Link to={`/app/threads/${th.id}`} className="headline-link">
                  {th.title}
                </Link>
              </h2>
              <p className="mt-2 font-text text-[0.9375rem] text-ink-soft">{t("Latest:")} {th.latest_article.title}</p>
              {th.open_questions.length > 0 && (
                <p className="mt-2 text-sm">
                  <span className="label mr-2">{t("Still unclear")}</span>
                  <span className="text-ink-soft">{th.open_questions[0]}</span>
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function ThreadPage() {
  const tr = useT();
  const ago = useAgo();
  const language = useLanguage();
  const { id } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["thread", id], queryFn: () => threadApi.detail(id!), enabled: !!id, retry: false });
  const stop = useMutation({
    mutationFn: () => threadApi.unfollow(id!),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["threads"] });
      qc.invalidateQueries({ queryKey: ["thread-article-ids"] });
      navigate("/app/threads");
    },
  });

  if (q.isLoading) return <Spinner />;
  if (q.isError || !q.data) {
    const notFound = (q.error as { response?: { status?: number } } | null)?.response?.status === 404;
    return <ErrorState message={notFound ? "That thread isn't one you follow." : errorMessage(q.error)} onRetry={notFound ? () => navigate("/app/threads") : () => q.refetch()} />;
  }
  const t = q.data;

  return (
    <div className="mx-auto max-w-3xl" style={{ maxWidth: "48rem" }}>
      <Link to="/app/threads" className="mb-6 inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-accent">
        <ArrowLeft className="h-4 w-4" aria-hidden /> {tr("All threads")}
      </Link>
      <PageHeading kicker="Story thread" title={t.title}>
        {tr("Last updated {when}", { when: ago(t.last_updated) })} · {t.article_count} {t.article_count === 1 ? tr("article") : tr("articles")}
      </PageHeading>

      <section aria-label={tr("Where this stands")} className="border border-rule bg-paper-deep p-5 sm:p-6" data-testid="thread-header">
        <p className="label !text-accent">{tr("Where this stands")}</p>
        {t.header ? (
          <div className="mt-3">
            <NoteRows note={t.header.note} />
            <p className="mt-3 text-[0.6875rem] text-ink-mute">
              {t.header.note.ai_generated ? tr("AI-assisted comparison, checked against the publishers' text.") : tr("Comparison drawn directly from the publishers' own text.")}{" "}
              {tr("Based on “{title}”.", { title: t.header.article.title })}
            </p>
          </div>
        ) : (
          <p className="mt-2 text-ink-soft">{tr("No new developments yet. We'll add them here, and to your edition when they matter.")}</p>
        )}
      </section>

      <section className="mt-12" aria-label={tr("Timeline")}>
        <h2 className="section-title mb-6 sec-rule">{tr("Timeline")}</h2>
        <ol className="relative space-y-8 border-l border-rule pl-6" data-testid="timeline">
          {t.timeline.map((item) => (
            <li key={item.article.id} className="relative">
              <span className={`absolute -left-[1.85rem] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-paper ${item.significant ? "bg-accent" : "bg-ink-mute"}`} aria-hidden />
              <p className="label">
                {new Date(item.article.published_at).toLocaleDateString(LOCALES[language], { month: "short", day: "numeric" })} · {item.article.source_name}
                {item.is_new && <span className="text-accent"> · {tr("new since you last looked")}</span>}
              </p>
              <h3 className="mt-1 font-serif text-xl font-bold leading-snug">
                <Link to={`/app/article/${item.article.id}`} lang={item.article.title_language ?? "en"} className="headline-link">
                  {item.article.title}
                </Link>
              </h3>
              {item.note?.new && <p className="mt-2 font-text text-[0.9375rem] text-ink-soft">{tr("New")}: {item.note.new}</p>}
              <div className="mt-2">
                <OriginalLink url={item.article.url} />
              </div>
            </li>
          ))}
        </ol>
      </section>

      <div className="mt-14 border-t border-rule pt-6">
        <button className="btn-ghost" disabled={stop.isPending} onClick={() => stop.mutate()}>
          {tr("Stop following this story")}
        </button>
        <p className="mt-2 text-xs text-ink-mute">{tr("The history stays here if you follow it again later.")}</p>
      </div>
    </div>
  );
}
