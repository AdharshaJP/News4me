import { useQuery } from "@tanstack/react-query";
import { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ErrorState, Notice, PageHeading, Spinner } from "../components/common";
import { useAuth } from "../context/AuthContext";
import { LOCALES, useLanguage, useT } from "../i18n";
import { errorMessage } from "../services/api";
import { reportApi } from "../services/endpoints";
import type { WeeklyReport } from "../types";

const day = (iso: string, locale: string) => new Date(`${iso}T12:00:00`).toLocaleDateString(locale, { month: "long", day: "numeric" });

function Section({ title, headline, children }: { title: string; headline: string; children?: ReactNode }) {
  const t = useT();
  return (
    <section aria-label={t(title)} className="sec-rule">
      <h2 className="section-title">{t(title)}</h2>
      <p className="mt-3 font-serif text-2xl font-bold leading-snug">{headline}</p>
      {children && <div className="mt-4">{children}</div>}
    </section>
  );
}

/** A thin bar sized by how many stories, shown next to the count. A visual of counts, never of scores. */
function CountBar({ count, max }: { count: number; max: number }) {
  return (
    <div className="h-2 bg-paper-edge" aria-hidden>
      <div className="h-full bg-ink" style={{ width: `${Math.max(6, Math.round((count / Math.max(max, 1)) * 100))}%` }} />
    </div>
  );
}

function ReportBody({ r }: { r: WeeklyReport }) {
  const t = useT();
  const maxTopic = Math.max(...(r.reading?.topics.map((x) => x.count) ?? [1]));
  const maxSource = Math.max(...(r.sources?.top.map((s) => s.count) ?? [1]));
  return (
    <div className="space-y-12">
      {r.reading && (
        <Section title="What you read" headline={r.reading.headline}>
          <ul className="divide-y divide-rule border-y border-rule" data-testid="reading-topics">
            {r.reading.topics.map((x) => (
              <li key={x.topic} className="grid grid-cols-[7.5rem_1fr_auto] items-center gap-3 py-2.5 sm:grid-cols-[10rem_1fr_11rem]">
                <span className="font-serif text-lg font-bold">{t(x.topic)}</span>
                <CountBar count={x.count} max={maxTopic} />
                <span className="text-right text-sm text-ink-soft">
                  {x.count} {x.count === 1 ? t("story") : t("stories")} · {t(x.amount)}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {r.shifts && (
        <Section title="How your reading shifted" headline={r.shifts.headline}>
          {r.shifts.items.length > 0 && (
            <ul className="space-y-2 font-text text-[1.0625rem] text-ink-soft" data-testid="shifts">
              {r.shifts.items.map((s) => (
                <li key={s.topic} className="border-l-2 border-accent pl-3">
                  {s.text}
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}

      {r.edition && (
        <Section title="What shaped your editions" headline={r.edition.headline}>
          <ul className="space-y-2 font-text text-[1.0625rem] text-ink-soft" data-testid="drivers">
            {r.edition.drivers.map((d) => (
              <li key={d.kind} className="border-l-2 border-rule pl-3">
                {d.text}
              </li>
            ))}
          </ul>
          {r.edition.followed_topics.length > 0 && (
            <p className="mt-3 text-sm text-ink-mute">{t("Topics you follow that appeared most: {topics}.", { topics: r.edition.followed_topics.map((x) => t(x)).join(", ") })}</p>
          )}
        </Section>
      )}

      {r.sources && (
        <Section title="Where it came from" headline={r.sources.headline}>
          <ul className="divide-y divide-rule border-y border-rule" data-testid="sources">
            {r.sources.top.map((s) => (
              <li key={s.name} className="grid grid-cols-[8rem_1fr_auto] items-center gap-3 py-2.5 sm:grid-cols-[12rem_1fr_6rem]">
                <span className="font-sans text-sm font-semibold">{s.name}</span>
                <CountBar count={s.count} max={maxSource} />
                <span className="text-right text-sm text-ink-soft">
                  {s.count} {s.count === 1 ? t("story") : t("stories")}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {r.blind_spots && (
        <Section title="Blind spots" headline={r.blind_spots.headline}>
          <p className="max-w-2xl text-sm text-ink-soft" data-testid="blind-note">
            {r.blind_spots.note}
          </p>
          {r.blind_spots.items.length > 0 && (
            <ul className="mt-5 space-y-6" data-testid="blind-spots">
              {r.blind_spots.items.map((b) => (
                <li key={b.topic}>
                  <p className="font-text text-[1.0625rem] text-ink">{b.text}</p>
                  {b.examples.length > 0 && (
                    <ul className="mt-2 space-y-1 text-sm">
                      {b.examples.map((e) => (
                        <li key={e.id}>
                          <Link to={`/app/article/${e.id}`} className="headline-link font-medium">
                            {e.title}
                          </Link>
                          <span className="text-ink-mute"> · {e.source_name}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}
    </div>
  );
}

/** "Your week in reading": plain words and counts, never scores. Computed from what you opened and what your editions showed. */
export function ReportPage() {
  const { user } = useAuth();
  const t = useT();
  const language = useLanguage();
  const q = useQuery({ queryKey: ["weekly-report", user?.id], queryFn: reportApi.weekly });

  if (q.isLoading) return <Spinner label="Reading your week" />;
  if (q.isError || !q.data) return <ErrorState message={errorMessage(q.error, "We couldn't build your report right now.")} onRetry={() => q.refetch()} />;
  const r = q.data;

  return (
    <div className="mx-auto max-w-3xl" style={{ maxWidth: "48rem" }}>
      <PageHeading kicker={t("{from} to {to}", { from: day(r.period_start, LOCALES[language]), to: day(r.period_end, LOCALES[language]) })} title="Your week in reading">
        {t("What you opened, how it moved, and what shaped your editions. Worked out from your own reading; nothing here is guessed.")}
      </PageHeading>

      {user?.language && user.language !== "en" && (
        <div className="mb-8">
          <Notice>The headings are translated, but the sentences in this report are still written in English for now.</Notice>
        </div>
      )}

      {r.status === "not_enough" ? (
        <div className="py-8 text-center" data-testid="not-enough">
          <p className="font-serif text-2xl font-bold">{t("Not enough reading yet")}</p>
          <p className="mx-auto mt-2 max-w-md text-ink-soft">{r.message}</p>
          <Link to="/app" className="btn mt-6">
            {t("Open today's edition")}
          </Link>
        </div>
      ) : (
        <ReportBody r={r} />
      )}

      <section className="mt-16 border-t border-rule pt-6" aria-label={t("Your controls")}>
        <h2 className="section-title">{t("It's yours to change")}</h2>
        <p className="mt-2 text-sm text-ink-soft">{t("Nothing in this report changes your newspaper by itself. If something here isn't what you want, you can change it.")}</p>
        <p className="mt-3 flex flex-wrap gap-x-6 gap-y-2 text-sm">
          <Link to="/app/profile" className="font-medium underline underline-offset-4 hover:text-accent">
            {t("What News4me knows about you")}
          </Link>
          <Link to="/app/preferences" className="font-medium underline underline-offset-4 hover:text-accent">
            {t("Settings: topics, reading time, language")}
          </Link>
        </p>
      </section>
    </div>
  );
}
