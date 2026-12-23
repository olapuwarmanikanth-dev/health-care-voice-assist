# Implementation plan

Each phase is done on its own branch and merged locally only after its tests pass. Nothing is pushed or deployed without the owner's approval. Status values: `done`, `in progress`, `not started`.

| Phase | Scope | Main files | Status |
|---|---|---|---|
| 0 | Audit (this folder) | `docs/receptionist/*` | done |
| 1 | Integration design, role mapping, data model | `docs/receptionist/IMPLEMENTATION_PLAN.md`, migration plan | done |
| 2 | Receptionist orchestrator: intents, entities, clarification, session memory | `app/reception/intents.py`, `memory.py`, `orchestrator.py`, `api/reception.py` | done |
| 3 | LLM adapters and prompt management | `app/reception/llm.py`, `prompts/`, `app/reception/prompts.py` | not started |
| 4 | Healthcare knowledge pack and RAG answers inside the receptionist | `sample_data/gp_practice/`, seed | not started |
| 5 | Safety guardrails and safety evaluation set | `app/reception/safety.py`, `eval/sets/safety-v1.json` | in progress: rules, fixed replies and 50+ tests done (pulled forward, because the orchestrator must not run without them); evaluation set to do |
| 6 | Appointments | models, migration, `app/reception/appointments.py` | backend done (chat flows, receptionist decisions, slots, race test); dashboard UI in phase 9 |
| 7 | Voice | frontend voice component, optional `app/reception/voice.py` | not started |
| 8 | Human handover | escalations model, queue API | backend done; dashboard UI in phase 9 |
| 9 | Receptionist dashboard | frontend pages | not started |
| 10 | Evaluation and monitoring | intent and safety evaluation runner, metrics API | not started |
| 11 | Security and privacy hardening | masking, retention, access tests | not started |
| 12 | Full tests and documentation | README and the docs listed in the brief | not started |

## Integration design (Phase 1)

```mermaid
flowchart TD
  M[Patient message: text or voice transcript] --> S{Safety check<br/>rules, no model}
  S -->|emergency| E[Fixed 999 reply + urgent escalation]
  S -->|urgent / self-harm| U[Fixed NHS 111 / crisis reply + escalation]
  S -->|clinical advice asked| C[Decline politely + offer clinician contact]
  S -->|safe| I[Intent classifier<br/>rules, optional LLM]
  I -->|low confidence| Q[Clarifying question; after 2 tries, handover]
  I -->|booking / cancel / reschedule / status| A[Appointment flow<br/>slot filling, DB transaction]
  I -->|information| R[Existing ask(): RAG with citations, abstains when unsure]
  I -->|human| H[Escalation with summary]
  R -->|insufficient evidence| H
```

- **Existing `/api/v1/chat/query` is unchanged.** The receptionist uses new endpoints under `/api/v1/reception/*` and calls `services/chat.ask()` for information answers.
- **Roles are mapped, not renamed:**
  - `admin` = practice manager: prompts, knowledge base, settings.
  - `editor` = receptionist: appointments, escalations, conversations.
  - `reader` = patient: their own chat and appointments.
- **New tables (one Alembic migration per phase):**
  - `reception_sessions` (slots JSON, language, expires_at)
  - `appointment_slots` (a slot can be held by only one active booking)
  - `appointment_requests`
  - `escalations`
  - `prompt_versions`
  - `prompt_test_runs`
  - `reception_events` (intent, confidence, latency, outcome: the source for the metrics)
- **Safety before intelligence:** safety rules run first, are deterministic and are tested. A model can never override an emergency reply.
- **No invented facts:** opening hours and policies come only from retrieved documents with citations. Availability comes only from the slots table.

## Estimated complexity

| Size | Phases |
|---|---|
| Large | 2, 5, 6, 7, 9 |
| Medium | 3, 4, 8, 10, 11 |
| Small | 12 (documentation, though long) |
