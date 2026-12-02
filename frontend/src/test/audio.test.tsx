import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BrowserSpeechProvider, SpeakHandlers, SpeakOptions, SpeechProvider, VoiceInfo } from "../audio/provider";
import { buildScript, chunkText, estimateMinutes, missingVoices, pickVoice, scriptLanguage } from "../audio/script";
import { START_TIMEOUT_MS } from "../audio/useAudioEdition";
import { AudioPlayer } from "../components/AudioPlayer";
import type { Edition } from "../types";
import { makeEdition, renderWithProviders } from "./utils";

interface Spoken {
  text: string;
  opts: SpeakOptions;
}

/** A controllable speech engine: nothing is spoken until the test says an utterance has finished. */
class FakeProvider implements SpeechProvider {
  readonly id = "fake";
  supported = true;
  voices: VoiceInfo[] = [{ id: "en1", name: "English", lang: "en-US", local: true }];
  spoken: Spoken[] = [];
  handlers: SpeakHandlers | null = null;
  calls: string[] = [];
  isSupported() { return this.supported; }
  async getVoices() { return this.voices; }
  silent = false; // a dead engine: accepts speech but never starts
  speak(text: string, opts: SpeakOptions, handlers: SpeakHandlers) {
    this.spoken.push({ text, opts });
    this.handlers = handlers;
    if (!this.silent) handlers.onStart?.();
  }
  pause() { this.calls.push("pause"); }
  resume() { this.calls.push("resume"); }
  cancel() { this.calls.push("cancel"); this.handlers = null; }
  finish() { const h = this.handlers; this.handlers = null; act(() => h?.onEnd()); }
  fail(message: string) { const h = this.handlers; act(() => h?.onError(message)); }
  texts() { return this.spoken.map((s) => s.text); }
  last() { return this.spoken[this.spoken.length - 1]; }
}

const voice = (lang: string, local = true): VoiceInfo => ({ id: `${lang}-${local}`, name: lang, lang, local });
const tamil = (): Edition => {
  const ed = makeEdition();
  ed.language = "ta";
  ed.translation_status = "ok";
  for (const sec of ed.sections) for (const st of sec.stories) { st.summary = `தமிழ் சுருக்கம் ${st.article.id}.`; st.summary_language = "ta"; st.translated_by = "sample"; }
  return ed;
};

beforeEach(() => {
  try { localStorage.clear(); } catch { /* ignore */ }
});

// ------------------------------------------------------------------ script

