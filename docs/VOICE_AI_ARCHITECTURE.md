# Voice architecture

## What is built

Voice runs **in the browser**, with no server-side audio:

| Step | Technology | Notes |
|---|---|---|
| Speech to text | Web Speech API (`SpeechRecognition` / `webkitSpeechRecognition`), language `en-GB`, `hi-IN` or `te-IN` | Chrome and Edge send the audio to their maker's speech service. CareDesk receives only the text |
| Consent | A checkbox that must be ticked before the microphone button works | The text says where the audio goes and that CareDesk stores none |
| Text to the receptionist | The same `POST /message` with `channel: "voice"` | The same safety rules apply. Metrics count voice separately |
| Text to speech | `speechSynthesis` with a voice installed on the device for the language | If there is no voice for the language, the page says replies are text-only |
| Interruption | Starting to speak, or sending a new message, stops read-aloud. The microphone button stops listening | |

The code is in `frontend/src/reception/voice.ts` and `ReceptionChatPage.tsx`. The tests use a fake recognition engine; they check the consent gate, the "not supported" message and that the transcript is sent with `channel: "voice"`.

## Support, honestly

- The page detects support at run time; nothing is assumed.
- Firefox has no speech recognition; the page shows "Voice input is not available in this browser".
- Telugu and Hindi recognition quality **was not measured** in this project.
- Telugu text-to-speech voices are often not installed on Windows; Hindi depends on the system.
- The safety rules have Hindi and Telugu patterns, but a spoken transcript may use spellings the rules don't cover. Typed and spoken messages go through the same checks, and this risk is listed in [HEALTHCARE_SAFETY.md](HEALTHCARE_SAFETY.md).

## Phone calls and self-hosted speech (not built)

- A phone line would need a telephony provider (for example SIP or a cloud voice API) and server-side speech. That is paid and out of scope here.
- Self-hosted options are Whisper (speech to text) and Piper (text to speech); they would keep audio on the practice's servers. Their quality for Telugu and Hindi **was not checked**: it must be measured before relying on them.
