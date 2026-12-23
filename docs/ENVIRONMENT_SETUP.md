# Environment settings

Copy `backend/.env.example` to `backend/.env`. The platform settings (database, JWT, embeddings, answers, retention, guest mode) are documented inline in that file. The CareDesk settings are:

| Setting | Default | Meaning |
|---|---|---|
| `PRACTICE_TIMEZONE` | `Europe/London` | Slot times and the day/date wording |
| `RECEPTION_SESSION_MINUTES` | 30 | How long the receptionist remembers a conversation |
| `RECEPTION_MAX_MESSAGE_CHARS` | 1000 | Longest patient message |
| `RECEPTION_PER_MINUTE` | 30 | Messages per user per minute |
| `BOOKING_HORIZON_DAYS` | 14 | How far ahead patients can request appointments |
| `ESCALATION_RETENTION_DAYS` | 90 | Resolved escalations are deleted after this; open ones are kept |
| `LLM_PROVIDERS` | `[]` | Order to try: `["ollama"]`, `["openai_compatible"]`, or both. Empty means no model |
| `LLM_TIMEOUT_SECONDS`, `LLM_RETRIES`, `LLM_MAX_TOKENS` | 30, 1, 700 | Per call |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | `http://localhost:11434`, `qwen2.5:1.5b` | Local model |
| `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `OPENAI_MODEL` | empty | Any OpenAI-compatible server |
| `OPENAI_API_KEY_HEADER`, `OPENAI_API_VERSION` | `Authorization`, empty | For Azure: `api-key` and an API version |
| `INTENT_LLM_FALLBACK` | false | Ask the model only when the intent rules are unsure |
| `SAFETY_LLM_SECOND_OPINION` | false | Ask the model when the safety rules find nothing; it can only raise the level to emergency or self-harm |
| `ANSWER_PROVIDER` | `extractive` | `llm` uses the provider chain above for practice answers |
| `DEMO_PASSWORD` | empty | Password of the seeded fictional users; required by `seed` |

Keys are read as secrets, never returned by the API and never logged. Never commit `.env`.
