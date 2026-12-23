# Existing project audit (Phase 0)

CareDesk AI Receptionist starts from a copy of **Enterprise RAG Knowledge Platform** (commit `4c0d841`, history kept). That copy is the "existing chatbot". The original repository and its live demo are not changed.

Audit date: 2026-12-23. Every number below was measured on that commit.

## A. Name and purpose

Enterprise RAG Knowledge Platform ("Knowledge Assistant"). Staff ask questions about their organisation's documents. Every claim in an answer cites a document, version and page. When the passages do not support an answer, the assistant says "insufficient evidence" instead of guessing.

## B. Technologies

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, argon2 password hashing, PyJWT |
| Database | PostgreSQL 16 with pgvector (vectors, metadata and a job queue in one database) |
| Parsing | pypdf, python-docx, plain text, Markdown, CSV |
| Frontend | React 19, React Router 7, TypeScript 7, Vite 8, oxlint, Vitest, Playwright |
| Deploy | Docker images (backend, nginx frontend), `compose.yaml`, Render blueprint `render.yaml` |
| CI | GitHub Actions: ruff, mypy, pytest against Postgres, frontend lint, types, tests, build, gitleaks |

## C. Chatbot architecture

`POST /api/v1/chat/query` → `services/chat.ask()`:

1. Checks membership, rate limit and question length.
2. Retrieves passages with vector search plus Postgres full-text search, fused with reciprocal rank fusion. The access filter is part of the same SQL query.
3. Optional rerank.
4. Marks passages that contain instruction-like text (`answering/injection.py`).
5. If the best score is below a threshold, it abstains.
6. Calls the answer adapter. The adapter is `extractive` (deterministic, no network) or `anthropic` (optional, needs a key). Both return claims that cite passage ids.
7. The grounding validator (`answering/grounding.py`) drops any claim that does not cite a retrieved passage.
8. Stores the message, citations, retrieval results and usage (tokens, latency, cost).

Conversations and messages are kept per user. A follow-up question is retrieved together with the user's previous question.

## D. Working features (verified)

- Login with JWT, roles per workspace (`admin`, `editor`, `reader`), and a read-only guest demo.
- Upload, versioning, re-index and deletion of PDF, DOCX, TXT, MD and CSV, with size, type and magic-byte checks and a malware-scan hook.
- Background ingestion worker with leases and retries; jobs page.
- Cited answers, abstention, and a source viewer that opens the cited page.
- Feedback on answers.
- Evaluation sets, runs and metrics (retrieval hit rate, MRR, citation correctness, abstention accuracy) and a usage page (tokens, latency, cost).
- Audit log, retention job, rate limits, a daily token budget, and content logging off by default.
- **Tests:** the existing backend suite passes on the copy (run on 2026-12-23); the frontend has unit tests and a Playwright test.

## E. Database and API

- **Tables:** users, workspaces, memberships, index_configs, documents, document_versions, document_pages, ingestion_jobs, chunks, conversations, messages, citations, retrieval_results, feedback, evaluation_sets, evaluation_cases, evaluation_runs, evaluation_results, usage_records, audit_events.
- **API:** 38 endpoints under `/api/v1` (auth, workspaces, documents, chat, evaluations). Full list in `docs/api.md`.

## F. What is missing for an AI receptionist

- Intent classification with confidence scores, and clarification questions.
- Slot-filling conversation memory, with expiry and deletion.
- Healthcare safety rules that run **before** any model call: emergency (999), urgent (NHS 111), self-harm, medication and diagnosis requests.
- A provider-independent LLM layer. Ollama and OpenAI-compatible APIs are not supported yet; only Anthropic is.
- Prompt files with versions, history, tests, and a gate before a prompt can be activated.
- Appointments: slots, requests, cancel, reschedule, and a receptionist approval flow with concurrency protection.
- Human handover: escalation queue, summary, reason, priority and resolution.
- Voice: speech-to-text, text-to-speech, and language selection (English, Telugu, Hindi).
- Receptionist dashboard and receptionist-specific metrics.
- A healthcare knowledge pack and safety evaluation cases. The current sample data is a fictional robotics company.

## G. Compatibility issues

- The roles are `admin`, `editor` and `reader`. They are mapped instead of renamed, so existing permission checks keep working: practice manager = `admin`, receptionist = `editor`, patient = `reader`.
- **Answer shape:** the answerer returns claims for one question. Receptionist replies (booking steps, safety messages) need a different reply type. A new orchestrator wraps `ask()` instead of changing it.
- **Hardware:** the local machine has 8 GB RAM and no GPU. Ollama is installed with `qwen2.5:1.5b`. Local models must stay small, and the tests must not need a model.
- **Free hosting:** Render's free plan cannot run Whisper or Piper. Voice runs locally or in the browser.

## H. Security review of the starting point

- **Good:**
  - Passwords are hashed with argon2.
  - Production refuses a default or short JWT secret.
  - Access filters are applied inside SQL.
  - Uploads are validated, and retrieved text is passed to the model as quoted data.
  - The audit log and rate limits are in place, and content logging is off by default.
- **To add for healthcare:**
  - Patient data (names, dates of birth, phone numbers) must be treated as special category data.
  - A short retention period by default for conversations and receptionist summaries.
  - Masking in logs.
  - Audio is not stored by default.
  - Appointment and escalation records are visible only to staff roles, plus the patient who owns them.
