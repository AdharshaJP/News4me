import { useCallback, useEffect, useRef, useState } from "react";
import { interactionApi } from "../services/endpoints";
import type { InteractionType } from "../types";

/** Fire-and-forget signal to the personalization engine; never blocks or breaks the UI. */
export function track(articleId: string, type: InteractionType, readingDuration?: number) {
  interactionApi.record(articleId, type, readingDuration).catch(() => undefined);
}

/** Like / dislike / skip state for stories in an edition. */
export function useReactions() {
  const [reactions, setReactions] = useState<Record<string, "LIKE" | "DISLIKE" | "SKIP">>({});
  const react = useCallback((id: string, type: "LIKE" | "DISLIKE" | "SKIP") => {
    setReactions((r) => (r[id] === type ? r : { ...r, [id]: type }));
    track(id, type);
  }, []);
  return { reactions, react };
}

const READ_THRESHOLD_SECONDS = 15;

/** Tracks dwell time + scroll progress on the article page and reports a READ once the reader has engaged. */
export function useReadingProgress(articleId: string | undefined) {
  const [progress, setProgress] = useState(0);
  const start = useRef(Date.now());
  const sent = useRef(false);

  const sendRead = useCallback(() => {
    if (!articleId || sent.current) return;
    const seconds = Math.round((Date.now() - start.current) / 1000);
    if (seconds >= READ_THRESHOLD_SECONDS) {
      sent.current = true;
      track(articleId, "READ", seconds);
    }
  }, [articleId]);

  useEffect(() => {
    if (!articleId) return;
    start.current = Date.now();
    sent.current = false;
    track(articleId, "OPEN");
    const onScroll = () => {
      const h = document.documentElement;
      const max = h.scrollHeight - h.clientHeight;
      setProgress(max > 0 ? Math.min(100, Math.round((h.scrollTop / max) * 100)) : 100);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    const timer = window.setTimeout(sendRead, READ_THRESHOLD_SECONDS * 1000 + 100);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.clearTimeout(timer);
      sendRead();
    };
  }, [articleId, sendRead]);

  return { progress, markRead: () => {
    if (!articleId) return;
    sent.current = true;
    track(articleId, "READ", Math.round((Date.now() - start.current) / 1000));
  } };
}
