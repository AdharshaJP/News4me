import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CheckCheck } from "lucide-react";
import { FormEvent, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Avatar, AVATAR_COLORS } from "../components/Avatar";
import { ErrorState, Notice, PageHeading, Spinner } from "../components/common";
import { FollowControls, ReaderRow, readerPath } from "../components/ReaderFollow";
import { useAuth } from "../context/AuthContext";
import { useAgo, useLanguage, useT, LOCALES } from "../i18n";
import { errorMessage } from "../services/api";
import { socialApi } from "../services/endpoints";
import type { AppNotification, NotificationCategory, ReaderCard } from "../types";

// ---------------------------------------------------------------- public profile

export function ReaderProfilePage() {
  const { name = "" } = useParams();
  const t = useT();
  const ago = useAgo();
  const lang = useLanguage();
  const q = useQuery({ queryKey: ["reader", name], queryFn: () => socialApi.profile(name), retry: false });

  if (q.isLoading) return <Spinner />;
  if (q.isError || !q.data) {
    return (
      <div className="mx-auto max-w-2xl">
        <ErrorState message={errorMessage(q.error, "We couldn't find a reader with that name.")} onRetry={() => q.refetch()} />
        <p className="mt-4 text-center">
          <Link to="/app/following" className="text-sm underline underline-offset-4 hover:text-accent">
            {t("Find readers")}
          </Link>
        </p>
      </div>
    );
  }
  const p = q.data;
  const joined = new Date(p.joined).toLocaleDateString(LOCALES[lang], { month: "long", year: "numeric" });

  return (
    <div className="mx-auto max-w-3xl" style={{ maxWidth: "48rem" }}>
      <header className="mb-8 flex flex-wrap items-start gap-5 border-b border-ink pb-6" data-testid="reader-profile">
        <Avatar avatar={p.avatar} size="lg" />
        <div className="min-w-0 flex-1">
          <p className="label">{t("Reader")}</p>
          <h1 className="font-serif text-4xl font-bold leading-tight">{p.name}</h1>
          {p.bio && <p className="mt-2 max-w-xl text-ink-soft">{p.bio}</p>}
          <p className="mt-2 text-xs text-ink-mute">{t("Joined {date}", { date: joined })}</p>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            {p.is_you ? (
              <Link to="/app/preferences#profile" className="btn-ghost !px-3 !py-1.5 text-xs">
                {t("Edit your profile")}
              </Link>
            ) : (
              <FollowControls name={p.name} iFollow={p.i_follow} notify={p.notify} />
            )}
            {p.follows_me && !p.is_you && <span className="text-xs text-ink-mute">{t("Follows you")}</span>}
          </div>
        </div>
      </header>

      <dl className="mb-8 grid grid-cols-3 border border-ink text-center">
        {[
          [t("Followers"), p.followers],
          [t("Following"), p.following],
          [t("Discussion posts"), p.posts],
        ].map(([label, n], i) => (
          <div key={String(label)} className={`px-3 py-4 ${i > 0 ? "border-l border-ink" : ""}`}>
            <dt className="label">{label}</dt>
            <dd className="mt-1 font-serif text-3xl font-bold tabular-nums">{n}</dd>
          </div>
        ))}
      </dl>

      {p.mutual.count > 0 && (
        <p className="mb-8 text-sm text-ink-soft" data-testid="mutual">
          {t("{n} of the people you follow also follow {name}", { n: p.mutual.count, name: p.name })}: {p.mutual.names.join(", ")}
          {p.mutual.count > p.mutual.names.length ? ` ${t("and {n} more", { n: p.mutual.count - p.mutual.names.length })}` : ""}
        </p>
      )}

      <section>
        <h2 className="section-title mb-4">{t("Recent discussion activity")}</h2>
        {p.recent.length === 0 ? (
          <p className="text-ink-soft">{t("No public discussion activity yet.")}</p>
        ) : (
          <ul>
            {p.recent.map((a) => (
              <li key={`${a.kind}-${a.comment_id ?? a.post_id}`} className="border-b border-rule py-4">
                <p className="label">{a.kind === "post" ? t("Started a discussion") : t("Contributed to a discussion")}</p>
                <Link to={`/app/discussion/${a.post_id}${a.comment_id ? `?comment=${a.comment_id}` : ""}`} className="headline-link mt-1 block font-serif text-lg font-bold">
                  {a.text}
                </Link>
                <p className="mt-1 text-xs text-ink-mute">
                  {t("on")} {a.story_title} · {ago(a.created_at)} · {t("Net votes: {n}", { n: a.score })}
                  {a.kind === "post" ? ` · ${a.replies} ${a.replies === 1 ? t("reply") : t("replies")}` : ""}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

// ---------------------------------------------------------------- following / followers / find

type Tab = "following" | "followers" | "find";

function PeopleList({ tab, q }: { tab: "following" | "followers"; q: string }) {
  const t = useT();
  const list = useInfiniteQuery({
    queryKey: [tab, q],
    queryFn: ({ pageParam }) => (tab === "following" ? socialApi.following(pageParam, q) : socialApi.followers(pageParam, q)),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const rows = list.data?.pages.flatMap((p) => p.items) ?? [];
  if (list.isLoading) return <Spinner />;
  if (list.isError) return <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />;
  if (rows.length === 0) {
    return (
      <p className="py-10 text-center text-ink-soft">
        {q ? t("No one matches that name.") : tab === "following" ? t("You aren't following anyone yet. Find readers to follow in the Find readers tab, or from any discussion.") : t("No one follows you yet.")}
      </p>
    );
  }
  return (
    <>
      <ul>{rows.map((r) => <ReaderRow key={r.name} r={r} />)}</ul>
      {list.hasNextPage && (
        <div className="mt-6 text-center">
          <button className="btn-ghost" disabled={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
            {list.isFetchingNextPage ? t("Loading…") : t("Show more")}
          </button>
        </div>
      )}
    </>
  );
}

function FindReaders() {
  const t = useT();
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const found = useQuery({ queryKey: ["reader-search", term], queryFn: () => socialApi.search(term), enabled: term.length >= 2 });
  const rows: ReaderCard[] = found.data ?? [];
  function submit(e: FormEvent) {
    e.preventDefault();
    setTerm(text.trim());
  }
  return (
    <div>
      <form onSubmit={submit} role="search" className="mb-4 flex gap-3">
        <input className="input" aria-label={t("Search readers by display name")} placeholder={t("Search readers by display name")} value={text} onChange={(e) => setText(e.target.value)} maxLength={40} />
        <button className="btn">{t("Search")}</button>
      </form>
      {term.length >= 2 && found.isLoading && <Spinner />}
      {term.length >= 2 && !found.isLoading && rows.length === 0 && <p className="py-6 text-center text-ink-soft">{t("No one matches that name.")}</p>}
      <ul>{rows.map((r) => <ReaderRow key={r.name} r={r} />)}</ul>
    </div>
  );
}

export function FollowingPage() {
  const t = useT();
  const { user } = useAuth();
  const [tab, setTab] = useState<Tab>("following");
  const [filter, setFilter] = useState("");
  const tabs: { id: Tab; label: string }[] = [
    { id: "following", label: "Following" },
    { id: "followers", label: "Followers" },
    { id: "find", label: "Find readers" },
  ];
  return (
    <div className="mx-auto max-w-3xl" style={{ maxWidth: "48rem" }}>
      <PageHeading kicker="Readers" title="People">
        Follow readers whose discussions you value. Each person has their own bell: turn it on to hear when they start a discussion or add a top-level contribution, and off to follow quietly.
      </PageHeading>
      {!user?.display_name && (
        <div className="mb-6">
          <Notice tone="info">
            {t("Choose a display name in")}{" "}
            <Link to="/app/preferences#display-name" className="underline underline-offset-4">
              {t("Settings")}
            </Link>{" "}
            {t("to follow readers. It's the only name anyone sees.")}
          </Notice>
        </div>
      )}
      <div role="tablist" aria-label={t("People")} className="mb-5 inline-flex border border-ink text-sm">
        {tabs.map((x, i) => (
          <button key={x.id} role="tab" aria-selected={tab === x.id} onClick={() => setTab(x.id)} className={`px-4 py-2 font-semibold ${i > 0 ? "border-l border-ink" : ""} ${tab === x.id ? "bg-ink text-paper" : "hover:bg-paper-deep"}`}>
            {t(x.label)}
          </button>
        ))}
      </div>
      {tab !== "find" && (
        <input className="input mb-2" aria-label={t("Filter by name")} placeholder={t("Filter by name")} value={filter} onChange={(e) => setFilter(e.target.value)} maxLength={40} />
      )}
      {tab === "find" ? <FindReaders /> : <PeopleList tab={tab} q={filter.trim()} />}
    </div>
  );
}

// ---------------------------------------------------------------- notifications

export function NotificationText({ n }: { n: AppNotification }) {
  const t = useT();
  const name = n.actor?.name ?? t("A reader");
  const vars = { name, story: n.story_title };
  const line =
    n.kind === "mention"
      ? t("{name} mentioned you in the discussion about {story}", vars)
      : n.kind === "reply"
        ? t("{name} replied to you in the discussion about {story}", vars)
        : n.kind === "thread_activity"
          ? t("{name} replied in a discussion you follow, about {story}", vars)
          : n.comment_id
            ? t("{name} added a new contribution to the discussion about {story}", vars)
            : t("{name} posted a new discussion about {story}", vars);
  return (
    <>
      <span className="font-semibold">{line}</span>
      <span className="mt-0.5 block text-sm italic text-ink-soft">“{n.post_title}”</span>
    </>
  );
}

export function NotificationSettings() {
  const t = useT();
  const qc = useQueryClient();
  const prefs = useQuery({ queryKey: ["notification-preferences"], queryFn: socialApi.preferences });
  const change = useMutation({
    mutationFn: ({ kind, enabled }: { kind: string; enabled: boolean }) => socialApi.setPreference(kind, enabled),
    onSuccess: (data) => qc.setQueryData<NotificationCategory[]>(["notification-preferences"], data),
  });
  if (prefs.isLoading) return <Spinner />;
  if (prefs.isError || !prefs.data) return <ErrorState message={errorMessage(prefs.error)} onRetry={() => prefs.refetch()} />;
  return (
    <div>
      <ul className="divide-y divide-rule border-y border-rule">
        {prefs.data.map((c) => (
          <li key={c.kind} className="flex items-start justify-between gap-4 py-4">
            <div>
              <p className="font-semibold">{t(c.label)}</p>
              <p className="mt-0.5 text-sm text-ink-soft">{t(c.description)}</p>
            </div>
            <label className="inline-flex shrink-0 items-center gap-2 text-sm">
              <input type="checkbox" className="h-4 w-4 accent-accent" checked={c.enabled} disabled={change.isPending} onChange={(e) => change.mutate({ kind: c.kind, enabled: e.target.checked })} aria-label={t(c.label)} />
              {c.enabled ? t("On") : t("Off")}
            </label>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-sm text-ink-soft">
        {t("Whose activity you hear about is chosen person by person, with the bell on each reader.")}{" "}
        <Link to="/app/following" className="underline underline-offset-4 hover:text-accent">
          {t("Manage the people you follow")}
        </Link>
      </p>
      {change.isError && (
        <div className="mt-3">
          <Notice tone="error">{t(errorMessage(change.error))}</Notice>
        </div>
      )}
    </div>
  );
}

export function NotificationsPage() {
  const t = useT();
  const ago = useAgo();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [unreadOnly, setUnreadOnly] = useState(false);
  const list = useInfiniteQuery({
    queryKey: ["notifications", "list", unreadOnly],
    queryFn: ({ pageParam }) => socialApi.notifications(pageParam, unreadOnly),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["notifications"] });
  const readOne = useMutation({ mutationFn: (id: string) => socialApi.markRead(id), onSuccess: refresh });
  const readAll = useMutation({ mutationFn: () => socialApi.markAllRead(), onSuccess: refresh });
  const items = list.data?.pages.flatMap((p) => p.items) ?? [];
  const unread = list.data?.pages[0]?.unread ?? 0;

  return (
    <div className="mx-auto max-w-3xl" style={{ maxWidth: "48rem" }}>
      <PageHeading kicker="Community" title="Notifications">
        What people you follow post, plus mentions, replies to you and discussions you follow. Votes and reactions never notify.
      </PageHeading>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div role="radiogroup" aria-label={t("Show")} className="inline-flex border border-ink text-xs">
          {[
            [false, "All"],
            [true, "Unread"],
          ].map(([v, label], i) => (
            <button key={String(label)} role="radio" aria-checked={unreadOnly === v} onClick={() => setUnreadOnly(v as boolean)} className={`px-3 py-1.5 font-semibold ${i > 0 ? "border-l border-ink" : ""} ${unreadOnly === v ? "bg-ink text-paper" : "hover:bg-paper-deep"}`}>
              {t(label as string)}
            </button>
          ))}
        </div>
        <button className="btn-ghost inline-flex items-center gap-2 !px-3 !py-1.5 text-xs" disabled={unread === 0 || readAll.isPending} onClick={() => readAll.mutate()}>
          <CheckCheck className="h-4 w-4" aria-hidden /> {t("Mark all as read")}
        </button>
      </div>

      {list.isLoading && <Spinner />}
      {list.isError && <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />}
      {!list.isLoading && !list.isError && items.length === 0 && (
        <p className="py-12 text-center text-ink-soft">{unreadOnly ? t("You're all caught up.") : t("No notifications yet. Follow readers and turn on their bell to hear about their discussions.")}</p>
      )}
      <ul>
        {items.map((n) => (
          <li key={n.id} className="border-b border-rule">
            <button
              className={`flex w-full items-start gap-3 py-4 text-left hover:bg-paper-deep ${n.read ? "" : "bg-paper-deep/60"}`}
              onClick={() => {
                if (!n.read) readOne.mutate(n.id);
                navigate(n.link);
              }}
            >
              <span aria-hidden className={`mt-2 h-2 w-2 shrink-0 rounded-full ${n.read ? "bg-transparent" : "bg-accent"}`} />
              <Avatar avatar={n.actor?.avatar} />
              <span className="min-w-0 flex-1">
                <NotificationText n={n} />
                <span className="mt-1 block text-xs text-ink-mute">
                  {ago(n.created_at)}
                  {!n.read && <span className="ml-2 font-semibold text-accent">{t("New")}</span>}
                </span>
              </span>
            </button>
            {n.actor && (
              <p className="pb-3 pl-14 text-xs">
                <Link to={readerPath(n.actor.name)} className="text-ink-mute underline underline-offset-4 hover:text-accent">
                  {t("View {name}'s profile", { name: n.actor.name })}
                </Link>
              </p>
            )}
          </li>
        ))}
      </ul>
      {list.hasNextPage && (
        <div className="mt-6 text-center">
          <button className="btn-ghost" disabled={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
            {list.isFetchingNextPage ? t("Loading…") : t("Show more")}
          </button>
        </div>
      )}

      <section className="mt-14">
        <h2 className="section-title mb-3">{t("What you're notified about")}</h2>
        <NotificationSettings />
      </section>
    </div>
  );
}

/** The bell in the header: a count of what's new, nothing more. Polls gently; the page itself is the real notification centre. */
export function NotificationBell() {
  const t = useT();
  const q = useQuery({ queryKey: ["notifications", "unread"], queryFn: socialApi.unread, refetchInterval: 60_000, staleTime: 30_000 });
  const n = q.data ?? 0;
  return (
    <Link to="/app/notifications" className="relative inline-flex items-center text-ink-soft hover:text-accent" aria-label={n > 0 ? t("Notifications, {n} unread", { n }) : t("Notifications")}>
      <Bell className="h-5 w-5" aria-hidden />
      {n > 0 && (
        <span className="absolute -right-2 -top-2 min-w-[1.1rem] rounded-full bg-accent px-1 text-center text-[0.65rem] font-bold leading-[1.1rem] text-white" data-testid="unread-badge">
          {n > 99 ? "99+" : n}
        </span>
      )}
    </Link>
  );
}

// ---------------------------------------------------------------- settings: public profile

export function ProfileEditor() {
  const { user, setUser } = useAuth();
  const t = useT();
  const [bio, setBio] = useState(user?.bio ?? "");
  const [color, setColor] = useState<string | null>(user?.avatar_color ?? null);
  const [saved, setSaved] = useState(false);
  const save = useMutation({
    mutationFn: () => socialApi.setProfile(bio.trim() || null, color),
    onSuccess: (u) => {
      setUser(u);
      setSaved(true);
    },
  });
  if (!user?.display_name) {
    return <p className="text-sm text-ink-soft">{t("Choose a display name above first. Your public profile is built around it.")}</p>;
  }
  const preview = { initial: user.display_name.slice(0, 1).toUpperCase(), color: color ?? "ink" };
  return (
    <div data-testid="profile-editor">
      <p className="mb-4 text-sm text-ink-soft">{t("Other signed-in readers can see your display name, picture, bio, join date, follower counts and public discussion activity. Never your email or account name.")}</p>
      <div className="mb-5 flex items-center gap-4">
        <Avatar avatar={preview} size="lg" />
        <div role="radiogroup" aria-label={t("Avatar colour")} className="flex flex-wrap gap-2">
          {Object.entries(AVATAR_COLORS).map(([id, hex]) => (
            <button key={id} type="button" role="radio" aria-checked={(color ?? "") === id} aria-label={t(id)} onClick={() => { setColor(id); setSaved(false); }} className={`h-8 w-8 rounded-full border-2 ${(color ?? "") === id ? "border-ink" : "border-transparent"}`} style={{ backgroundColor: hex }} />
          ))}
        </div>
      </div>
      <label htmlFor="bio" className="label block">
        {t("Short bio (optional)")}
      </label>
      <textarea id="bio" className="input mt-1 !h-20" maxLength={160} value={bio} onChange={(e) => { setBio(e.target.value); setSaved(false); }} />
      <p className="mt-1 text-xs text-ink-mute">{bio.length}/160</p>
      <div className="mt-3 flex flex-wrap items-center gap-4">
        <button className="btn" disabled={save.isPending} onClick={() => save.mutate()}>
          {save.isPending ? t("Saving…") : t("Save profile")}
        </button>
        <Link to={readerPath(user.display_name)} className="text-sm underline underline-offset-4 hover:text-accent">
          {t("View my public profile")}
        </Link>
        {saved && <span className="text-sm text-ink-soft">{t("Saved.")}</span>}
      </div>
      {save.isError && (
        <div className="mt-3">
          <Notice tone="error">{t(errorMessage(save.error))}</Notice>
        </div>
      )}
    </div>
  );
}
