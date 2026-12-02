import { useCallback, useEffect, useRef, useState } from "react";
import type { Language } from "../types";
import type { SpeechProvider, VoiceInfo } from "./provider";
import { BCP47, chunkText, missingVoices, pickVoice, Segment } from "./script";

export type AudioStatus = "idle" | "loading" | "playing" | "paused" | "ended" | "error";
export const RATES = [0.75, 1, 1.25, 1.5, 2];
const RATE_KEY = "n4m-audio-rate";
/** If a piece has not started speaking by then, the engine is not going to (e.g. no voices installed). */
export const START_TIMEOUT_MS = 5000;
const NO_START = "the speech engine did not start. This device may have no voices installed";

interface Cursor {
  seg: number;
  part: number;
  chunk: number;
}

function readRate(): number {
  try {
    const v = Number(localStorage.getItem(RATE_KEY));
    return RATES.includes(v) ? v : 1;
  } catch {
    return 1;
  }
}

/** Plays a script through a SpeechProvider, one small chunk at a time, so pausing, skipping and changing speed are always responsive. */
export function useAudioEdition(segments: Segment[], provider: SpeechProvider) {
  const [status, setStatus] = useState<AudioStatus>("idle");
  const [seg, setSeg] = useState(0);
  const [rate, setRateState] = useState(readRate);
  const [error, setError] = useState<string | null>(null);
  const [missing, setMissing] = useState<Language[]>([]);

  const cursor = useRef<Cursor>({ seg: 0, part: 0, chunk: 0 });
  const voices = useRef<VoiceInfo[]>([]);
  const token = useRef(0); // bumping this makes callbacks from cancelled speech harmless
  const rateRef = useRef(rate);
  const segsRef = useRef(segments);
  const statusRef = useRef(status);
  const speakRef = useRef<(c: Cursor) => void>(() => undefined);
  const watchdog = useRef<number | null>(null);
  const clearWatchdog = useCallback(() => {
    if (watchdog.current !== null) window.clearTimeout(watchdog.current);
    watchdog.current = null;
  }, []);
  segsRef.current = segments;
  statusRef.current = status;

  const advance = useCallback((c: Cursor) => {
    const segs = segsRef.current;
    const chunks = chunkText(segs[c.seg].parts[c.part].text);
    let next: Cursor | null = null;
    if (c.chunk + 1 < chunks.length) next = { ...c, chunk: c.chunk + 1 };
    else if (c.part + 1 < segs[c.seg].parts.length) next = { seg: c.seg, part: c.part + 1, chunk: 0 };
    else if (c.seg + 1 < segs.length) next = { seg: c.seg + 1, part: 0, chunk: 0 };
    if (!next) {
      setStatus("ended");
      return;
    }
    speakRef.current(next);
  }, []);

  const speakAt = useCallback(
    (c: Cursor) => {
      const part = segsRef.current[c.seg]?.parts[c.part];
      if (!part) {
        setStatus("ended");
        return;
      }
      const text = chunkText(part.text)[c.chunk];
      if (text === undefined) return advance(c); // empty text: nothing to say
      cursor.current = c;
      setSeg(c.seg);
      const mine = token.current;
      clearWatchdog();
      watchdog.current = window.setTimeout(() => {
        if (mine !== token.current) return;
        token.current += 1;
        provider.cancel();
        setError(NO_START);
        setStatus("error");
      }, START_TIMEOUT_MS);
      provider.speak(
        text,
        { lang: BCP47[part.lang], voiceId: pickVoice(voices.current, part.lang)?.id, rate: rateRef.current },
        {
          onStart: () => {
            if (mine === token.current) clearWatchdog();
          },
          onEnd: () => {
            if (mine !== token.current) return;
            clearWatchdog();
            advance(c);
          },
          onError: (message) => {
            if (mine !== token.current) return;
            clearWatchdog();
            setError(message);
            setStatus("error");
          },
        },
      );
    },
    [provider, advance, clearWatchdog],
  );
  speakRef.current = speakAt;

  const play = useCallback(async () => {
    if (statusRef.current === "paused") {
      provider.resume();
      setStatus("playing");
      return;
    }
    setError(null);
    setMissing([]);
    setStatus("loading");
    voices.current = await provider.getVoices();
    const absent = missingVoices(segsRef.current, voices.current);
    if (absent.length > 0) {
      setMissing(absent);
      setStatus("idle");
      return;
    }
    token.current += 1;
    setStatus("playing");
    speakRef.current({ seg: 0, part: 0, chunk: 0 });
  }, [provider]);

  const pause = useCallback(() => {
    clearWatchdog();
    provider.pause();
    setStatus("paused");
  }, [provider, clearWatchdog]);

  const jump = useCallback(
    (target: Cursor) => {
      token.current += 1;
      provider.cancel();
      provider.resume(); // a cancel while paused can leave some engines paused
      setStatus("playing");
      speakRef.current(target);
    },
    [provider],
  );

  const skipNext = useCallback(() => {
    const segs = segsRef.current;
    const next = segs.findIndex((s, i) => i > cursor.current.seg && s.kind === "story");
    if (next !== -1) return jump({ seg: next, part: 0, chunk: 0 });
    const outro = segs.length - 1;
    if (cursor.current.seg < outro) return jump({ seg: outro, part: 0, chunk: 0 });
    token.current += 1;
    provider.cancel();
    setStatus("ended");
  }, [jump, provider]);

  const skipPrev = useCallback(() => {
    const segs = segsRef.current;
    const c = cursor.current;
    const inside = c.part > 0 || c.chunk > 0;
    if (inside && segs[c.seg].kind === "story") return jump({ seg: c.seg, part: 0, chunk: 0 }); // first: back to the start of this story
    let prev = -1;
    for (let i = c.seg - 1; i >= 0; i--) if (segs[i].kind === "story") { prev = i; break; }
    jump({ seg: prev === -1 ? 0 : prev, part: 0, chunk: 0 });
  }, [jump]);

  const setRate = useCallback(
    (r: number) => {
      rateRef.current = r;
      setRateState(r);
      try {
        localStorage.setItem(RATE_KEY, String(r));
      } catch {
        /* a remembered speed is a convenience only */
      }
      if (statusRef.current === "playing") {
        token.current += 1;
        provider.cancel();
        speakRef.current(cursor.current); // a new rate only applies to new speech, so re-speak this piece
      }
    },
    [provider],
  );

  const stop = useCallback(() => {
    clearWatchdog();
    token.current += 1;
    provider.cancel();
    cursor.current = { seg: 0, part: 0, chunk: 0 };
    setSeg(0);
    setStatus("idle");
    setError(null);
    setMissing([]);
  }, [provider, clearWatchdog]);

  useEffect(
    () => () => {
      clearWatchdog();
      token.current += 1;
      provider.cancel(); // leaving the page must never leave the device talking
    },
    [provider, clearWatchdog],
  );

  const current = segments[seg];
  return {
    status, rate, error, missing, current,
    storyNumber: current?.storyNumber ?? null,
    progress: segments.length > 1 ? seg / (segments.length - 1) : 0,
    play, pause, skipNext, skipPrev, setRate, stop,
  };
}
