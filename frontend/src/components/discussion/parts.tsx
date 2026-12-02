import { ChevronDown, ChevronUp } from "lucide-react";
import { FormEvent, ReactNode, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { Avatar } from "../Avatar";
import { FollowControls, readerPath } from "../ReaderFollow";
import { useAgo, useT } from "../../i18n";
import { errorMessage } from "../../services/api";
import { userApi } from "../../services/endpoints";
import type { DiscussionAuthor, ItemStatus, PostSort, ReportReason } from "../../types";
import { Notice } from "../common";
import { useReport } from "../../discussion/hooks";

export const LIMITS = { title: 200, post: 5000, comment: 3000 };

export const SORTS: { id: PostSort; label: string; hint: string }[] = [
  { id: "relevant", label: "Most relevant", hint: "Votes and recency together" },
  { id: "new", label: "Newest", hint: "Latest first" },
  { id: "top", label: "Most upvoted", hint: "Highest net votes first" },
];

/** Posts under a story can also be ordered by how many replies they have and by what was active most recently. */
export const POST_SORTS: typeof SORTS = [
  ...SORTS,
  { id: "replied", label: "Most replied", hint: "Most replies first" },
  { id: "active", label: "Most active", hint: "Most recent reply first" },
];

export function SortPicker<S extends PostSort = PostSort>({ value, onChange, sorts = SORTS as typeof POST_SORTS }: { value: S; onChange: (s: S) => void; sorts?: typeof SORTS }) {
  const t = useT();
  return (
    <div role="radiogroup" aria-label={t("Sort discussion")} className="inline-flex flex-wrap border border-ink text-xs">
      {sorts.map((s, i) => (
        <button
          key={s.id}
          role="radio"
          aria-checked={value === s.id}
          title={t(s.hint)}
          onClick={() => onChange(s.id as S)}
          className={`px-3 py-1.5 font-semibold ${i > 0 ? "border-l border-ink" : ""} ${value === s.id ? "bg-ink text-paper" : "hover:bg-paper-deep"}`}
        >
          {t(s.label)}
        </button>
      ))}
    </div>
  );
}

/** A slim marginal control: up, one net number, down. No karma, no badges. */
export function VoteControl({ score, myVote, onVote, disabled, reason, noun }: { score: number; myVote: number; onVote: (v: -1 | 0 | 1) => void; disabled?: boolean; reason?: string; noun: string }) {
  const t = useT();
  const btn = (active: boolean) => `p-0.5 transition ${active ? "text-accent" : "text-ink-mute hover:text-ink"} disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:text-ink-mute`;
  return (
    <div className="inline-flex items-center gap-1" title={disabled ? reason : undefined}>
      <button className={btn(myVote === 1)} aria-label={noun === "post" ? t("Upvote this post") : t("Upvote this comment")} aria-pressed={myVote === 1} disabled={disabled} onClick={() => onVote(myVote === 1 ? 0 : 1)}>
        <ChevronUp className="h-4 w-4" aria-hidden />
      </button>
      <span className="min-w-[1.5rem] text-center font-sans text-sm font-semibold tabular-nums" aria-label={t("Net votes: {n}", { n: score })}>
        {score}
      </span>
      <button className={btn(myVote === -1)} aria-label={noun === "post" ? t("Downvote this post") : t("Downvote this comment")} aria-pressed={myVote === -1} disabled={disabled} onClick={() => onVote(myVote === -1 ? 0 : -1)}>
        <ChevronDown className="h-4 w-4" aria-hidden />
      </button>
    </div>
  );
}

export function Byline({ author, createdAt, editedAt, pending, status }: { author: DiscussionAuthor | null; createdAt: string; editedAt: string | null; pending?: boolean; status: ItemStatus }) {
  const t = useT();
  const ago = useAgo();
  return (
    <p className="flex flex-wrap items-baseline gap-x-2 text-xs text-ink-mute">
      {status === "ok" && author && (
        <span className="inline-flex flex-wrap items-center gap-2">
          <Avatar avatar={author.avatar} size="sm" />
          <Link to={readerPath(author.name)} className="font-sans text-sm font-semibold text-ink hover:text-accent">
            {author.name}
          </Link>
          {author.is_you && <span className="font-normal text-ink-mute">({t("you")})</span>}
          {!author.is_you && <FollowControls name={author.name} iFollow={!!author.i_follow} notify={null} compact />}
        </span>
      )}
      <time dateTime={createdAt} title={new Date(createdAt).toLocaleString()}>
        {ago(createdAt)}
      </time>
      {editedAt && <span title={new Date(editedAt).toLocaleString()}>· {t("edited")}</span>}
      {pending && <span>· {t("saving…")}</span>}
    </p>
  );
}

export const PLACEHOLDER: Record<Exclude<ItemStatus, "ok">, string> = {
  deleted: "Deleted by the author.",
  removed: "Removed by a moderator.",
  hidden: "Hidden after reports, waiting for review.",
};

/** The words themselves: plain text, shown literally and never run as HTML. */
export function Words({ text, status, className = "", mentions }: { text: string | null; status: ItemStatus; className?: string; mentions?: string[] }) {
  const t = useT();
  if (status !== "ok" || text === null) {
    return <p className="font-text text-[0.9375rem] italic text-ink-mute">{t(PLACEHOLDER[status === "ok" ? "deleted" : status])}</p>;
  }
  return <p className={`whitespace-pre-wrap break-words font-text text-[1.0625rem] leading-relaxed text-ink ${className}`}>{withMentions(text, mentions)}</p>;
}

/** Turns "@Name" into a link to that reader's profile, but only for names the server confirmed are real readers. Everything else stays plain text. */
export function withMentions(text: string, mentions: string[] | undefined): ReactNode {
  if (!mentions?.length) return text;
  const escape = (n: string) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const names = [...mentions].sort((a, b) => b.length - a.length).map(escape);
  const parts = text.split(new RegExp(`(@(?:${names.join("|")}))(?![\\p{L}\\p{M}\\p{N}_])`, "giu"));
  return parts.map((part, i) => {
    if (i % 2 === 0) return part;
    const name = mentions.find((m) => m.toLowerCase() === part.slice(1).toLowerCase()) ?? part.slice(1);
    return (
      <Link key={i} to={readerPath(name)} className="font-semibold text-accent hover:underline">
        {part}
      </Link>
    );
  });
}

// ---------------------------------------------------------------- composing

interface ComposerProps {
  withTitle?: boolean;
  initialTitle?: string;
  initialBody?: string;
  bodyMax: number;
  submitLabel: string;
  placeholder: string;
  label: string;
  error?: string | null;
  autoFocus?: boolean;
  onSubmit: (v: { title: string; body: string }) => void;
  onCancel?: () => void;
}

export function Composer({ withTitle, initialTitle = "", initialBody = "", bodyMax, submitLabel, placeholder, label, error, autoFocus, onSubmit, onCancel }: ComposerProps) {
  const t = useT();
  const [title, setTitle] = useState(initialTitle);
  const [body, setBody] = useState(initialBody);
  const ok = body.trim().length > 0 && body.length <= bodyMax && (!withTitle || (title.trim().length > 0 && title.length <= LIMITS.title));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ok) onSubmit({ title, body });
  };
  return (
    <form onSubmit={submit} className="space-y-2" aria-label={t(label)}>
      {withTitle && <input className="input" aria-label={t("Title")} placeholder={t("A short title")} maxLength={LIMITS.title} value={title} onChange={(e) => setTitle(e.target.value)} autoFocus={autoFocus} />}
      <textarea className="input min-h-[5.5rem] resize-y font-text" aria-label={t(label)} placeholder={t(placeholder)} value={body} onChange={(e) => setBody(e.target.value)} autoFocus={autoFocus && !withTitle} />
      {body.length > bodyMax * 0.8 && (
        <p className={`text-xs ${body.length > bodyMax ? "text-accent" : "text-ink-mute"}`} aria-live="polite">
          {t("{n} of {max} characters", { n: body.length, max: bodyMax })}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-accent">
          {t(error)}
        </p>
      )}
      <div className="flex items-center gap-3">
        <button type="submit" className="btn !py-1.5" disabled={!ok}>
          {t(submitLabel)}
        </button>
        {onCancel && (
          <button type="button" className="text-sm text-ink-soft underline underline-offset-4 hover:text-accent" onClick={onCancel}>
            {t("Cancel")}
          </button>
        )}
      </div>
    </form>
  );
}

