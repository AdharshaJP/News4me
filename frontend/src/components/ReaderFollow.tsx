import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, BellOff, UserCheck, UserPlus } from "lucide-react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useT } from "../i18n";
import { errorMessage } from "../services/api";
import { socialApi } from "../services/endpoints";
import type { FollowState, ReaderCard } from "../types";
import { Avatar } from "./Avatar";

interface Relation {
  i_follow: boolean;
  notify: boolean | null;
}

/**
 * One shared record per reader, so a follow button in a discussion, on a profile and in a list always agree with each other.
 * The server's answer to each action is the truth; nothing here counts followers itself.
 */
function useRelation(name: string, initial: Relation) {
  const qc = useQueryClient();
  const key = ["follow", name];
  const rel = useQuery<Relation>({ queryKey: key, queryFn: async () => initial, initialData: initial, staleTime: Infinity }).data ?? initial;
  const apply = (s: FollowState) => {
    qc.setQueryData<Relation>(key, { i_follow: s.i_follow, notify: s.notify });
    qc.invalidateQueries({ queryKey: ["reader"] });
    qc.invalidateQueries({ queryKey: ["following"] });
    qc.invalidateQueries({ queryKey: ["followers"] });
  };
  const follow = useMutation({ mutationFn: () => socialApi.follow(name), onSuccess: apply });
  const unfollow = useMutation({ mutationFn: () => socialApi.unfollow(name), onSuccess: apply });
  const notify = useMutation({ mutationFn: (on: boolean) => socialApi.setNotify(name, on), onSuccess: apply });
  return { rel, follow, unfollow, notify };
}

/** Follow / Following, and, once following, this person's own notification bell. Never shown for yourself. */
export function FollowControls({ name, iFollow, notify, isYou, compact }: { name: string; iFollow: boolean; notify: boolean | null; isYou?: boolean; compact?: boolean }) {
  const { user } = useAuth();
  const t = useT();
  const { rel, follow, unfollow, notify: setNotify } = useRelation(name, { i_follow: iFollow, notify });
  if (isYou || user?.display_name?.toLowerCase() === name.toLowerCase()) return null;
  const busy = follow.isPending || unfollow.isPending || setNotify.isPending;
  const error = follow.error ?? unfollow.error ?? setNotify.error;
  const needsName = !user?.display_name;

  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <button
        type="button"
        disabled={busy}
        aria-pressed={rel.i_follow}
        title={needsName ? t("Choose a display name in Settings to follow readers.") : undefined}
        onClick={() => (needsName ? undefined : rel.i_follow ? unfollow.mutate() : follow.mutate())}
        className={`inline-flex items-center gap-1.5 border px-2.5 py-1 text-xs font-semibold transition disabled:opacity-50 ${rel.i_follow ? "border-ink bg-ink text-paper hover:bg-accent hover:border-accent" : "border-ink hover:bg-paper-deep"} ${needsName ? "cursor-not-allowed opacity-60" : ""}`}
        aria-label={rel.i_follow ? t("Unfollow {name}", { name }) : t("Follow {name}", { name })}
      >
        {rel.i_follow ? <UserCheck className="h-3.5 w-3.5" aria-hidden /> : <UserPlus className="h-3.5 w-3.5" aria-hidden />}
        {!compact && (rel.i_follow ? t("Following") : t("Follow"))}
      </button>
      {rel.i_follow && rel.notify !== null && (
        <button
          type="button"
          disabled={busy}
          aria-pressed={rel.notify === true}
          onClick={() => setNotify.mutate(!(rel.notify === true))}
          title={rel.notify ? t("Notifications on. Click to turn off.") : t("Notifications off. Click to turn on.")}
          aria-label={rel.notify ? t("Turn off notifications for {name}", { name }) : t("Turn on notifications for {name}", { name })}
          className={`inline-flex items-center gap-1.5 border px-2 py-1 text-xs transition disabled:opacity-50 ${rel.notify ? "border-accent text-accent" : "border-rule text-ink-mute hover:border-ink hover:text-ink"}`}
        >
          {rel.notify ? <Bell className="h-3.5 w-3.5" aria-hidden /> : <BellOff className="h-3.5 w-3.5" aria-hidden />}
          {!compact && (rel.notify ? t("Notifications on") : t("Notifications off"))}
        </button>
      )}
      {error && (
        <span role="alert" className="text-xs text-accent">
          {t(errorMessage(error))}
        </span>
      )}
    </span>
  );
}

export function readerPath(name: string): string {
  return `/app/readers/${encodeURIComponent(name)}`;
}

/** One reader in a list: avatar, name, short bio and their follow controls. */
export function ReaderRow({ r }: { r: ReaderCard }) {
  const t = useT();
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 border-b border-rule py-4" data-testid="reader-row">
      <div className="flex min-w-0 items-center gap-3">
        <Avatar avatar={r.avatar} />
        <div className="min-w-0">
          <Link to={readerPath(r.name)} className="font-sans text-sm font-semibold hover:text-accent">
            {r.name}
          </Link>
          {r.follows_me && <span className="ml-2 text-xs text-ink-mute">{t("Follows you")}</span>}
          {r.bio && <p className="truncate text-sm text-ink-soft">{r.bio}</p>}
        </div>
      </div>
      <FollowControls name={r.name} iFollow={r.i_follow} notify={r.notify} isYou={r.is_you} compact />
    </li>
  );
}
