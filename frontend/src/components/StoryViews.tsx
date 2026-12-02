import { Link } from "react-router-dom";
import { useAgo, useT } from "../i18n";
import type { Story } from "../types";
import { track } from "../hooks/useInteractions";
import { ArticleImage } from "./common";
import { OriginalLink, SourceLine, StoryActions, StoryHandlers, WhyThisStory } from "./StoryParts";
import { Summary } from "./SummaryNote";

interface P {
  story: Story;
  h: StoryHandlers;
}

const open = (story: Story) => () => track(story.article.id, "OPEN");

function Headline({ story, className }: { story: Story; className: string }) {
  return (
    <h3 className={className} lang={story.article.title_language ?? "en"} title={story.article.original_title ?? undefined}>
      <Link to={`/app/article/${story.article.id}`} onClick={open(story)} className="headline-link">
        {story.article.title}
      </Link>
    </h3>
  );
}

export function MainStory({ story, h, stacked = false }: P & { stacked?: boolean }) {
  const t = useT();
  const ago = useAgo();
  return (
    <article className={`flex flex-col gap-6 ${stacked ? "" : "lg:flex-row lg:gap-10"}`} data-testid="main-story">
      <div className={`empty:hidden ${stacked ? "" : "lg:w-7/12 lg:shrink-0"}`}>
        <ArticleImage src={story.article.image_url} alt="" ratio="aspect-[16/10]" />
      </div>
      <div className="flex min-w-0 flex-1 flex-col">
        <SourceLine story={story} ago={ago(story.article.published_at)} />
        <Headline story={story} className="mt-3 font-serif text-3xl font-black leading-[1.08] sm:text-4xl lg:text-[2.6rem]" />
        <Summary story={story} className="prose-news dropcap mt-4" />
        {story.why_it_matters && (
          <p lang={story.summary_language ?? "en"} className="mt-4 border-l-2 border-accent pl-4 font-text text-[0.9375rem] italic text-ink">
            <span className="label not-italic">{t("Why it matters")} · </span>
            {story.why_it_matters}
          </p>
        )}
        <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2">
          <Link to={`/app/article/${story.article.id}`} onClick={open(story)} className="btn !py-2">
            {t("Read the story")}
          </Link>
          <OriginalLink url={story.article.url} />
        </div>
        <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-rule pt-3">
          <WhyThisStory reasons={story.reasons} summary={story.why_recommended} />
          <StoryActions story={story} h={h} />
        </div>
      </div>
    </article>
  );
}

export function InterestStory({ story, h }: P) {
  const ago = useAgo();
  return (
    <article className="flex h-full flex-col" data-testid="interest-story">
      <ArticleImage src={story.article.image_url} className="mb-3" />
      <SourceLine story={story} ago={ago(story.article.published_at)} />
      <Headline story={story} className="mt-2 font-serif text-[1.4rem] font-bold leading-tight" />
      <Summary story={story} className="mt-2 font-text text-[0.9375rem] leading-relaxed text-ink-soft" />
      <div className="mt-auto pt-4">
        <OriginalLink url={story.article.url} />
        <div className="mt-2 flex items-start justify-between gap-2 border-t border-rule pt-2">
          <WhyThisStory reasons={story.reasons} summary={story.why_recommended} />
          <StoryActions story={story} h={h} compact />
        </div>
      </div>
    </article>
  );
}

export function QuickRead({ story, h, index }: P & { index: number }) {
  const ago = useAgo();
  return (
    <article className="flex gap-4 py-4" data-testid="quick-read">
      <span className="font-serif text-2xl font-bold leading-none text-accent" aria-hidden>
        {String(index + 1).padStart(2, "0")}
      </span>
      <div className="min-w-0 flex-1">
        <SourceLine story={story} ago={ago(story.article.published_at)} />
        <Headline story={story} className="mt-1 font-serif text-lg font-bold leading-snug" />
        <Summary story={story} className="mt-1 text-sm text-ink-soft" />
        <OriginalLink url={story.article.url} className="mt-1.5" />
        <div className="mt-2 flex items-start justify-between gap-2">
          <WhyThisStory reasons={story.reasons} summary={story.why_recommended} />
          <StoryActions story={story} h={h} compact />
        </div>
      </div>
    </article>
  );
}

export function BubbleStory({ story, h }: P) {
  const t = useT();
  const ago = useAgo();
  return (
    <article className="flex flex-col gap-5 md:flex-row" data-testid="bubble-story">
      <div className="empty:hidden md:w-1/3 md:shrink-0">
        <ArticleImage src={story.article.image_url} />
      </div>
      <div className="min-w-0 flex-1">
        <SourceLine story={story} ago={ago(story.article.published_at)} />
        <Headline story={story} className="mt-2 font-serif text-2xl font-bold leading-tight" />
        <Summary story={story} className="prose-news mt-3 !text-base" />
        <p className="mt-3 text-sm italic text-ink-mute">{t(story.reasons[0])}</p>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <OriginalLink url={story.article.url} />
          <StoryActions story={story} h={h} />
        </div>
      </div>
    </article>
  );
}
