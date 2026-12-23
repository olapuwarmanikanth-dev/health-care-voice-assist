# Project architecture

CareDesk adds a receptionist layer on top of the Enterprise RAG Knowledge Platform. The platform's pieces are reused unchanged:

- ingestion
- hybrid retrieval
- cited answers
- evaluation
- workspaces and roles
- audit
- retention

The original platform design is in [architecture.md](architecture.md).

## Components

| Layer | Module | Responsibility |
|---|---|---|
| API | `backend/app/api/reception.py` | Endpoints under `/api/v1/reception`. Role checks, rate limit, message length limit |
| Orchestrator | `app/reception/orchestrator.py` | `handle()` runs one patient message through the pipeline below and records one `ReceptionEvent` |
| Safety | `app/reception/safety.py` | Regex patterns per level and language, a word-pair net, fixed replies, "not now" handling |
| Intents | `app/reception/intents.py` | Weighted keywords plus fuzzy matching, a confidence score, entity extraction (dates, times, department, `APT-` references) |
| Memory | `app/reception/memory.py` | One session per patient. It expires after `RECEPTION_SESSION_MINUTES`; the patient can delete it |
| Appointments | `app/reception/appointments.py` | Free slots, request, reschedule, cancel, decide. Row lock plus a partial unique index |
| Handover | `app/reception/handover.py` | Escalations with priority, reason, summary and an `ESC-` reference |
| Knowledge | existing `app/answering`, `app/retrieval` | `ask()` with citations, plus the receptionist's coverage check |
| Models | `app/llm.py`, `app/answering/llm_answerer.py` | Ollama and OpenAI-compatible providers, fallback order, retries, usage records |
| Prompts | `app/reception/prompts.py`, `backend/prompts/` | Versioned prompts, static checks, regression cases, an activation gate |
| Evaluation | `app/reception/evaluate.py`, `eval/sets/` | Safety recall, precision and false alarms; intent accuracy; latency |
| Frontend | `frontend/src/pages/Reception*.tsx`, `AiAdminPage.tsx`, `reception/voice.ts` | Patient chat with voice, reception desk, AI admin |

## One message, step by step

1. **"Not now"**: if the last reply was an emergency reply and the patient says it is not happening now, the receptionist acknowledges it. The escalation stays open, with the follow-up added for staff.
2. **Safety rules**: emergency, self-harm, urgent or clinical advice. A match ends the turn with a fixed reply and, except for clinical advice, an escalation.
3. **Optional model second opinion** (`SAFETY_LLM_SECOND_OPINION`): runs only when the rules found nothing. Only an emergency or self-harm answer is acted on; anything else is ignored.
4. **Intent**: rules first. When confidence is below 0.5 and `INTENT_LLM_FALLBACK` is on, the model is asked; its answer must be one of the known intents.
5. **Flow**:
   - appointment slot filling;
   - practice information through RAG;
   - status lookup;
   - handover.
   After two clarifying questions that don't help, it hands over.
6. **Record**: a `ReceptionEvent` stores the channel, language, intent, confidence, safety level, outcome and latency. It never stores message text.

## Why the safety-critical parts are not prompts

- **Emergency, self-harm, urgent and booking replies are templates**, written once in 3 languages and reviewed. A model can't change them by mistake or under prompt injection.
- **A model is used only where a wrong answer is recoverable**: a second safety opinion that can only escalate, an intent guess that falls back to clarification, a cited answer that is checked against its passages, and a staff-facing summary marked "check before acting".

## Frontend routes

| Route | Who | Page |
|---|---|---|
| `/` | everyone signed in | Reception assistant (patient chat, voice, emergency banner) |
| `/ask` | everyone | Knowledge search (the original RAG page) |
| `/desk` | receptionist, manager | Reception desk |
| `/ai` | manager | AI prompts & safety |
| `/documents`, `/jobs`, `/evaluation`, `/feedback`, `/workspace`, `/usage` | as before | Platform pages |
