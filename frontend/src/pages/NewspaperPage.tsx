import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { addDays } from "../utils/format";
import { ErrorState, Notice, Spinner } from "../components/common";
import { CountryPicker } from "../components/CountryPicker";
import { ReadingTimeSelector } from "../components/ReadingTimeSelector";
import type { StoryHandlers } from "../components/StoryParts";
import { BubbleStory, InterestStory, MainStory, QuickRead } from "../components/StoryViews";
import { AudioPlayer } from "../components/AudioPlayer";
import { TranslationNotice } from "../components/SummaryNote";
import { WhatChangedBlock } from "../components/WhatChangedBlock";
import { QuickStyleBar } from "../components/AppearancePicker";
import { useAppearance } from "../context/AppearanceContext";
import { useAuth } from "../context/AuthContext";
import { useReactions } from "../hooks/useInteractions";
import { useSaved } from "../hooks/useSaved";
import { errorMessage } from "../services/api";
import { editionApi, prefApi } from "../services/endpoints";
import type { Appearance, Edition, ReadingBudget, Section } from "../types";
import { useDateLine, useT } from "../i18n";
import { Masthead } from "../components/Masthead";

function SectionHeader({ title, note, folio }: { title: string; note?: string; folio?: number }) {
  const t = useT();
  return (
    <div className="sec-rule mb-6">
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="section-title">{t(title)}</h2>
        <p className="flex items-baseline gap-3">
          {note && <span className="hidden text-xs italic text-ink-mute sm:inline">{t(note)}</span>}
          {folio && (
            <span className="page-folio" aria-hidden>
              {t("p. {n}", { n: folio })}
            </span>
          )}
        </p>
      </div>
    </div>
  );
}

/** Grid classes per layout. Same content, different newspaper. */
const GRIDS: Record<Appearance["layout"], { interests: string; changed: string; quick: string; gap: string }> = {
  broadsheet: {
    interests:
      "grid gap-10 sm:grid-cols-2 lg:grid-cols-3 sm:[&>*:nth-child(even)]:border-l sm:[&>*:nth-child(even)]:pl-8 lg:[&>*]:border-l-0 lg:[&>*]:pl-0 lg:[&>*:not(:nth-child(3n+1))]:border-l lg:[&>*:not(:nth-child(3n+1))]:pl-8 [&>*]:border-rule",
    changed: "grid gap-6 lg:grid-cols-2",
    quick: "grid gap-x-12 md:grid-cols-2 [&>*]:border-b [&>*]:border-rule",
    gap: "space-y-14",
  },
  magazine: {
    interests: "grid gap-x-10 gap-y-14 md:grid-cols-2",
    changed: "grid gap-8",
    quick: "grid gap-x-12 md:grid-cols-2 [&>*]:border-b [&>*]:border-rule",
    gap: "space-y-20",
  },
  compact: {
    interests: "grid gap-x-10 md:grid-cols-2 [&>*]:border-b [&>*]:border-rule [&>*]:py-5",
    changed: "grid gap-4 lg:grid-cols-2",
    quick: "grid gap-x-10 md:grid-cols-3 [&>*]:border-b [&>*]:border-rule",
    gap: "space-y-8",
  },
  reader: {
    interests: "grid gap-12",
    changed: "grid gap-8",
    quick: "grid [&>*]:border-b [&>*]:border-rule",
    gap: "space-y-14",
  },
};

