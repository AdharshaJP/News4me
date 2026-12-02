import { Headphones, Pause, Play, SkipBack, SkipForward, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { BrowserSpeechProvider, SpeechProvider } from "../audio/provider";
import { buildScript, estimateMinutes, storyCount } from "../audio/script";
import { RATES, useAudioEdition } from "../audio/useAudioEdition";
import type { Edition } from "../types";
import { useT } from "../i18n";
import { languageName } from "../utils/language";
import { Notice } from "./common";

const defaultProvider = new BrowserSpeechProvider();

interface Props {
  edition: Edition;
  /** Fetch the same edition in English (used when the device has no voice for the reader's language). */
  loadEnglish?: () => Promise<Edition>;
  provider?: SpeechProvider;
}

/** "Listen to today's edition". Never starts by itself; stops when you leave the page. */
export function AudioPlayer({ edition, loadEnglish, provider = defaultProvider }: Props) {
  const t = useT();
  const [override, setOverride] = useState<Edition | null>(null);
  const [loadingEnglish, setLoadingEnglish] = useState(false);
  const [englishFailed, setEnglishFailed] = useState(false);
  const active = override ?? edition;
  const segments = useMemo(() => buildScript(active), [active]);
  const audio = useAudioEdition(segments, provider);
  const autoPlay = useRef(false);

  // A different edition (new reading time, language, day or reprint): stop and forget any English override.
  const key = `${edition.id}:${edition.version}:${edition.language}:${edition.translation_status}`;
  useEffect(() => {
    audio.stop();
    setOverride(null);
    setEnglishFailed(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  // After switching to the English copy, start reading it straight away (the reader just asked for it).
  useEffect(() => {
    if (override && autoPlay.current) {
      autoPlay.current = false;
      void audio.play();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [override]);

  if (!provider.isSupported()) {
    return (
      <div className="mx-auto max-w-xl">
        <Notice tone="info">{t("Audio isn't supported in this browser. You can still read the whole edition on screen.")}</Notice>
      </div>
    );
  }

  const minutes = estimateMinutes(segments);
  const total = storyCount(segments);
  const running = audio.status === "playing" || audio.status === "paused";
  const wanted = audio.missing[0];

  async function readInEnglish() {
    if (!loadEnglish) return;
    setLoadingEnglish(true);
    setEnglishFailed(false);
    try {
      const en = await loadEnglish();
      autoPlay.current = true;
      setOverride(en);
    } catch {
      setEnglishFailed(true);
    } finally {
      setLoadingEnglish(false);
    }
  }

  return (
    <div data-testid="audio-player">
      {!running && audio.status !== "ended" && (
        <div className="flex flex-col items-center gap-2">
          <button className="btn-ghost !py-2" onClick={() => void audio.play()} disabled={audio.status === "loading" || loadingEnglish}>
            <Headphones className="h-4 w-4" aria-hidden />
            {audio.status === "loading" || loadingEnglish ? t("Getting ready…") : t("Listen to today's edition")}
          </button>
          <p className="text-xs text-ink-mute">
            {t("About {n} {unit}", { n: minutes, unit: minutes === 1 ? t("minute") : t("minutes") })} · {total} {total === 1 ? t("story") : t("stories")}
            {override && ` · ${t("in English")}`}
          </p>
        </div>
      )}

      {audio.status === "ended" && (
        <div className="flex flex-col items-center gap-2" role="status">
          <p className="text-sm text-ink-soft">{t("That's the end of the edition.")}</p>
          <button className="text-xs underline underline-offset-4 hover:text-accent" onClick={() => void audio.play()}>
            {t("Listen again")}
          </button>
        </div>
      )}

      {wanted && (
        <div className="mx-auto mt-4 max-w-xl" data-testid="voice-missing">
          <Notice tone="warn">
            <p>
              {t("This device has no {name} voice, so it can't read this edition aloud in {name}.", { name: t(languageName(wanted)) })}
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-4">
              {loadEnglish && (
                <button className="font-medium underline underline-offset-4" onClick={() => void readInEnglish()} disabled={loadingEnglish}>
                  {t("Read it in English instead")}
                </button>
              )}
              <button className="underline underline-offset-4" onClick={audio.stop}>
                {t("Not now")}
              </button>
            </div>
            {englishFailed && <p className="mt-2">{t("We couldn't load the English version right now. Please try again.")}</p>}
          </Notice>
        </div>
      )}

      {audio.status === "error" && (
        <div className="mx-auto mt-4 max-w-xl" data-testid="audio-error">
          <Notice tone="error">
            {t("Audio stopped ({error}). Your browser's speech may be unavailable right now.", { error: audio.error ?? "" })}{" "}
            <button className="font-medium underline underline-offset-4" onClick={() => void audio.play()}>
              {t("Try again")}
            </button>
          </Notice>
        </div>
      )}

      {running && (
        <div role="region" aria-label={t("Audio player")} className="fixed inset-x-0 bottom-[3.6rem] z-30 border-t-2 border-ink bg-paper md:bottom-0" data-testid="audio-bar">
          <div className="mx-auto max-w-page px-4 py-3 sm:px-6">
            <p className="label">{audio.current?.kind === "story" ? t("Story {n} of {total}", { n: audio.storyNumber ?? 0, total }) : t("Now reading")}</p>
            <p className="truncate font-serif text-base font-bold" aria-live="polite" data-testid="audio-now">
              {audio.current?.label}
            </p>
            <div
              role="progressbar"
              aria-label={t("Listening progress")}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(audio.progress * 100)}
              className="my-2 h-1 bg-paper-edge"
            >
              <div className="h-full bg-accent transition-[width]" style={{ width: `${Math.round(audio.progress * 100)}%` }} />
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-1">
                <button className="p-2 hover:text-accent" aria-label={t("Previous story")} onClick={audio.skipPrev}>
                  <SkipBack className="h-5 w-5" />
                </button>
                {audio.status === "playing" ? (
                  <button className="btn !px-3 !py-2" aria-label={t("Pause")} onClick={audio.pause}>
                    <Pause className="h-5 w-5" />
                  </button>
                ) : (
                  <button className="btn !px-3 !py-2" aria-label={t("Play")} onClick={() => void audio.play()}>
                    <Play className="h-5 w-5" />
                  </button>
                )}
                <button className="p-2 hover:text-accent" aria-label={t("Skip story")} onClick={audio.skipNext}>
                  <SkipForward className="h-5 w-5" />
                </button>
              </div>
              <div className="flex items-center gap-3 text-sm">
                <label className="flex items-center gap-2">
                  <span className="label">{t("Speed")}</span>
                  <select aria-label={t("Speed")} className="border border-rule bg-surface px-2 py-1" value={audio.rate} onChange={(e) => audio.setRate(Number(e.target.value))}>
                    {RATES.map((r) => (
                      <option key={r} value={r}>
                        {r}×
                      </option>
                    ))}
                  </select>
                </label>
                <button className="p-2 hover:text-accent" aria-label={t("Close player")} onClick={audio.stop}>
                  <X className="h-5 w-5" />
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
