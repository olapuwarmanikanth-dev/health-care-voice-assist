import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { del, post } from "../api/client";
import type { Lang, ReceptionReply } from "../api/types";
import { useAuth } from "../auth/AuthContext";
import { listen, type Recognition, speak, stopSpeaking, sttSupported, ttsSupported, voicesFor } from "../reception/voice";

const UI: Record<Lang, Record<string, string>> = {
  en: {
    title: "Reception assistant",
    emergency: "Emergency? Call 999 now. Urgent but not an emergency? Call NHS 111.",
    intro: "Book, change or cancel an appointment, or ask about the practice. This assistant cannot give medical advice.",
    placeholder: "Type your message",
    send: "Send",
    speak: "Speak",
    listening: "Listening… (tap to stop)",
    readAloud: "Read replies aloud",
    consent: "I agree to use voice. My browser turns speech into text (Chrome and Edge use their maker's speech service). CareDesk does not receive or store audio.",
    noStt: "Voice input is not available in this browser. Please type instead.",
    noVoice: "No voice for this language is installed on this device, so replies are shown as text only.",
    delete: "Delete this conversation",
    deleted: "This conversation has been deleted.",
    sources: "Sources",
    language: "Language",
    you: "You",
    assistant: "Assistant",
  },
  hi: {
    title: "रिसेप्शन असिस्टेंट",
    emergency: "इमरजेंसी? अभी 999 पर कॉल करें। तुरंत मदद चाहिए पर इमरजेंसी नहीं? NHS 111 पर कॉल करें।",
    intro: "अपॉइंटमेंट बुक करें, बदलें या रद्द करें, या प्रैक्टिस के बारे में पूछें। यह असिस्टेंट मेडिकल सलाह नहीं दे सकता।",
    placeholder: "अपना संदेश लिखें",
    send: "भेजें",
    speak: "बोलें",
    listening: "सुन रहा हूँ… (रोकने के लिए दबाएँ)",
    readAloud: "जवाब पढ़कर सुनाएँ",
    consent: "मैं आवाज़ इस्तेमाल करने के लिए सहमत हूँ। मेरा ब्राउज़र आवाज़ को टेक्स्ट में बदलता है। CareDesk ऑडियो प्राप्त या सेव नहीं करता।",
    noStt: "इस ब्राउज़र में आवाज़ इनपुट उपलब्ध नहीं है। कृपया टाइप करें।",
    noVoice: "इस डिवाइस पर इस भाषा की आवाज़ इंस्टॉल नहीं है, इसलिए जवाब केवल टेक्स्ट में दिखेंगे।",
    delete: "यह बातचीत मिटाएँ",
    deleted: "यह बातचीत मिटा दी गई है।",
    sources: "स्रोत",
    language: "भाषा",
    you: "आप",
    assistant: "असिस्टेंट",
  },
  te: {
    title: "రిసెప్షన్ అసిస్టెంట్",
    emergency: "ఎమర్జెన్సీనా? వెంటనే 999 కి కాల్ చేయండి. అత్యవసరం కానీ ఎమర్జెన్సీ కాదా? NHS 111 కి కాల్ చేయండి.",
    intro: "అపాయింట్‌మెంట్ బుక్ చేయండి, మార్చండి లేదా రద్దు చేయండి, లేదా ప్రాక్టీస్ గురించి అడగండి. ఈ అసిస్టెంట్ వైద్య సలహా ఇవ్వలేదు.",
    placeholder: "మీ సందేశం రాయండి",
    send: "పంపండి",
    speak: "మాట్లాడండి",
    listening: "వింటున్నాను… (ఆపడానికి నొక్కండి)",
    readAloud: "సమాధానాలు చదివి వినిపించు",
    consent: "వాయిస్ వాడటానికి అంగీకరిస్తున్నాను. నా బ్రౌజర్ మాటను టెక్స్ట్‌గా మారుస్తుంది. CareDesk ఆడియోను స్వీకరించదు, సేవ్ చేయదు.",
    noStt: "ఈ బ్రౌజర్‌లో వాయిస్ ఇన్‌పుట్ అందుబాటులో లేదు. దయచేసి టైప్ చేయండి.",
    noVoice: "ఈ పరికరంలో ఈ భాషకు వాయిస్ ఇన్‌స్టాల్ కాలేదు, కాబట్టి సమాధానాలు టెక్స్ట్‌గా మాత్రమే కనిపిస్తాయి.",
    delete: "ఈ సంభాషణను తొలగించండి",
    deleted: "ఈ సంభాషణ తొలగించబడింది.",
    sources: "మూలాలు",
    language: "భాష",
    you: "మీరు",
    assistant: "అసిస్టెంట్",
  },
};

interface Turn {
  who: "patient" | "assistant";
  text: string;
  reply?: ReceptionReply;
}

