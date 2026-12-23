/**
 * Voice with the browser's own speech engines (free, nothing to install).
 *
 * Speech-to-text uses the Web Speech API. In Chrome and Edge the audio is sent to the
 * browser maker's speech service; CareDesk itself never receives or stores audio, only the
 * text. Text-to-speech uses the voices installed on the device. Support differs by browser
 * and language, so both are checked at run time and the page says what is missing.
 */
import type { Lang } from "../api/types";

export const SPEECH_LANG: Record<Lang, string> = { en: "en-GB", hi: "hi-IN", te: "te-IN" };

interface RecognitionResultEvent {
  results: ArrayLike<ArrayLike<{ transcript: string; confidence: number }>>;
}
export interface Recognition {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((e: RecognitionResultEvent) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  abort: () => void;
}
type RecognitionCtor = new () => Recognition;

function recognitionCtor(): RecognitionCtor | null {
  const w = globalThis as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export function sttSupported(): boolean {
  return recognitionCtor() !== null;
}

/** Listen once and resolve with the transcript ("" when nothing was heard). */
export function listen(lang: Lang, onStart: (r: Recognition) => void): Promise<string> {
  const Ctor = recognitionCtor();
  if (!Ctor) return Promise.reject(new Error("Speech input is not supported in this browser."));
  return new Promise((resolve, reject) => {
    const r = new Ctor();
    r.lang = SPEECH_LANG[lang];
    r.interimResults = false;
    r.maxAlternatives = 1;
    let text = "";
    r.onresult = (e) => {
      text = Array.from(e.results).map((alt) => alt[0]?.transcript ?? "").join(" ").trim();
    };
    r.onerror = (e) => reject(new Error(e.error === "not-allowed" ? "Microphone permission was refused." : `Speech input failed (${e.error}).`));
    r.onend = () => resolve(text);
    onStart(r);
    r.start();
  });
}

export function voicesFor(lang: Lang): SpeechSynthesisVoice[] {
  if (typeof speechSynthesis === "undefined") return [];
  const prefix = SPEECH_LANG[lang].slice(0, 2).toLowerCase();
  return speechSynthesis.getVoices().filter((v) => v.lang.toLowerCase().startsWith(prefix));
}

export function ttsSupported(): boolean {
  return typeof speechSynthesis !== "undefined" && typeof SpeechSynthesisUtterance !== "undefined";
}

export function speak(text: string, lang: Lang): boolean {
  if (!ttsSupported()) return false;
  const voice = voicesFor(lang)[0];
  if (!voice) return false;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.voice = voice;
  u.lang = voice.lang;
  speechSynthesis.speak(u);
  return true;
}

export function stopSpeaking(): void {
  if (ttsSupported()) speechSynthesis.cancel();
}
