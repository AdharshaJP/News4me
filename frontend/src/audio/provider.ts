/**
 * Speech providers. The player only ever talks to this interface, so a server-side voice (cloud TTS that returns
 * audio) can be added later by implementing SpeechProvider, without touching the player, the script builder or the UI.
 * Today there is one implementation: the browser's built-in speech synthesis (free, private, works offline).
 */
export interface VoiceInfo {
  id: string;
  name: string;
  lang: string; // BCP-47, e.g. "ta-IN"
  local: boolean;
}

export interface SpeakOptions {
  lang: string; // BCP-47 tag to speak in
  voiceId?: string;
  rate: number; // 1 = normal
}

export interface SpeakHandlers {
  /** Speech actually began. Some browsers accept speak() with no voices installed and then never start. */
  onStart?: () => void;
  onEnd: () => void;
  onError: (message: string) => void;
}

export interface SpeechProvider {
  readonly id: string;
  isSupported(): boolean;
  /** Resolves once voices are known (some browsers load them lazily). May resolve with an empty list. */
  getVoices(): Promise<VoiceInfo[]>;
  speak(text: string, options: SpeakOptions, handlers: SpeakHandlers): void;
  pause(): void;
  resume(): void;
  cancel(): void;
}

const VOICE_WAIT_MS = 1500;

export class BrowserSpeechProvider implements SpeechProvider {
  readonly id = "browser";
  // Chrome can garbage-collect an utterance that is still speaking and then never fire "end"; keep references while it speaks.
  private live = new Set<SpeechSynthesisUtterance>();

  isSupported(): boolean {
    return typeof window !== "undefined" && "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined";
  }

  getVoices(): Promise<VoiceInfo[]> {
    if (!this.isSupported()) return Promise.resolve([]);
    const synth = window.speechSynthesis;
    const read = (): VoiceInfo[] => synth.getVoices().map((v) => ({ id: v.voiceURI, name: v.name, lang: v.lang.replace("_", "-"), local: v.localService }));
    if (synth.getVoices().length > 0) return Promise.resolve(read());
    return new Promise((resolve) => {
      const done = () => {
        synth.removeEventListener("voiceschanged", done);
        window.clearTimeout(timer);
        resolve(read());
      };
      const timer = window.setTimeout(done, VOICE_WAIT_MS);
      synth.addEventListener("voiceschanged", done);
    });
  }

  speak(text: string, options: SpeakOptions, handlers: SpeakHandlers): void {
    if (!this.isSupported()) {
      handlers.onError("speech is not supported in this browser");
      return;
    }
    const u = new SpeechSynthesisUtterance(text);
    u.lang = options.lang;
    u.rate = options.rate;
    if (options.voiceId) {
      const voice = window.speechSynthesis.getVoices().find((v) => v.voiceURI === options.voiceId);
      if (voice) u.voice = voice;
    }
    u.onstart = () => handlers.onStart?.();
    u.onend = () => {
      this.live.delete(u);
      handlers.onEnd();
    };
    u.onerror = (e) => {
      this.live.delete(u);
      // Cancelling (skip, speed change, stop) is not a failure.
      if (e.error === "canceled" || e.error === "interrupted") return;
      handlers.onError(e.error || "unknown error");
    };
    this.live.add(u);
    window.speechSynthesis.speak(u);
  }

  // Safe to call on browsers with no speech support: the player's cleanup runs everywhere, so these must never throw.
  pause(): void {
    if (!this.isSupported()) return;
    window.speechSynthesis.pause();
  }

  resume(): void {
    if (!this.isSupported()) return;
    window.speechSynthesis.resume();
  }

  cancel(): void {
    this.live.clear();
    if (!this.isSupported()) return;
    window.speechSynthesis.cancel();
  }
}