export function ReceptionChatPage() {
  const { user } = useAuth();
  const [lang, setLang] = useState<Lang>("en");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [sessionId, setSessionId] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [consent, setConsent] = useState(false);
  const [readAloud, setReadAloud] = useState(false);
  const recognition = useRef<Recognition | null>(null);
  const [listening, setListening] = useState(false);
  const t = UI[lang];
  const endRef = useRef<HTMLDivElement>(null);

  // A block body on purpose: Chrome's scrollIntoView can return a Promise, and an effect must
  // return only a cleanup function or nothing.
  useEffect(() => {
    endRef.current?.scrollIntoView?.({ block: "end" });
  }, [turns]);
  useEffect(() => () => stopSpeaking(), []);

  async function send(message: string, channel: "text" | "voice" = "text") {
    const clean = message.trim();
    if (!clean || busy) return;
    stopSpeaking();
    setBusy(true);
    setError(null);
    setNotice(null);
    setTurns((prev) => [...prev, { who: "patient", text: clean }]);
    setText("");
    try {
      const reply = await post<ReceptionReply>("/api/v1/reception/message", {
        text: clean,
        language: lang,
        channel,
        ...(sessionId ? { session_id: sessionId } : {}),
      });
      setSessionId(reply.session_id);
      setTurns((prev) => [...prev, { who: "assistant", text: reply.text, reply }]);
      if (readAloud && !speak(reply.text, lang)) setNotice(t.noVoice);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function voice() {
    if (listening) {
      recognition.current?.abort();
      return;
    }
    stopSpeaking();
    setError(null);
    setListening(true);
    try {
      const heard = await listen(lang, (r) => (recognition.current = r));
      if (heard) await send(heard, "voice");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setListening(false);
      recognition.current = null;
    }
  }

  async function forget() {
    if (sessionId) await del(`/api/v1/reception/sessions/${sessionId}`);
    stopSpeaking();
    setSessionId(null);
    setTurns([]);
    setNotice(t.deleted);
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    void send(text);
  }

  const last = turns.length ? turns[turns.length - 1].reply : undefined;
  const voiceMissing = readAloud && ttsSupported() && voicesFor(lang).length === 0;

  return (
    <section className="page reception" lang={lang}>
      <p className="emergency-banner" role="alert">
        {t.emergency}
      </p>
      <div className="row-between">
        <h1>{t.title}</h1>
        <label className="inline">
          {t.language}{" "}
          <select value={lang} onChange={(e) => setLang(e.target.value as Lang)} aria-label={t.language}>
            <option value="en">English</option>
            <option value="hi">हिन्दी</option>
            <option value="te">తెలుగు</option>
          </select>
        </label>
      </div>
      <p className="muted">
        {t.intro} {user ? `(${user.workspace_name})` : ""}
      </p>

      <div className="chat-log" aria-live="polite">
        {turns.map((turn, i) => (
          <div key={i} className={`bubble bubble-${turn.who} ${turn.reply ? `kind-${turn.reply.kind}` : ""}`}>
            <span className="sr-only">{turn.who === "patient" ? t.you : t.assistant}: </span>
            <p className="bubble-text">{turn.text}</p>
            {turn.reply && turn.reply.citations.length > 0 && (
              <div className="bubble-sources">
                <strong>{t.sources}:</strong>{" "}
                {turn.reply.citations.map((c) =>
                  c.document_id && c.page_number ? (
                    <Link key={c.marker} className="cite" to={`/documents/${c.document_id}/pages/${c.page_number}`}>
                      [{c.marker}] {c.document_title}
                    </Link>
                  ) : (
                    <span key={c.marker} className="cite">
                      [{c.marker}] {c.document_title}
                    </span>
                  ),
                )}
              </div>
            )}
          </div>
        ))}
        <div ref={endRef} />
      </div>

      {last && last.choices.length > 0 && (
        <div className="choices" role="group" aria-label="Quick replies">
          {last.choices.map((c) => (
            <button key={c} type="button" className="btn" disabled={busy} onClick={() => void send(c)}>
              {c}
            </button>
          ))}
        </div>
      )}

      {error && (
        <p className="notice notice-warn" role="alert">
          {error}
        </p>
      )}
      {(notice || voiceMissing) && <p className="notice">{notice ?? t.noVoice}</p>}

      <form className="question-form" onSubmit={submit}>
        <label className="sr-only" htmlFor="reception-input">
          {t.placeholder}
        </label>
        <input
          id="reception-input"
          value={text}
          maxLength={1000}
          placeholder={t.placeholder}
          onChange={(e) => setText(e.target.value)}
          disabled={busy}
          autoComplete="off"
        />
        <button type="submit" className="btn btn-primary" disabled={busy || !text.trim()}>
          {t.send}
        </button>
      </form>

      <div className="voice-row">
        {sttSupported() ? (
          <>
            <label className="check">
              <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} /> {t.consent}
            </label>
            <button type="button" className="btn" disabled={!consent || busy} onClick={() => void voice()} aria-pressed={listening}>
              {listening ? t.listening : `🎤 ${t.speak}`}
            </button>
          </>
        ) : (
          <p className="muted small">{t.noStt}</p>
        )}
        {ttsSupported() && (
          <label className="check">
            <input type="checkbox" checked={readAloud} onChange={(e) => setReadAloud(e.target.checked)} /> {t.readAloud}
          </label>
        )}
        {sessionId && (
          <button type="button" className="btn btn-ghost" onClick={() => void forget()}>
            {t.delete}
          </button>
        )}
      </div>
    </section>
  );
}
