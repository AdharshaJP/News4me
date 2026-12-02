import { Link } from "react-router-dom";
import { track } from "../hooks/useInteractions";
import type { Story } from "../types";
import { useAgo, useT } from "../i18n";
import { languageName } from "../utils/language";
import { OriginalLink, SourceLine, StoryActions, StoryHandlers, WhyThisStory } from "./StoryParts";

function Row({ label, tone, children, lang }: { label: string; tone?: "new" | "unclear"; children: string; lang?: string }) {
  const t = useT();
  if (!children) return null;
  return (
    <div className="grid gap-1 sm:grid-cols-[110px_1fr] sm:gap-4">
      <dt className={`label pt-0.5 ${tone === "new" ? "!text-accent" : ""}`}>{t(label)}</dt>
      <dd lang={lang} className={`font-text text-[0.9375rem] leading-relaxed ${tone === "new" ? "font-semibold text-ink" : "text-ink-soft"}`}>{children}</dd>
    </div>
  );
}

export function WhatChangedBlock({ story, h }: { story: Story; h: StoryHandlers }) {
  const t = useT();
  const ago = useAgo();
  const wc = story.what_changed;
  if (!wc) return null;
  return (
    <article className="border border-rule bg-paper-deep p-5 sm:p-6" data-testid="what-changed">
      <p className="label !text-accent">{t("What changed?")}</p>
      <h3 className="mt-2 font-serif text-2xl font-bold leading-tight" lang={story.article.title_language ?? "en"} title={story.article.original_title ?? undefined}>
        <Link to={`/app/article/${story.article.id}`} onClick={() => track(story.article.id, "OPEN")} className="headline-link">
          {story.article.title}
        </Link>
      </h3>
      <div className="mt-1">
        <SourceLine story={story} ago={ago(story.article.published_at)} />
      </div>
      <dl className="mt-4 space-y-3 border-t border-rule pt-4">
        <Row label="Yesterday" lang={wc.language}>{wc.yesterday}</Row>
        <Row label="Today" lang={wc.language}>{wc.today}</Row>
        <Row label="New" tone="new" lang={wc.language}>{wc.new}</Row>
        <Row label="Still unclear" tone="unclear" lang={wc.language}>{wc.still_unclear}</Row>
      </dl>
      {wc.thread_id && (
        <p className="mt-3 text-xs">
          <Link to={`/app/threads/${wc.thread_id}`} className="font-medium text-accent underline underline-offset-4">
            {t("Part of a story you follow:")} {wc.thread_title} →
          </Link>
        </p>
      )}
      {wc.previous_title && <p className="mt-3 text-xs italic text-ink-mute">{t("Follows up on a story you read:")} “{wc.previous_title}”</p>}
      <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-rule pt-3">
        <div className="flex items-center gap-4">
          <WhyThisStory reasons={story.reasons} summary={story.why_recommended} />
          <OriginalLink url={story.article.url} />
        </div>
        <StoryActions story={story} h={h} />
      </div>
      {wc.language && wc.language !== "en" && (
        <p className="mt-2 text-[0.6875rem] text-ink-mute" data-testid="change-language-note">
          {t(languageName(wc.language))} · {story.translated_by === "sample" ? t("sample translation (demo)") : t("AI-translated from the English comparison")}
        </p>
      )}
      {!wc.ai_generated && <p className="mt-2 text-[0.6875rem] text-ink-mute">{t("Comparison drawn directly from the two publishers' own text.")}</p>}
    </article>
  );
}
