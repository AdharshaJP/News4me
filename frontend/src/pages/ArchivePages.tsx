import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ErrorState, PageHeading, Spinner } from "../components/common";
import type { StoryHandlers } from "../components/StoryParts";
import { AudioPlayer } from "../components/AudioPlayer";
import { TranslationNotice } from "../components/SummaryNote";
import { useAppearance } from "../context/AppearanceContext";
import { useReactions } from "../hooks/useInteractions";
import { useSaved } from "../hooks/useSaved";
import { LOCALES, useDateLine, useLanguage, useT, useVersionLabel } from "../i18n";
import { errorMessage } from "../services/api";
import { archiveApi } from "../services/endpoints";
import { addDays } from "../utils/format";
import type { Language } from "../types";
import { EditionBody, EndOfEdition } from "./NewspaperPage";


function shiftMonth(month: string, delta: number): string {
  const [y, m] = month.split("-").map(Number);
  const d = new Date(Date.UTC(y, m - 1 + delta, 1));
  return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}`;
}

function monthTitle(month: string, language: Language): string {
  const [y, m] = month.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString(LOCALES[language], { month: "long", year: "numeric", timeZone: "UTC" });
}

/** Short weekday names (Sunday first) in the reader's language. */
function weekdayNames(language: Language): string[] {
  return Array.from({ length: 7 }, (_, i) => new Date(Date.UTC(2023, 0, 1 + i)).toLocaleDateString(LOCALES[language], { weekday: "short", timeZone: "UTC" }));
}

/** Calendar of the days you opened a paper. Plain and calm: no streaks, no counts, no badges. */
export function ArchivePage() {
  const t = useT();
  const language = useLanguage();
  const dateLine = useDateLine();
  const [params, setParams] = useSearchParams();
  const month = params.get("month") ?? undefined;
  const q = useQuery({ queryKey: ["archive", month ?? "current"], queryFn: () => archiveApi.month(month) });

  if (q.isLoading) return <Spinner label="Opening the archive" />;
  if (q.isError || !q.data) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />;
  const data = q.data;
  const [y, m] = data.month.split("-").map(Number);
  const lead = new Date(Date.UTC(y, m - 1, 1)).getUTCDay();
  const daysInMonth = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const byDate = new Map(data.days.map((d) => [d.date, d]));
  const yesterday = addDays(data.today, -1);

  return (
    <div className="mx-auto max-w-3xl" style={{ maxWidth: "48rem" }}>
      <PageHeading kicker="Archive" title="Past editions">
        {t("Every paper you opened is kept exactly as it was printed, for {n} days.", { n: data.retention_days })}
      </PageHeading>

      <div className="mb-8">
        <Link to={`/app/archive/${yesterday}`} className="btn !py-2">
          {t("Yesterday's paper")}
        </Link>
      </div>

      <div className="mb-4 flex items-center justify-between">
        <button aria-label={t("Previous month")} className="p-2 text-ink-soft hover:text-accent" onClick={() => setParams({ month: shiftMonth(data.month, -1) })}>
          <ChevronLeft className="h-5 w-5" />
        </button>
        <h2 className="font-serif text-2xl font-bold" aria-live="polite">
          {monthTitle(data.month, language)}
        </h2>
        <button
          aria-label={t("Next month")}
          className="p-2 text-ink-soft hover:text-accent disabled:opacity-30"
          disabled={data.month >= data.today.slice(0, 7)}
          onClick={() => setParams({ month: shiftMonth(data.month, 1) })}
        >
          <ChevronRight className="h-5 w-5" />
        </button>
      </div>

      <div role="grid" aria-label={monthTitle(data.month, language)} className="grid grid-cols-7 border-l border-t border-rule" data-testid="calendar">
        {weekdayNames(language).map((w) => (
          <div key={w} role="columnheader" className="label border-b border-r border-rule bg-paper-deep py-2 text-center">
            {w}
          </div>
        ))}
        {Array.from({ length: lead }, (_, i) => (
          <div key={`pad${i}`} className="min-h-[3.5rem] border-b border-r border-rule bg-paper-deep/50" />
        ))}
        {Array.from({ length: daysInMonth }, (_, i) => {
          const day = i + 1;
          const iso = `${data.month}-${String(day).padStart(2, "0")}`;
          const entry = byDate.get(iso);
          return (
            <div key={iso} role="gridcell" className={`min-h-[3.5rem] border-b border-r border-rule p-1.5 ${iso === data.today ? "bg-accent-tint" : ""}`}>
              {entry ? (
                <Link
                  to={`/app/archive/${iso}`}
                  aria-label={t("Open the paper from {date}", { date: dateLine(iso) })}
                  className="block h-full font-serif text-lg font-bold text-ink underline decoration-accent decoration-2 underline-offset-4 hover:text-accent"
                >
                  {day}
                </Link>
              ) : (
                <span className="font-serif text-lg text-ink-mute/60">{day}</span>
              )}
            </div>
          );
        })}
      </div>

      {data.days.length === 0 && <p className="mt-6 text-ink-soft">{t("No papers were saved this month. Open today's edition and it will appear here.")}</p>}
    </div>
  );
}

/** A past paper, read-only, rendered in the reader's current theme and layout. */
export function ArchiveDayPage() {
  const t = useT();
  const dateLine = useDateLine();
  const versionLabel = useVersionLabel();
  const { date } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const budget = params.get("budget") ? Number(params.get("budget")) : undefined;
  const version = params.get("version") ? Number(params.get("version")) : undefined;
  const { appearance } = useAppearance();
  const { isSaved, toggle } = useSaved();
  const { reactions, react } = useReactions();
  const q = useQuery({ queryKey: ["archive-day", date, budget, version], queryFn: () => archiveApi.day(date!, { budget, version }), enabled: !!date, retry: false, placeholderData: (prev) => prev });  // keep the current paper on screen while another loads

  if (q.isLoading) return <Spinner label="Fetching the paper" />;
  if (q.isError || !q.data) {
    const notFound = (q.error as { response?: { status?: number } } | null)?.response?.status === 404;
    return notFound ? (
      <div className="mx-auto max-w-reading py-16 text-center">
        <h2 className="font-serif text-2xl font-bold">{t("No paper was saved for that day.")}</h2>
        <p className="mt-2 text-ink-soft">{t("Only editions you opened are kept, and only for a limited time.")}</p>
        <Link to="/app/archive" className="btn mt-6">
          {t("Back to past editions")}
        </Link>
      </div>
    ) : (
      <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
    );
  }

  const d = q.data;
  const lengthEntry = d.available.find((a) => a.budget === d.budget);
  const handlers: StoryHandlers = { isSaved, onSave: toggle, reactions, onReact: react };
  const select = (b: number, v?: number) => {
    const next = new URLSearchParams();
    next.set("budget", String(b));
    if (v) next.set("version", String(v));
    setParams(next);
  };

  return (
    <div className={`layout-${appearance.layout} ${appearance.layout === "reader" ? "mx-auto max-w-reading" : ""}`} data-layout={appearance.layout}>
      <div className="mb-8 border border-ink bg-paper-deep p-4 text-center" role="note" data-testid="archive-banner">
        <p className="label !text-accent">{t("Archived edition · read-only")}</p>
        <h1 className="mt-1 font-serif text-3xl font-black sm:text-4xl">{dateLine(d.date)}</h1>
        <p className="mt-1 text-sm text-ink-soft">
          {lengthEntry ? t("{n}-minute edition", { n: lengthEntry.budget }) : ""} · {versionLabel(d.kind, d.edition.generated_at)} · {t("{n} stories", { n: d.edition.story_count })}
        </p>

        {d.available.length > 1 && (
          <div role="radiogroup" aria-label={t("Edition length")} className="mt-4 inline-flex flex-wrap justify-center border border-ink">
            {d.available.map((a, i) => (
              <button
                key={a.budget}
                role="radio"
                aria-checked={a.budget === d.budget}
                onClick={() => select(a.budget)}
                className={`px-4 py-1.5 text-xs font-semibold ${i > 0 ? "border-l border-ink" : ""} ${a.budget === d.budget ? "bg-ink text-paper" : "hover:bg-paper"}`}
              >
                {t("{n}-minute edition", { n: a.budget })}
              </button>
            ))}
          </div>
        )}
        {lengthEntry && lengthEntry.versions.length > 1 && (
          <div role="radiogroup" aria-label={t("Printing")} className="mt-3 flex flex-wrap justify-center gap-2">
            {lengthEntry.versions.map((v) => (
              <button
                key={v.version}
                role="radio"
                aria-checked={v.version === d.version}
                onClick={() => select(d.budget, v.version)}
                className={`border px-3 py-1 text-xs ${v.version === d.version ? "border-ink bg-ink text-paper" : "border-rule hover:border-ink"}`}
              >
                {versionLabel(v.kind, v.generated_at)}
              </button>
            ))}
          </div>
        )}
        <div className="mt-3 flex justify-center gap-5 text-xs">
          <button onClick={() => navigate("/app/archive")} className="text-ink-soft hover:text-accent">
            {t("All past editions")}
          </button>
          <button onClick={() => navigate(`/app/archive/${addDays(d.date, -1)}`)} className="text-ink-soft hover:text-accent">
            {t("Day before")}
          </button>
        </div>
      </div>

      {d.edition.story_count > 0 && (
        <div className="mb-8">
          <AudioPlayer edition={d.edition} loadEnglish={() => archiveApi.day(d.date, { budget: d.budget, version: d.version, language: "en" }).then((x) => x.edition)} />
        </div>
      )}
      <TranslationNotice edition={d.edition} />
      <EditionBody edition={d.edition} h={handlers} layout={appearance.layout} />
      <EndOfEdition />
    </div>
  );
}
