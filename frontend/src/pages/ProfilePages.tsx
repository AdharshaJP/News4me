import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, TrendingUp, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ErrorState, Notice, PageHeading, Spinner } from "../components/common";
import { ReadingTimeSelector } from "../components/ReadingTimeSelector";
import { AppearancePicker } from "../components/AppearancePicker";
import { FollowPhraseButton } from "../components/FollowButton";
import { DisplayNameForm } from "../components/discussion/parts";
import { DeleteAccount } from "../components/account";
import { CountryPicker } from "../components/CountryPicker";
import { NotificationSettings, ProfileEditor } from "./SocialPages";
import { LanguagePicker } from "../components/LanguagePicker";
import { TopicPicker } from "../components/TopicPicker";
import { useAuth } from "../context/AuthContext";
import { useT } from "../i18n";
import { errorMessage } from "../services/api";
import { prefApi } from "../services/endpoints";
import type { Personalization, ReadingBudget } from "../types";

const SOURCE_LABEL = { ONBOARDING: "You chose this", MANUAL: "You chose this", BEHAVIOR: "Learned from reading" } as const;

function usePersonalization() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["personalization"], queryFn: prefApi.personalization });
  return { q, qc };
}

/** "What News4me Knows About You" */
export function ProfilePage() {
  const { user } = useAuth();
  const tr = useT();
  const { q, qc } = usePersonalization();
  const [adding, setAdding] = useState(false);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["personalization"] });
    qc.invalidateQueries({ queryKey: ["edition"] });
  };
  const remove = useMutation({ mutationFn: (t: string) => prefApi.removeTopic(t), onSuccess: refresh });
  const add = useMutation({ mutationFn: (t: string) => prefApi.addTopic(t), onSuccess: () => { refresh(); setAdding(false); } });
  const reset = useMutation({ mutationFn: () => prefApi.reset(), onSuccess: refresh });

  if (q.isLoading) return <Spinner />;
  if (q.isError || !q.data) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />;
  const p: Personalization = q.data;
  const unused = p.available_topics.filter((t) => !p.interests.some((i) => i.topic === t));

  return (
    <div className="mx-auto max-w-3xl" style={{ maxWidth: "48rem" }}>
      <PageHeading kicker={user?.name} title="What News4me Knows About You">
        {tr("This is everything your newspaper uses to choose stories. You stay in control: add, remove or reset anything.")}{" "}
        <Link to="/app/report" className="font-medium underline underline-offset-4 hover:text-accent">
          {tr("See your weekly reading report")}
        </Link>
        .
      </PageHeading>

      <section aria-label={tr("Your interests")}>
        <div className="flex items-center justify-between">
          <h2 className="section-title">{tr("Your interests")}</h2>
          <button className="inline-flex items-center gap-1 text-sm text-ink-soft hover:text-accent" onClick={() => setAdding((a) => !a)}>
            <Plus className="h-4 w-4" aria-hidden /> {tr("Add interest")}
          </button>
        </div>

        {adding && (
          <div className="my-4 border border-rule bg-paper-deep p-4">
            {unused.length === 0 ? (
              <p className="text-sm text-ink-soft">{tr("You're following every topic.")}</p>
            ) : (
              <TopicPicker topics={unused} selected={[]} onToggle={(x) => add.mutate(x)} />
            )}
          </div>
        )}

        {p.interests.length === 0 ? (
          <p className="mt-4 text-ink-soft">{tr("No interests yet. Add some, or just start reading and we'll learn.")}</p>
        ) : (
          <ul className="mt-4 divide-y divide-rule border-y border-rule">
            {p.interests.map((i) => (
              <li key={i.topic} className="grid grid-cols-[110px_1fr_auto] items-center gap-3 py-3 sm:grid-cols-[150px_1fr_160px_auto]">
                <span className="font-serif text-lg font-bold">{tr(i.topic)}</span>
                <div className="h-2 bg-paper-edge" role="meter" aria-label={tr("{topic} interest", { topic: tr(i.topic) })} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(i.score * 100)}>
                  <div className="h-full bg-ink" style={{ width: `${Math.max(4, Math.round(i.score * 100))}%` }} />
                </div>
                <span className="hidden items-center gap-1 text-xs text-ink-mute sm:flex">
                  {i.trending_up && <TrendingUp className="h-3.5 w-3.5 text-accent" aria-hidden />}
                  {tr(SOURCE_LABEL[i.source])}
                </span>
                <button aria-label={tr("Remove {topic}", { topic: tr(i.topic) })} className="p-1 text-ink-mute hover:text-accent" onClick={() => remove.mutate(i.topic)}>
                  <X className="h-4 w-4" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="mt-12" aria-label={tr("Recently explored")}>
        <h2 className="section-title">{tr("Recently explored")}</h2>
        {p.recently_explored.length === 0 ? (
          <p className="mt-3 text-ink-soft">{tr("Read a few stories and the subjects you keep returning to will appear here.")}</p>
        ) : (
          <ul className="mt-3 flex flex-wrap gap-2">
            {p.recently_explored.map((t) => (
              <li key={t}>
                <span className="inline-flex items-center border border-rule bg-surface text-sm">
                  <Link to={`/app/search?q=${encodeURIComponent(t)}`} className="px-3 py-1.5 hover:text-accent">
                    {t}
                  </Link>
                  <FollowPhraseButton phrase={t} />
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="mt-12 border-t border-rule pt-6">
        <h2 className="section-title">{tr("Reset what we've learned")}</h2>
        <p className="mt-2 text-sm text-ink-soft">
          {tr("Forget everything inferred from your reading ({n} signals so far). Interests you chose yourself stay.", { n: p.interactions_count })}
        </p>
        <button
          className="btn-ghost mt-4"
          disabled={reset.isPending}
          onClick={() => window.confirm(tr("Forget everything learned from your reading?")) && reset.mutate()}
        >
          {tr("Reset learned preferences")}
        </button>
        {reset.isSuccess && <p className="mt-3 text-sm text-ink-soft">{tr("Done. Your newspaper starts fresh from your chosen interests.")}</p>}
      </section>
    </div>
  );
}

export function PreferencesPage() {
  const { user, refreshUser } = useAuth();
  const tr = useT();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["preferences"], queryFn: prefApi.get });
  const [draft, setDraft] = useState<string[] | null>(null);
  const [saved, setSaved] = useState(false);

  const explicit = q.data?.interests.filter((i) => i.source !== "BEHAVIOR").map((i) => i.topic) ?? [];
  const topics = draft ?? explicit;

  const save = useMutation({
    mutationFn: () => prefApi.put({ topics }),
    onSuccess: () => {
      setSaved(true);
      setDraft(null);
      qc.invalidateQueries();
    },
  });
  const budget = useMutation({
    mutationFn: (b: ReadingBudget) => prefApi.setBudget(b),
    onSuccess: async () => {
      await refreshUser();
      qc.invalidateQueries({ queryKey: ["preferences"] });
    },
  });

  if (q.isLoading) return <Spinner />;
  if (q.isError || !q.data) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />;

  return (
    <div className="mx-auto max-w-3xl" style={{ maxWidth: "48rem" }}>
      <PageHeading kicker="Settings" title="Personalize your paper" />
      <section id="style" className="mb-14">
        <h2 className="section-title mb-1">{tr("Newspaper style")}</h2>
        <p className="mb-5 text-sm text-ink-soft">{tr("Choose how your paper looks. Changes apply instantly and follow you to every device.")}</p>
        <AppearancePicker />
      </section>
      <section id="display-name" className="mb-14">
        <h2 className="section-title mb-1">{tr("Public display name")}</h2>
        <p className="mb-4 text-sm text-ink-soft">{tr("Used when you post or reply in a story's discussion. Your account name and email are never shown to other readers.")}</p>
        <DisplayNameForm />
      </section>
      <section id="profile" className="mb-14">
        <h2 className="section-title mb-1">{tr("Public profile")}</h2>
        <ProfileEditor />
      </section>
      <section id="notifications" className="mb-14">
        <h2 className="section-title mb-1">{tr("Notifications")}</h2>
        <NotificationSettings />
      </section>
      <section id="language" className="mb-14">
        <h2 className="section-title mb-1">{tr("Language")}</h2>
        <p className="mb-5 text-sm text-ink-soft">{tr("Read the whole paper in English, Tamil or Hindi. Saved to your account.")}</p>
        <LanguagePicker />
      </section>
      <section id="country" className="mb-14">
        <h2 className="section-title mb-1">{tr("Country")}</h2>
        <p className="mb-5 text-sm text-ink-soft">{tr("Global by default. Pick a country to get news from its own local outlets. Saved to your account.")}</p>
        <CountryPicker variant="full" />
      </section>
      <section>
        <h2 className="section-title mb-3">{tr("Default reading time")}</h2>
        <ReadingTimeSelector value={user?.default_reading_budget ?? 10} onChange={(b) => budget.mutate(b)} />
      </section>
      <section className="mt-12">
        <h2 className="section-title mb-4">{tr("Topics you follow")}</h2>
        <TopicPicker
          topics={q.data.available_topics}
          selected={topics}
          onToggle={(x) => {
            setSaved(false);
            setDraft(topics.includes(x) ? topics.filter((y) => y !== x) : [...topics, x]);
          }}
        />
        <div className="mt-6 flex items-center gap-4">
          <button className="btn" disabled={draft === null || save.isPending} onClick={() => save.mutate()}>
            {tr("Save interests")}
          </button>
          {saved && <span className="text-sm text-ink-soft">{tr("Saved. Tomorrow's edition will reflect this; reprint today's from the front page.")}</span>}
        </div>
        {save.isError && (
          <div className="mt-4">
            <Notice tone="error">{errorMessage(save.error)}</Notice>
          </div>
        )}
      </section>
      <section id="account" className="mt-16 border-t border-rule pt-6">
        <h2 className="section-title mb-2">{tr("Your account")}</h2>
        <DeleteAccount />
      </section>
    </div>
  );
}

export function NotFoundPage() {
  const tr = useT();
  return (
    <div className="mx-auto max-w-reading px-4 py-24 text-center">
      <p className="label">404</p>
      <h1 className="mt-2 font-serif text-4xl font-bold">{tr("This page isn't in today's edition.")}</h1>
      <Link to="/" className="btn mt-8">
        {tr("Back to the front page")}
      </Link>
    </div>
  );
}