describe("script", () => {
  it("is finite and in paper order: intro, each story, outro", () => {
    const segs = buildScript(makeEdition());
    expect(segs.map((s) => s.kind)).toEqual(["intro", "story", "story", "story", "story", "story", "outro"]);
    expect(segs[0].parts[0].text).toBe("Your daily edition. Thursday, October 1. 5 stories.");
    expect(segs.at(-1)!.parts[0].text).toMatch(/end of today's edition/);
    expect(segs.filter((s) => s.storyNumber).map((s) => s.storyNumber)).toEqual([1, 2, 3, 4, 5]);
  });

  it("announces each section before its first story, then headline, source and summary", () => {
    const [, main, interests] = buildScript(makeEdition());
    expect(main.parts.map((p) => p.text)).toEqual(["The main story.", "Lumen Labs opens Atlas-2 registration", "From Harbor Wire.", "Summary of Lumen Labs opens Atlas-2 registration."]);
    expect(interests.parts[0].text).toBe("Your interests.");
  });

  it("does not announce a section twice", () => {
    const ed = makeEdition();
    ed.sections[1].stories.push({ ...ed.sections[1].stories[0], id: "extra", article: { ...ed.sections[1].stories[0].article, id: "extra", title: "Another interest" } });
    const interests = buildScript(ed).filter((s) => s.kind === "story" && s.parts[0].text === "Your interests.");
    expect(interests).toHaveLength(1);
  });

  it("reads headlines in the publisher's English and each summary in the language it is written in", () => {
    const [, main] = buildScript(tamil());
    const langs = main.parts.map((p) => p.lang);
    expect(langs).toEqual(["ta", "en", "ta", "ta"]); // section, headline, source, summary
    expect(main.parts[0].text).toBe("முக்கியச் செய்தி.");
    expect(main.parts[2].text).toBe("ஆதாரம்: Harbor Wire.");
  });

  it("speaks English throughout when the translation was unavailable, and handles partial translation", () => {
    const ed = tamil();
    ed.translation_status = "unavailable";
    expect(scriptLanguage(ed)).toBe("en");
    expect(buildScript(ed)[0].parts[0].text).toMatch(/^Your daily edition/);
    ed.translation_status = "partial";
    ed.sections[1].stories[0].summary_language = "en";
    ed.sections[1].stories[0].summary = "English fallback summary.";
    const interests = buildScript(ed)[2];
    expect(interests.parts.at(-1)).toEqual({ text: "English fallback summary.", lang: "en" });
  });

  it("skips a missing summary rather than saying 'null'", () => {
    const ed = makeEdition();
    ed.sections[0].stories[0].summary = null;
    expect(buildScript(ed)[1].parts.map((p) => p.text)).toHaveLength(3);
  });

  it("estimates listening time", () => {
    expect(estimateMinutes(buildScript(makeEdition()))).toBe(1);
    const long = makeEdition();
    long.sections[0].stories[0].summary = "word ".repeat(600);
    expect(estimateMinutes(buildScript(long))).toBe(5);
  });
});

describe("chunking", () => {
  it("keeps short text whole and splits at sentence ends under the limit", () => {
    expect(chunkText("One short sentence.")).toEqual(["One short sentence."]);
    const out = chunkText("A".repeat(100) + ". " + "B".repeat(100) + ". " + "C".repeat(50) + ".", 180);
    expect(out.length).toBe(2);
    expect(out.every((c) => c.length <= 180)).toBe(true);
    expect(out.join(" ")).toBe("A".repeat(100) + ". " + "B".repeat(100) + ". " + "C".repeat(50) + ".");
  });
  it("splits a single over-long sentence by words and never loses text", () => {
    const words = Array.from({ length: 80 }, (_, i) => `word${i}`).join(" ");
    const out = chunkText(words, 60);
    expect(out.every((c) => c.length <= 60)).toBe(true);
    expect(out.join(" ")).toBe(words);
  });
  it("understands the Hindi sentence mark and ignores empty text", () => {
    expect(chunkText("यह पहला वाक्य है। यह दूसरा वाक्य है।", 25)).toEqual(["यह पहला वाक्य है।", "यह दूसरा वाक्य है।"]);
    expect(chunkText("   ")).toEqual([]);
  });
});

describe("voices", () => {
  it("prefers an exact-locale on-device voice and accepts underscores", () => {
    const picked = pickVoice([voice("ta-LK", false), voice("ta_IN", false), voice("ta-IN", true)], "ta");
    expect(picked).toMatchObject({ lang: "ta-IN", local: true });
    expect(pickVoice([voice("ta_IN")], "ta")).toBeTruthy();
  });
  it("returns null when the device has none", () => {
    expect(pickVoice([voice("en-US")], "hi")).toBeNull();
    expect(pickVoice([], "ta")).toBeNull();
  });
  it("reports only Tamil/Hindi voices as missing, never English", () => {
    expect(missingVoices(buildScript(tamil()), [voice("en-US")])).toEqual(["ta"]);
    expect(missingVoices(buildScript(tamil()), [voice("en-US"), voice("ta-IN")])).toEqual([]);
    expect(missingVoices(buildScript(makeEdition()), [])).toEqual([]);
  });
});

// ------------------------------------------------------------------ player

async function startPlaying(fake: FakeProvider, ed: Edition = makeEdition(), loadEnglish?: () => Promise<Edition>) {
  renderWithProviders(<AudioPlayer edition={ed} provider={fake} loadEnglish={loadEnglish} />);
  await userEvent.click(screen.getByRole("button", { name: /listen to today's edition/i }));
  await waitFor(() => expect(fake.spoken.length).toBeGreaterThan(0));
}

describe("player", () => {
  it("never starts by itself, and shows length and story count", () => {
    const fake = new FakeProvider();
    renderWithProviders(<AudioPlayer edition={makeEdition()} provider={fake} />);
    expect(fake.spoken).toHaveLength(0);
    expect(screen.getByText(/About 1 minute · 5 stories/)).toBeInTheDocument();
  });

  it("reads the edition aloud in order, one piece at a time", async () => {
    const fake = new FakeProvider();
    await startPlaying(fake);
    expect(fake.texts()).toEqual(["Your daily edition. Thursday, October 1. 5 stories."]);
    expect(fake.last().opts).toMatchObject({ lang: "en-US", rate: 1 });
    for (let i = 0; i < 4; i++) { fake.finish(); await waitFor(() => expect(fake.spoken.length).toBe(i + 2)); }
    expect(fake.texts().slice(1)).toEqual(["The main story.", "Lumen Labs opens Atlas-2 registration", "From Harbor Wire.", "Summary of Lumen Labs opens Atlas-2 registration."]);
    expect(await screen.findByTestId("audio-now")).toHaveTextContent("Lumen Labs opens Atlas-2 registration");
    expect(screen.getByText("Story 1 of 5")).toBeInTheDocument();
  });

  it("pauses and resumes without restarting", async () => {
    const fake = new FakeProvider();
    await startPlaying(fake);
    await userEvent.click(screen.getByRole("button", { name: "Pause" }));
    expect(fake.calls).toContain("pause");
    const before = fake.spoken.length;
    await userEvent.click(screen.getByRole("button", { name: "Play" }));
    expect(fake.calls).toContain("resume");
    expect(fake.spoken.length).toBe(before); // resumed in place, not re-spoken
    expect(screen.getByRole("button", { name: "Pause" })).toBeInTheDocument();
  });

  it("skips to the next story and back to the previous one", async () => {
    const fake = new FakeProvider();
    await startPlaying(fake);
    await userEvent.click(screen.getByRole("button", { name: "Skip story" }));
    await waitFor(() => expect(fake.last().text).toBe("The main story."));
    expect(fake.calls).toContain("cancel");
    await userEvent.click(screen.getByRole("button", { name: "Skip story" }));
    await waitFor(() => expect(fake.last().text).toBe("Your interests."));
    expect(screen.getByText("Story 2 of 5")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Previous story" }));
    await waitFor(() => expect(fake.last().text).toBe("The main story."));
    expect(screen.getByText("Story 1 of 5")).toBeInTheDocument();
  });

  it("'previous' first restarts the current story, then goes back one", async () => {
    const fake = new FakeProvider();
    await startPlaying(fake);
    await userEvent.click(screen.getByRole("button", { name: "Skip story" })); // story 1
    await userEvent.click(screen.getByRole("button", { name: "Skip story" })); // story 2, speaking its section line
    await waitFor(() => expect(fake.last().text).toBe("Your interests."));
    fake.finish(); // now inside story 2 (its headline)
    await waitFor(() => expect(fake.last().text).toBe("Open-source model matches rivals"));
    await userEvent.click(screen.getByRole("button", { name: "Previous story" }));
    await waitFor(() => expect(fake.last().text).toBe("Your interests.")); // restarted the same story
    expect(screen.getByText("Story 2 of 5")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Previous story" })); // at the very start of story 2: go back
    await waitFor(() => expect(fake.last().text).toBe("The main story."));
    expect(screen.getByText("Story 1 of 5")).toBeInTheDocument();
  });

  it("changes speed, re-speaks the current piece at the new rate, and remembers the choice", async () => {
    const fake = new FakeProvider();
    await startPlaying(fake);
    const count = fake.spoken.length;
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Speed" }), "1.5");
    await waitFor(() => expect(fake.spoken.length).toBe(count + 1));
    expect(fake.last().opts.rate).toBe(1.5);
    expect(fake.last().text).toBe(fake.spoken[count - 1].text); // same piece, new speed
    expect(localStorage.getItem("n4m-audio-rate")).toBe("1.5");
  });

  it("starts at the remembered speed", async () => {
    localStorage.setItem("n4m-audio-rate", "2");
    const fake = new FakeProvider();
    await startPlaying(fake);
    expect(fake.last().opts.rate).toBe(2);
  });

  it("shows progress through the edition", async () => {
    const fake = new FakeProvider();
    await startPlaying(fake);
    const bar = screen.getByRole("progressbar", { name: /listening progress/i });
    expect(bar).toHaveAttribute("aria-valuenow", "0");
    await userEvent.click(screen.getByRole("button", { name: "Skip story" }));
    await userEvent.click(screen.getByRole("button", { name: "Skip story" }));
    await waitFor(() => expect(Number(bar.getAttribute("aria-valuenow"))).toBeGreaterThan(20));
  });

  it("stops and returns to the listen button when closed", async () => {
    const fake = new FakeProvider();
    await startPlaying(fake);
    await userEvent.click(screen.getByRole("button", { name: "Close player" }));
    expect(fake.calls).toContain("cancel");
    expect(screen.queryByTestId("audio-bar")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /listen to today's edition/i })).toBeInTheDocument();
  });

  it("ends with the edition: finite, with a way to listen again", async () => {
    const fake = new FakeProvider();
    await startPlaying(fake);
    for (let guard = 0; guard < 60 && !screen.queryByText(/end of the edition/i); guard++) {
      const n = fake.spoken.length;
      fake.finish();
      await waitFor(() => expect(fake.spoken.length > n || screen.queryByText(/end of the edition/i)).toBeTruthy());
    }
    expect(await screen.findByText("That's the end of the edition.")).toBeInTheDocument();
    expect(fake.texts().at(-1)).toMatch(/end of today's edition/);
    const total = fake.spoken.length;
    await userEvent.click(screen.getByRole("button", { name: /listen again/i }));
    await waitFor(() => expect(fake.spoken.length).toBe(total + 1));
    expect(fake.last().text).toMatch(/^Your daily edition/);
  });

  it("skipping past the last story reads the closing line, then ends", async () => {
    const fake = new FakeProvider();
    await startPlaying(fake);
    for (let i = 0; i < 5; i++) await userEvent.click(screen.getByRole("button", { name: "Skip story" }));
    await userEvent.click(screen.getByRole("button", { name: "Skip story" }));
    await waitFor(() => expect(fake.last().text).toMatch(/end of today's edition/));
    await userEvent.click(screen.getByRole("button", { name: "Skip story" }));
    expect(await screen.findByText("That's the end of the edition.")).toBeInTheDocument();
  });

  it("reports an engine error plainly and can retry", async () => {
    const fake = new FakeProvider();
    await startPlaying(fake);
    fake.fail("synthesis-failed");
    const box = await screen.findByTestId("audio-error");
    expect(box).toHaveTextContent("Audio stopped (synthesis-failed)");
    await userEvent.click(within(box).getByRole("button", { name: /try again/i }));
    await waitFor(() => expect(fake.spoken.length).toBe(2));
    expect(screen.queryByTestId("audio-error")).not.toBeInTheDocument();
  });

  it("ignores speech that was cancelled by a skip", async () => {
    const fake = new FakeProvider();
    await startPlaying(fake);
    const stale = fake.handlers!;
    await userEvent.click(screen.getByRole("button", { name: "Skip story" }));
    await waitFor(() => expect(fake.last().text).toBe("The main story."));
    const count = fake.spoken.length;
    act(() => stale.onEnd()); // the old utterance 'ends' late
    act(() => stale.onError("interrupted"));
    expect(fake.spoken.length).toBe(count);
    expect(screen.queryByTestId("audio-error")).not.toBeInTheDocument();
  });

  it("stops talking when you leave the page", async () => {
    const fake = new FakeProvider();
    const { unmount } = renderWithProviders(<AudioPlayer edition={makeEdition()} provider={fake} />);
    await userEvent.click(screen.getByRole("button", { name: /listen/i }));
    await waitFor(() => expect(fake.spoken.length).toBe(1));
    fake.calls.length = 0;
    unmount(); // navigating away
    expect(fake.calls).toContain("cancel"); // the device must never keep talking
    const spokenBefore = fake.spoken.length;
    expect(fake.handlers).toBeNull(); // and nothing can continue the script afterwards
    expect(fake.spoken.length).toBe(spokenBefore);
  });

  it("stops when a different edition is shown (new length, language or reprint)", async () => {
    const fake = new FakeProvider();
    const { rerender } = renderWithProviders(<AudioPlayer edition={makeEdition(10)} provider={fake} />);
    await userEvent.click(screen.getByRole("button", { name: /listen/i }));
    await waitFor(() => expect(screen.getByTestId("audio-bar")).toBeInTheDocument());
    const next = makeEdition(5);
    next.version = 2;
    rerender(<AudioPlayer edition={next} provider={fake} />);
    await waitFor(() => expect(screen.queryByTestId("audio-bar")).not.toBeInTheDocument());
    expect(fake.calls).toContain("cancel");
  });
});

describe("an engine that never starts", () => {
  it("stops with a plain message instead of hanging silently (seen with no voices installed)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const fake = new FakeProvider();
      fake.silent = true;
      renderWithProviders(<AudioPlayer edition={makeEdition()} provider={fake} />);
      await userEvent.click(screen.getByRole("button", { name: /listen/i }));
      await waitFor(() => expect(fake.spoken).toHaveLength(1));
      await act(async () => { await vi.advanceTimersByTimeAsync(START_TIMEOUT_MS + 100); });
      const box = await screen.findByTestId("audio-error");
      expect(box).toHaveTextContent(/did not start/);
      expect(box).toHaveTextContent(/no voices installed/);
      expect(fake.calls).toContain("cancel");
      expect(screen.queryByTestId("audio-bar")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not trip the watchdog when speech starts normally, however long a piece takes", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const fake = new FakeProvider();
      renderWithProviders(<AudioPlayer edition={makeEdition()} provider={fake} />);
      await userEvent.click(screen.getByRole("button", { name: /listen/i }));
      await waitFor(() => expect(fake.spoken).toHaveLength(1));
      await act(async () => { await vi.advanceTimersByTimeAsync(START_TIMEOUT_MS * 3); }); // a long piece is still being spoken
      expect(screen.queryByTestId("audio-error")).not.toBeInTheDocument();
      expect(screen.getByTestId("audio-bar")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not time out while paused", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const fake = new FakeProvider();
      fake.silent = true;
      renderWithProviders(<AudioPlayer edition={makeEdition()} provider={fake} />);
      await userEvent.click(screen.getByRole("button", { name: /listen/i }));
      await waitFor(() => expect(fake.spoken).toHaveLength(1));
      await userEvent.click(screen.getByRole("button", { name: "Pause" }));
      await act(async () => { await vi.advanceTimersByTimeAsync(START_TIMEOUT_MS * 2); });
      expect(screen.queryByTestId("audio-error")).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("devices without the right voice", () => {
  it("says so plainly when speech is not supported at all", () => {
    const fake = new FakeProvider();
    fake.supported = false;
    renderWithProviders(<AudioPlayer edition={makeEdition()} provider={fake} />);
    expect(screen.getByText(/Audio isn't supported in this browser/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /listen/i })).not.toBeInTheDocument();
  });

  it("offers English when the device has no Tamil voice, then reads the English edition", async () => {
    const fake = new FakeProvider(); // English voice only
    const loadEnglish = vi.fn().mockResolvedValue(makeEdition());
    renderWithProviders(<AudioPlayer edition={tamil()} provider={fake} loadEnglish={loadEnglish} />);
    await userEvent.click(screen.getByRole("button", { name: /listen/i }));
    const box = await screen.findByTestId("voice-missing");
    expect(box).toHaveTextContent("This device has no Tamil voice");
    expect(fake.spoken).toHaveLength(0); // nothing is read in the wrong voice
    await userEvent.click(within(box).getByRole("button", { name: /read it in english instead/i }));
    await waitFor(() => expect(fake.spoken.length).toBe(1));
    expect(loadEnglish).toHaveBeenCalledTimes(1);
    expect(fake.last()).toMatchObject({ text: expect.stringMatching(/^Your daily edition/), opts: expect.objectContaining({ lang: "en-US" }) });
    expect(screen.queryByTestId("voice-missing")).not.toBeInTheDocument();
  });

  it("can be dismissed, and copes with the English copy failing to load", async () => {
    const fake = new FakeProvider();
    const loadEnglish = vi.fn().mockRejectedValue(new Error("down"));
    renderWithProviders(<AudioPlayer edition={tamil()} provider={fake} loadEnglish={loadEnglish} />);
    await userEvent.click(screen.getByRole("button", { name: /listen/i }));
    await userEvent.click(await screen.findByRole("button", { name: /read it in english instead/i }));
    expect(await screen.findByText(/couldn't load the English version/i)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /not now/i }));
    expect(screen.queryByTestId("voice-missing")).not.toBeInTheDocument();
    expect(fake.spoken).toHaveLength(0);
  });

  it("reads in Tamil with the right voices when the device has one", async () => {
    const fake = new FakeProvider();
    fake.voices = [voice("en-US"), voice("ta-IN")];
    await startPlaying(fake, tamil());
    expect(fake.last()).toMatchObject({ opts: expect.objectContaining({ lang: "ta-IN", voiceId: "ta-IN-true" }) });
    fake.finish(); // section
    fake.finish(); // headline: English text keeps an English voice
    await waitFor(() => expect(fake.spoken.length).toBe(3));
    expect(fake.last().opts).toMatchObject({ lang: "en-US" });
    expect(fake.last().text).toBe("Lumen Labs opens Atlas-2 registration");
  });
});

// ------------------------------------------------------------------ the real browser provider

describe("BrowserSpeechProvider", () => {
  class Utterance {
    text: string; lang = ""; rate = 1; voice: unknown = null;
    onend: (() => void) | null = null; onerror: ((e: { error: string }) => void) | null = null;
    constructor(text: string) { this.text = text; }
  }
  const synth = () => {
    const listeners: Record<string, () => void> = {};
    const s = {
      voices: [] as { voiceURI: string; name: string; lang: string; localService: boolean }[],
      spoken: [] as Utterance[], cancel: vi.fn(), pause: vi.fn(), resume: vi.fn(),
      getVoices() { return this.voices; },
      speak(u: Utterance) { this.spoken.push(u); },
      addEventListener: (n: string, f: () => void) => { listeners[n] = f; },
      removeEventListener: vi.fn(),
      fire: (n: string) => listeners[n]?.(),
    };
    return s;
  };
  const install = (s: ReturnType<typeof synth> | undefined) => {
    vi.stubGlobal("SpeechSynthesisUtterance", Utterance);
    Object.defineProperty(window, "speechSynthesis", { value: s, configurable: true, writable: true });
  };

  it("speaks with the chosen language, voice and rate, and reports the end", () => {
    const s = synth();
    s.voices = [{ voiceURI: "ta1", name: "Valluvar", lang: "ta_IN", localService: true }];
    install(s);
    const p = new BrowserSpeechProvider();
    const onEnd = vi.fn();
    p.speak("வணக்கம்", { lang: "ta-IN", voiceId: "ta1", rate: 1.25 }, { onEnd, onError: vi.fn() });
    const u = s.spoken[0];
    expect(u).toMatchObject({ text: "வணக்கம்", lang: "ta-IN", rate: 1.25 });
    expect(u.voice).toMatchObject({ voiceURI: "ta1" });
    u.onend!();
    expect(onEnd).toHaveBeenCalled();
  });

  it("forwards the start event so the player can tell speech really began", () => {
    const s = synth();
    install(s);
    const onStart = vi.fn();
    new BrowserSpeechProvider().speak("a", { lang: "en-US", rate: 1 }, { onStart, onEnd: vi.fn(), onError: vi.fn() });
    (s.spoken[0] as unknown as { onstart: () => void }).onstart();
    expect(onStart).toHaveBeenCalled();
  });

  it("treats cancel/interrupt as normal and forwards real errors", () => {
    const s = synth();
    install(s);
    const p = new BrowserSpeechProvider();
    const onError = vi.fn();
    p.speak("a", { lang: "en-US", rate: 1 }, { onEnd: vi.fn(), onError });
    s.spoken[0].onerror!({ error: "canceled" });
    s.spoken[0].onerror!({ error: "interrupted" });
    expect(onError).not.toHaveBeenCalled();
    p.speak("b", { lang: "en-US", rate: 1 }, { onEnd: vi.fn(), onError });
    s.spoken[1].onerror!({ error: "synthesis-failed" });
    expect(onError).toHaveBeenCalledWith("synthesis-failed");
  });

  it("normalises voice info and waits for lazily-loaded voices", async () => {
    const s = synth();
    install(s);
    const p = new BrowserSpeechProvider();
    const pending = p.getVoices();
    s.voices = [{ voiceURI: "h1", name: "Hemant", lang: "hi_IN", localService: false }];
    s.fire("voiceschanged");
    expect(await pending).toEqual([{ id: "h1", name: "Hemant", lang: "hi-IN", local: false }]);
  });

  it("gives up waiting for voices after a moment and returns an empty list", async () => {
    vi.useFakeTimers();
    install(synth());
    const pending = new BrowserSpeechProvider().getVoices();
    await vi.advanceTimersByTimeAsync(2000);
    expect(await pending).toEqual([]);
    vi.useRealTimers();
  });

  it("controls the engine and never throws when speech is unsupported", () => {
    const s = synth();
    install(s);
    const p = new BrowserSpeechProvider();
    p.pause(); p.resume(); p.cancel();
    expect([s.pause, s.resume, s.cancel].every((f) => f.mock.calls.length === 1)).toBe(true);

    install(undefined);
    delete (window as unknown as Record<string, unknown>).speechSynthesis;
    const none = new BrowserSpeechProvider();
    const onError = vi.fn();
    expect(none.isSupported()).toBe(false);
    expect(() => { none.pause(); none.resume(); none.cancel(); }).not.toThrow();
    none.speak("x", { lang: "en-US", rate: 1 }, { onEnd: vi.fn(), onError });
    expect(onError).toHaveBeenCalled();
  });
});