export function EditionBody({ edition, h, layout }: { edition: Edition; h: StoryHandlers; layout: Appearance["layout"] }) {
  const t = useT();
  const g = GRIDS[layout];
  const visible = (s: Section) => s.stories.filter((st) => h.reactions[st.article.id] !== "SKIP");
  const by = (key: string) => visible(edition.sections.find((s) => s.section === key) ?? ({ stories: [] } as unknown as Section));
  const main = by("MAIN_STORY")[0];
  const interests = by("YOUR_INTERESTS");
  const changed = by("WHAT_CHANGED");
  const quick = by("QUICK_READS");
  const bubble = by("BEYOND_YOUR_BUBBLE");
  // Page numbers follow the sections that are actually printed today, like folios in a paper.
  const printed = [main ? "main" : "", interests.length ? "interests" : "", changed.length ? "changed" : "", quick.length ? "quick" : "", bubble.length ? "bubble" : ""].filter(Boolean);
  const folio = (key: string) => printed.indexOf(key) + 1;

  return (
    <div className={g.gap}>
      {main && (
        <section aria-label={t("The main story")}>
          <SectionHeader title="The Main Story" folio={folio("main")} />
          <MainStory story={main} h={h} stacked={layout !== "broadsheet"} />
        </section>
      )}

      {interests.length > 0 && (
        <section aria-label={t("Your interests")}>
          <SectionHeader title="Your Interests" note="Chosen from the topics you follow" folio={folio("interests")} />
          <div className={g.interests}>
            {interests.map((s) => (
              <InterestStory key={s.id} story={s} h={h} />
            ))}
          </div>
        </section>
      )}

      {changed.length > 0 && (
        <section aria-label={t("What changed today")}>
          <SectionHeader title="What Changed Today" note="Updates to stories you've read" folio={folio("changed")} />
          <div className={g.changed}>
            {changed.map((s) => (
              <WhatChangedBlock key={s.id} story={s} h={h} />
            ))}
          </div>
        </section>
      )}

      {quick.length > 0 && (
        <section aria-label={t("Quick reads")}>
          <SectionHeader title="Quick Reads" note="Short and important" folio={folio("quick")} />
          <div className={g.quick}>
            {quick.map((s, i) => (
              <QuickRead key={s.id} story={s} h={h} index={i} />
            ))}
          </div>
        </section>
      )}

      {bubble.length > 0 && (
        <section aria-label={t("Beyond your bubble")} className="border border-ink bg-paper-deep p-5 sm:p-8">
          <div className="mb-5">
            <div className="flex items-baseline justify-between">
              <h2 className="section-title !text-accent">{t("Beyond Your Bubble")}</h2>
              <span className="page-folio" aria-hidden>
                {t("p. {n}", { n: folio("bubble") })}
              </span>
            </div>
            <p className="mt-1 text-sm text-ink-soft">
              {t("You don't usually read these topics, but we included them because they are significant today. Skip them freely.")}
            </p>
          </div>
          <div className="space-y-8 [&>*+*]:border-t [&>*+*]:border-rule [&>*+*]:pt-8">
            {bubble.map((s) => (
              <BubbleStory key={s.id} story={s} h={h} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

export function EndOfEdition() {
  const t = useT();
  return (
    <div className="mt-16 border-y-[3px] border-double border-ink py-12 text-center" data-testid="end-of-edition">
      <p className="font-serif text-2xl font-bold tracking-wide sm:text-3xl">
        {t("YOU'VE REACHED THE END OF TODAY'S EDITION.")}
      </p>
      <p className="mx-auto mt-4 max-w-sm text-ink-soft">{t("Come back tomorrow for your next paper.")}</p>
      <Link to="/app/search" className="mt-6 inline-block text-sm underline underline-offset-4 hover:text-accent">
        {t("Browse all news")}
      </Link>
    </div>
  );
}

export function NewspaperPage() {
  const { user } = useAuth();
  const t = useT();
  const dateLine = useDateLine();
  const qc = useQueryClient();
  const [budget, setBudget] = useState<ReadingBudget>((user?.default_reading_budget as ReadingBudget) ?? 10);
  const { isSaved, toggle } = useSaved();
  const { reactions, react } = useReactions();
  const { appearance } = useAppearance();

  const q = useQuery({ queryKey: ["edition", user?.id, budget, user?.country, user?.region], queryFn: () => editionApi.today(budget), staleTime: 5 * 60_000 });
  const remember = useMutation({ mutationFn: (b: ReadingBudget) => prefApi.setBudget(b) });
  const regenerate = useMutation({
    mutationFn: () => editionApi.regenerate(budget),
    onSuccess: (ed) => qc.setQueryData(["edition", user?.id, budget, user?.country, user?.region], ed),
  });

  const handlers: StoryHandlers = { isSaved, onSave: toggle, reactions, onReact: react };
  const ed = q.data;

  return (
    <div className={`layout-${appearance.layout} ${appearance.layout === "reader" ? "mx-auto max-w-reading" : ""}`} data-layout={appearance.layout}>
      <div className="mb-6">
        <Masthead date={ed?.edition_date ?? new Date().toISOString().slice(0, 10)} kicker={t("Your daily edition")} forName={user?.name.split(" ")[0]} stamp={t("{n}-minute edition", { n: budget })}>
        <p className="mt-3 font-sans text-sm tracking-wide text-ink-soft">
          {ed ? dateLine(ed.edition_date) : dateLine(new Date().toISOString().slice(0, 10))}
          {ed && ed.story_count > 0 && <span> · {t("{n} stories selected for you", { n: ed.story_count })}</span>}
        </p>
        <div className="mt-6">
          <ReadingTimeSelector
            value={budget}
            disabled={q.isFetching}
            onChange={(b) => {
              setBudget(b);
              remember.mutate(b);
            }}
          />
        </div>
        <div className="mt-4">
          <CountryPicker />
        </div>
        </Masthead>
      </div>

      <QuickStyleBar />

      {q.isLoading && <Spinner label="Setting today's edition" />}
      {q.isError && <ErrorState message={errorMessage(q.error, "We couldn't load your edition.")} onRetry={() => q.refetch()} />}

      {ed && (
        <>
          {ed.notice && (
            <div className="mb-8">
              <Notice tone="warn">{t(ed.notice)}</Notice>
            </div>
          )}
          {ed.story_count > 0 && (
            <div className="mb-8">
              <AudioPlayer edition={ed} loadEnglish={() => editionApi.today(budget, "en")} />
            </div>
          )}
          <TranslationNotice edition={ed} />
          {ed.story_count > 0 && <EditionBody edition={ed} h={handlers} layout={appearance.layout} />}
          {ed.story_count > 0 && <EndOfEdition />}
          {regenerate.isError && (
            <div className="mx-auto mt-6 max-w-xl">
              <Notice tone="warn">{t(errorMessage(regenerate.error, "We couldn't reprint your edition right now."))}</Notice>
            </div>
          )}
          <div className="mt-6 flex flex-wrap items-center justify-center gap-x-6 gap-y-2">
            <Link to={`/app/archive/${addDays(ed.edition_date, -1)}`} className="text-xs text-ink-mute hover:text-accent">
              {t("Yesterday's paper")}
            </Link>
            <Link to="/app/archive" className="text-xs text-ink-mute hover:text-accent">
              {t("Past editions")}
            </Link>
            <button className="inline-flex items-center gap-2 text-xs text-ink-mute hover:text-accent" disabled={regenerate.isPending} onClick={() => regenerate.mutate()}>
              <RefreshCw className={`h-3.5 w-3.5 ${regenerate.isPending ? "animate-spin" : ""}`} aria-hidden />
              {regenerate.isPending ? t("Reprinting…") : t("Reprint this edition")}
            </button>
          </div>
        </>
      )}
    </div>
  );
}
