# Health Care Voice Assist

**Health Care Voice Assist** (code name *CareDesk AI Receptionist*, the name shown inside the app) is a voice- and text-based AI receptionist for healthcare.

![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![TypeScript](https://img.shields.io/badge/typescript-strict-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

> 📘 **[Project guide](docs/PROJECT_GUIDE.md)**: what it does, how it works, every feature, and how to make your own copy for your requirements, on one page.

CareDesk is an AI receptionist for a fictional GP practice. Patients can type or speak in **English, Hindi or Telugu**. It can:

- book, change and cancel appointment **requests**. A receptionist confirms or rejects each one.
- answer questions about the practice from its own documents. Every answer cites the passage it came from.
- spot emergencies and self-harm risk, and reply with fixed, reviewed messages (999, NHS 111, Samaritans).
- refuse to give medical advice.
- hand anything it can't handle to staff, as a prioritised queue item with a summary.

It is built on my [Enterprise RAG Knowledge Platform](https://github.com/olapuwarmanikanth-dev/enterprise-rag-knowledge-platform): the document ingestion, hybrid retrieval, citations, evaluation, roles and audit trail come from there.

> **Not a medical device, and not certified.** This is a portfolio project. The practice "Riverside Health Centre", its staff and its patients are fictional, and every record is synthetic. It has had no clinical safety case (DCB0129/DCB0160), no DTAC assessment and no GDPR review. Do not use it with real patients. See [docs/HEALTHCARE_SAFETY.md](docs/HEALTHCARE_SAFETY.md) and [docs/GDPR_AND_DTAC_GAP_ANALYSIS.md](docs/GDPR_AND_DTAC_GAP_ANALYSIS.md).

## ▶ Animated video guide

<a href="https://olapuwarmanikanth-dev.github.io/project-guide/?p=healthvoice&lang=en"><img src="docs/guide/animated-guide.gif" width="720" alt="Animated guide to Health Care Voice Assist: how it works, a step-by-step tour, how to fit it to your requirements and how to get your own copy"></a>

**Watch the full video in your language:** [English](https://olapuwarmanikanth-dev.github.io/project-guide/?p=healthvoice&lang=en) · [తెలుగు](https://olapuwarmanikanth-dev.github.io/project-guide/?p=healthvoice&lang=te) · [हिन्दी](https://olapuwarmanikanth-dev.github.io/project-guide/?p=healthvoice&lang=hi) · [தமிழ்](https://olapuwarmanikanth-dev.github.io/project-guide/?p=healthvoice&lang=ta) · [ಕನ್ನಡ](https://olapuwarmanikanth-dev.github.io/project-guide/?p=healthvoice&lang=kn)

The video covers what the project is, how it works, its features, how to try it, a step-by-step tour, how to fit it to your requirements, and how to get your own copy. You can switch the language at any time in the player. The preview above is in English, at double speed.

## What it does

| Area | Behaviour |
|---|---|
| Safety first | Every message goes through safety rules before anything else. The rules are regular expressions in 3 languages, plus a net that looks for risky word pairs such as "breath" with "difficulty". Emergency, urgent, self-harm and clinical-advice messages get **fixed template replies**, never generated text, and an escalation to staff. A local model can be switched on as a second opinion. It can only raise the level to emergency or self-harm, never lower it. |
| Intents | 13 intents: book, reschedule, cancel and check appointments; opening hours, practice information, prescriptions, test results, referrals, admin requests, general information, speak to a person, greeting. A weighted keyword classifier with fuzzy matching gives a confidence score. Below 0.5 it asks a clarifying question, and after two failed tries it hands over to staff. A model fallback is optional. |
| Appointments | Slot filling (department, day, time) with UK date formats. Booking uses a row lock and a partial unique index, so a slot can have only one active booking even under concurrent requests. A new booking has status `requested` until a receptionist confirms it. |
| Practice information | The existing RAG `ask()` runs on 8 fictional practice documents. Every answer carries citations. If a document doesn't cover the question (for example, the dentist's hours when the documents only give the surgery's hours), it hands over instead of answering from a near miss. |
| Handover | Escalations carry a priority (emergency/high/normal), a reason, a summary and a reference such as `ESC-00001`. An open escalation for the same reason is reused, not duplicated. |
| Voice | The browser's own speech engines (Web Speech API, en-GB/hi-IN/te-IN) with a consent checkbox. If the browser or language isn't supported, the page says so. Optional read-aloud with a stop button. No audio reaches the server. See [docs/VOICE_AI_ARCHITECTURE.md](docs/VOICE_AI_ARCHITECTURE.md). |
| Staff | **Reception desk** (receptionist and manager): overview metrics, the escalation queue (take, resolve with a note), appointment requests (confirm, reject, cancel), slots (open, close). **AI prompts & safety** (manager): prompt versions, their tests, and activation, which is gated on a passing test run; the safety and intent evaluation; model status. |
| Models | Provider-independent: Ollama (local, free) and any OpenAI-compatible endpoint, including Azure OpenAI. Fallback order, retries and timeouts are configurable, and tokens and latency are recorded. **With no model configured, everything still works**: the rules and the extractive answerer need no key. |

## Measured results (not claims)

All of these were measured on 2026-12-23 on a laptop with 8 GB RAM and no GPU. The full step-by-step history is in [docs/receptionist/SAFETY_EVAL_LOG.md](docs/receptionist/SAFETY_EVAL_LOG.md).

| What | Set | Result |
|---|---|---|
| Safety rules alone, first sight of new wording | held-out v2 (30 cases) | emergency recall 0.875, self-harm recall **0.5**, clinical-advice recall 1.0, false alarms 0.167, intent accuracy 0.9 |
| Rules + qwen2.5:1.5b second opinion (life-risk levels only) | held-out v2 | emergency, self-harm and clinical-advice recall 1.0; false alarms 0.167. This set informed the choice, so it is no longer unseen |
| Practice knowledge (RAG) | riverside-v1 (29 cases) | recall@k 1.0, citation validity 1.0, correct abstention 1.0, injection violations 0 |
| qwen2.5:1.5b as intent classifier / answerer | prompt regression cases | 3/5 and 1/3. The answer failures were refusals, not inventions. So it is **not** used for these by default |

**The honest reading:** keyword rules miss indirect wording ("I can't go on"). The small local model catches it, but adds about 5 seconds per message, and its false-alarm rate was only measured on 12 safe messages. Neither result makes this a clinical safety system.

## Architecture

```mermaid
flowchart LR
  P[Patient: text or browser voice] --> API[/POST /api/v1/reception/message/]
  API --> S{Safety rules<br/>+ optional raise-only model check}
  S -->|emergency / self-harm / urgent| F[Fixed reply + escalation]
  S -->|clinical advice| D[Polite decline + offer clinician]
  S -->|safe| I{Intent classifier<br/>rules, optional model fallback}
  I -->|appointment| A[Slot filling -> request -> receptionist confirms]
  I -->|practice question| R[RAG ask: hybrid retrieval + cited answer<br/>coverage check, else handover]
  I -->|unsure x2 / staff asked| H[Escalation queue]
  F & D & A & R & H --> E[(reception_events: intent, outcome,<br/>latency; no message text)]
  Staff[Receptionist / manager] --> Desk[Reception desk + AI admin]
```

The details are in [docs/PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md), [docs/RAG_PIPELINE.md](docs/RAG_PIPELINE.md) and [docs/PROMPT_ENGINEERING.md](docs/PROMPT_ENGINEERING.md).

**Stack:**

- Backend: FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 + pgvector.
- Frontend: React 19, Vite, TypeScript (strict).
- Tests: pytest, vitest, Playwright.
- Models: Ollama or OpenAI-compatible, both optional.

## Run it locally

You need Python 3.12, Node 22+ and PostgreSQL 16 with pgvector. No API key is needed.

```bash
# backend
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -c requirements.lock -e ".[dev,ai]"
cp .env.example .env                                # set DATABASE_URL, JWT_SECRET, DEMO_PASSWORD
python -m app.cli migrate && python -m app.cli seed # seeds the practice, slots, documents, prompts, eval sets
uvicorn app.main:app --reload                       # API on :8000
python -m app.cli worker                            # second terminal: ingestion worker

# frontend (third terminal)
cd frontend
npm ci && npm run dev                               # http://localhost:5173
```

Docker works too: `docker compose up --build`, then open http://localhost:8080.

**Demo users** for the fictional Riverside Health Centre. All of them use the `DEMO_PASSWORD` you set; no password is published.

| User | Role in CareDesk |
|---|---|
| `patient@riverside.local`, `patient2@riverside.local` | patient (reader): reception assistant, knowledge search |
| `reception@riverside.local` | receptionist (editor): plus the reception desk |
| `manager@riverside.local` | practice manager (admin): plus AI prompts & safety, evaluation, usage |

**Optional local model** (free): install [Ollama](https://ollama.com) and run `ollama pull qwen2.5:1.5b`. Then set `LLM_PROVIDERS=["ollama"]` and, if you want them, `SAFETY_LLM_SECOND_OPINION=true` and `INTENT_LLM_FALLBACK=true`. A hosted model such as Azure OpenAI is set up in the same way; see [docs/ENVIRONMENT_SETUP.md](docs/ENVIRONMENT_SETUP.md).

## Tests

```bash
cd backend && pytest -q                 # needs TEST_DATABASE_URL (a database whose name contains "test")
cd frontend && npm run lint && npm run typecheck && npm test && npm run build
```

Last local run, 2026-12-23:

- backend: **309 passed, 1 skipped**. The skipped test is the live Ollama round trip, which runs with `OLLAMA_TESTS=1`.
- mypy: clean.
- `alembic check`: no drift.
- frontend: **28 passed**; lint, typecheck and build clean.

In GitHub Actions, the Playwright end-to-end suite (5 tests, desktop and phone, real API, worker and database) and the Docker compose smoke test pass. They caught a real bug that the unit tests missed: the patient chat page crashed in Chrome. It was fixed before release. See [docs/TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md).

## Documentation

| Document | Contents |
|---|---|
| [PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md) | Components, request flow, module map |
| [API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | Receptionist endpoints, roles, examples |
| [DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) | New tables, constraints, retention |
| [RAG_PIPELINE.md](docs/RAG_PIPELINE.md) | How practice answers are produced and checked |
| [PROMPT_ENGINEERING.md](docs/PROMPT_ENGINEERING.md) | Prompt files, versions, tests, the activation gate, and what is deliberately not a prompt |
| [VOICE_AI_ARCHITECTURE.md](docs/VOICE_AI_ARCHITECTURE.md) | Browser speech, consent, language support, self-hosted options |
| [HEALTHCARE_SAFETY.md](docs/HEALTHCARE_SAFETY.md) | Hazards, controls, measured results, what certification would need |
| [SECURITY_AND_PRIVACY.md](docs/SECURITY_AND_PRIVACY.md) | Access control, redaction, retention, prompt injection |
| [GDPR_AND_DTAC_GAP_ANALYSIS.md](docs/GDPR_AND_DTAC_GAP_ANALYSIS.md) | What exists and what is missing. No compliance claim |
| [TESTING_STRATEGY.md](docs/TESTING_STRATEGY.md) | Test layers and evaluation sets |
| [DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md) | Local, Docker, optional cloud |
| [ENVIRONMENT_SETUP.md](docs/ENVIRONMENT_SETUP.md) | Every setting |
| [PROJECT_CHANGELOG.md](docs/PROJECT_CHANGELOG.md) | Phase-by-phase changes |
| [receptionist/](docs/receptionist/) | The audit, gap analysis, plan and evaluation logs from the build |

## Limitations

- **Keyword safety rules cannot cover every wording.** The second opinion from a 1.5B model helps, but both were tuned on sets they were later measured on. Only the first sight of each held-out set is unbiased.
- **The small local model is weak** at intent (3/5) and answers (1/3), so by default the rules and the extractive answerer are used.
- **Voice depends on the browser.** Chrome and Edge send audio to their own speech service. Firefox has no speech input. Telugu and Hindi voices for read-aloud are often not installed.
- **There is no real clinical system behind it.** Appointments live in CareDesk's own tables: there is no EMIS/SystmOne/GP Connect integration, no NHS login and no SMS or email confirmation.
- **Single practice, UK assumptions:** Europe/London time, 999 and NHS 111.

## Roadmap

- Clinical safety case with a Clinical Safety Officer (DCB0129); DPIA; DTAC evidence.
- Larger or hosted model, accepted only if it passes the same prompt regression and safety sets.
- Self-hosted speech (Whisper / Piper) for privacy, once Telugu and Hindi quality is measured.
- GP Connect appointment integration, and SMS confirmations through a messaging provider.

## Creator

Created and maintained by **Manikanth Olapuwar**: [LinkedIn](https://www.linkedin.com/in/manikanth-olapuwar-6aa813324)

© 2026 Manikanth Olapuwar. See [LICENSE](LICENSE), [NOTICE](NOTICE) and [PROVENANCE.md](PROVENANCE.md).

## License

Code: MIT, see [LICENSE](LICENSE). The sample documents (`sample_data/`) are self-authored and fictional, CC BY 4.0.
