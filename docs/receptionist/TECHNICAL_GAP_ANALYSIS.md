# Technical gap analysis

| Requirement | Exists | Gap | Approach |
|---|---|---|---|
| Natural language understanding | Retrieval-based Q&A only | Intents, entities, spelling mistakes, clarification | Rule and keyword classifier with fuzzy matching (deterministic, tested). An optional LLM classifier is used only when the rules are unsure, and its output is checked against a schema. |
| Intent classification with confidence | No | Everything | `reception/intents.py`: 13 intents and a confidence score. Below the threshold it asks a clarification question; after two unclear turns it hands over to a human. |
| Conversation memory | Conversations and messages exist | Slots, summary, expiry, deletion | A session state table with JSON slots and an `expires_at` time. Patients can delete their own sessions; retention cleans up the rest. |
| LLM provider independence | Anthropic plus extractive | Ollama, OpenAI-compatible APIs, Azure, fallback, streaming | `reception/llm.py`: adapters behind one interface, with timeout, retry, a fallback order, and token and latency records. Azure OpenAI is supported through the OpenAI-compatible adapter. |
| RAG for healthcare | Full pipeline | Healthcare knowledge, receptionist tone | Reuse the pipeline with a synthetic GP practice knowledge pack (opening hours, appointments, prescriptions, test results, referrals, contact details). |
| Prompt management | System prompt in code | Files, versions, history, tests, activation gate | `prompts/*.md` files plus database tables for versions and test runs. A version can be activated only after its test suite passes. |
| Healthcare safety | Injection flagging only | Emergency, urgent, self-harm, medication, diagnosis | `reception/safety.py` runs before intent detection and before any model call. Emergency replies are fixed text (999 or NHS 111), so a model cannot change or delay them. |
| Appointments | No | Everything | Slots, requests and an approval flow. A row lock on the slot plus a partial unique index stop double booking. The assistant only says "booked" after the database commit succeeds. |
| Voice | No | STT, TTS, languages | Default: the browser's Web Speech API (free; in Chrome, speech recognition audio goes to Google, and the page says so). Optional local mode: faster-whisper (STT) and Piper (TTS). Language support is checked per engine, and any gap is reported. |
| Human handover | No | Queue, summary, priority | An escalations table, a receptionist queue, and a resolution status. |
| Dashboard and metrics | Usage page, evaluation page | Receptionist metrics | Database-backed metrics only. When there is no data the page shows "no data", never a placeholder number. |
| Security and privacy | Strong base | Patient-data handling | Mask personal data in logs, short retention, staff-only queues, no audio stored, and a written gap analysis for UK GDPR and DTAC. |

## Costs

Everything runs without paid services:

- The extractive answerer, or Ollama with `qwen2.5:1.5b`.
- Hash embeddings.
- Browser or local voice.

Paid options (Anthropic, Voyage, Azure OpenAI) are optional adapters. They need the user's own keys and are never used in tests or CI.