/** Readers pick a public name once. Their account name and email are never shown. */
export function DisplayNameForm({ onDone }: { onDone?: () => void }) {
  const { user, setUser } = useAuth();
  const t = useT();
  const [name, setName] = useState(user?.display_name ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function save(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      setUser(await userApi.setDisplayName(name));
      onDone?.();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <form onSubmit={save} className="space-y-2" data-testid="display-name-form">
      <label htmlFor="display-name" className="label block">
        {t("Choose a display name")}
      </label>
      <p className="text-sm text-ink-soft">{t("This is the only name other readers will see. It isn't your account name or email. 3 to 24 characters.")}</p>
      <div className="flex flex-wrap gap-2">
        <input id="display-name" className="input !w-64" value={name} maxLength={24} onChange={(e) => setName(e.target.value)} />
        <button className="btn !py-1.5" disabled={busy || name.trim().length < 3}>
          {busy ? t("Saving…") : t("Save name")}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-sm text-accent">
          {t(error)}
        </p>
      )}
    </form>
  );
}

/** Shows the name form until the reader has a display name, then the real content. */
export function NameGate({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  return user?.display_name ? <>{children}</> : <DisplayNameForm />;
}

// ---------------------------------------------------------------- reporting

const REASONS: { id: ReportReason; label: string }[] = [
  { id: "spam", label: "Spam or advertising" },
  { id: "abusive", label: "Abusive or hateful" },
  { id: "misleading", label: "Misleading or false" },
  { id: "off_topic", label: "Off topic" },
  { id: "other", label: "Something else" },
];

export function ReportBox({ kind, id, onClose }: { kind: "post" | "comment"; id: string; onClose: () => void }) {
  const t = useT();
  const report = useReport(kind);
  const [reason, setReason] = useState<ReportReason>("spam");
  const [note, setNote] = useState("");
  if (report.isSuccess) {
    return (
      <div className="mt-2" data-testid="report-done">
        <Notice>{t("Thank you. This was sent for review.")}</Notice>
        <button className="mt-1 text-xs underline underline-offset-4" onClick={onClose}>
          {t("Close")}
        </button>
      </div>
    );
  }
  return (
    <form
      className="mt-2 space-y-2 border border-rule bg-paper-deep p-3"
      aria-label={kind === "post" ? t("Report this post") : t("Report this comment")}
      onSubmit={(e) => {
        e.preventDefault();
        report.mutate({ id, reason, note: note.trim() || undefined });
      }}
    >
      <label className="label block" htmlFor={`reason-${id}`}>
        {t("Why are you reporting this?")}
      </label>
      <select id={`reason-${id}`} className="input" value={reason} onChange={(e) => setReason(e.target.value as ReportReason)}>
        {REASONS.map((r) => (
          <option key={r.id} value={r.id}>
            {t(r.label)}
          </option>
        ))}
      </select>
      <textarea className="input" aria-label={t("Anything to add? (optional)")} placeholder={t("Anything to add? (optional)")} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
      {report.isError && (
        <p role="alert" className="text-sm text-accent">
          {t(errorMessage(report.error))}
        </p>
      )}
      <div className="flex gap-3">
        <button className="btn !py-1.5" disabled={report.isPending}>
          {t("Send report")}
        </button>
        <button type="button" className="text-sm underline underline-offset-4" onClick={onClose}>
          {t("Cancel")}
        </button>
      </div>
    </form>
  );
}
