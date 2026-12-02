import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bookmark, BookmarkCheck, ExternalLink, ThumbsDown, ThumbsUp } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArticleImage, ErrorState, Spinner } from "../components/common";
import { DiscussionSection } from "../components/discussion/DiscussionSection";
import { FollowButton } from "../components/FollowButton";
import { WhyThisStory } from "../components/StoryParts";
import { track, useReadingProgress } from "../hooks/useInteractions";
import { useSaved } from "../hooks/useSaved";
import { useAgo, useT } from "../i18n";
import { errorMessage } from "../services/api";
import { interactionApi, newsApi } from "../services/endpoints";
import { languageName, summaryLabel } from "../utils/language";
import { useAuth } from "../context/AuthContext";

export function ArticlePage() {
  const t = useT();
  const ago = useAgo();
  const { id } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { progress, markRead } = useReadingProgress(id);
  const { isSaved, toggle } = useSaved();
  const { user } = useAuth();
  const q = useQuery({ queryKey: ["article", id], queryFn: () => newsApi.detail(id!), enabled: !!id });
  const react = useMutation({
    mutationFn: (kind: "LIKE" | "DISLIKE") => interactionApi.record(id!, kind),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["article", id] }),
  });

  if (q.isLoading) return <Spinner />;
  if (q.isError || !q.data) {
    const notFound = (q.error as { response?: { status?: number } } | null)?.response?.status === 404;
    return <ErrorState message={notFound ? "That article could not be found." : errorMessage(q.error)} onRetry={notFound ? () => navigate("/app") : () => q.refetch()} />;
  }
  const a = q.data;
  const saved = isSaved(a.id) ;

  return (
    <article className="mx-auto max-w-reading">
      <div className="fixed inset-x-0 top-0 z-40 h-0.5 bg-transparent" aria-hidden>
        <div className="h-full bg-accent transition-[width]" style={{ width: `${progress}%` }} />
      </div>
      <button onClick={() => navigate(-1)} className="mb-6 inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-accent">
        <ArrowLeft className="h-4 w-4" aria-hidden /> {t("Back")}
      </button>

      <p className="label">
        {a.source_name} · {ago(a.published_at)}
        {a.coverage_count > 1 && <span className="text-accent"> · {t("reported by {n} outlets", { n: a.coverage_count })}</span>}
      </p>
      <h1 className="mt-3 font-serif text-4xl font-black leading-[1.1] sm:text-5xl" lang={a.title_language ?? "en"} title={a.original_title ?? undefined}>
        {a.title}
      </h1>
      {a.original_title && (
        <p className="mt-2 text-xs text-ink-mute" lang="en">
          {t("Original headline")}: {a.original_title}
        </p>
      )}
      {a.author && <p className="mt-3 text-sm text-ink-mute">{t("By {name}", { name: a.author })}</p>}

      <ArticleImage src={a.image_url} className="mt-6" ratio="aspect-[16/9]" />

      <section className="mt-8 border-y border-rule py-6">
        <p className="label mb-2">{a.summary_is_ai ? t("AI summary") : t("Summary")}</p>
        <p lang={a.summary_language ?? "en"} className="prose-news text-ink">{a.ai_summary}</p>
        <p className="mt-2 text-[0.6875rem] text-ink-mute" data-testid="summary-note">
          {summaryLabel({ language: a.summary_language, source: a.summary_is_ai ? "ai" : "publisher", translatedBy: a.summary_translated_by, failed: a.summary_translation_failed, requested: user?.language, t })}
        </p>
        {a.summary_translation_failed && user?.language && user.language !== "en" && (
          <p className="mt-1 text-xs text-ink-soft">{t("The {name} translation isn't available right now, so this summary is shown in English.", { name: t(languageName(user.language)) })}</p>
        )}
        <p className="mt-3 text-xs text-ink-mute">
          {a.summary_is_ai ? t("Generated from the publisher's text and checked against it.") : t("Taken from the publisher's own description.")}{" "}
          {t("This is not a substitute for the original reporting.")}
        </p>
      </section>

      <div className="mt-6 flex flex-wrap items-center gap-3">
        <a href={a.url} target="_blank" rel="noopener noreferrer" onClick={markRead} className="btn">
          {t("Read original article")} <ExternalLink className="h-4 w-4" aria-hidden />
        </a>
        <button className="btn-ghost" onClick={() => toggle(a.id)} aria-pressed={saved}>
          {saved ? <BookmarkCheck className="h-4 w-4" /> : <Bookmark className="h-4 w-4" />}
          {saved ? t("Saved") : t("Save")}
        </button>
        <FollowButton articleId={a.id} variant="button" />
        <button className={`btn-ghost !px-3 ${a.reaction === "LIKE" ? "!bg-ink !text-paper" : ""}`} aria-label={t("Like")} aria-pressed={a.reaction === "LIKE"} onClick={() => react.mutate("LIKE")}>
          <ThumbsUp className="h-4 w-4" />
        </button>
        <button className={`btn-ghost !px-3 ${a.reaction === "DISLIKE" ? "!bg-ink !text-paper" : ""}`} aria-label={t("Dislike")} aria-pressed={a.reaction === "DISLIKE"} onClick={() => react.mutate("DISLIKE")}>
          <ThumbsDown className="h-4 w-4" />
        </button>
      </div>

      <div className="mt-6">
        <WhyThisStory reasons={a.reasons} />
      </div>

      {a.other_coverage.length > 0 && (
        <section className="mt-10">
          <h2 className="section-title mb-3 sec-rule">{t("Also reported by")}</h2>
          <ul className="space-y-2 text-sm">
            {a.other_coverage.map((c) => (
              <li key={c.url}>
                <a href={c.url} target="_blank" rel="noopener noreferrer" className="hover:text-accent hover:underline" onClick={() => track(a.id, "OPEN")}>
                  <span className="font-semibold">{c.source_name}</span> — {c.title}
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}

      {a.related.length > 0 && (
        <section className="mt-10">
          <h2 className="section-title mb-4 sec-rule">{t("Related stories")}</h2>
          <ul className="divide-y divide-rule">
            {a.related.map((r) => (
              <li key={r.id} className="py-3">
                <Link to={`/app/article/${r.id}`} lang={r.title_language ?? "en"} className="font-serif text-lg font-bold leading-snug headline-link">
                  {r.title}
                </Link>
                <p className="label mt-1">
                  {r.source_name} · {ago(r.published_at)}
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <DiscussionSection articleId={a.id} />
    </article>
  );
}
