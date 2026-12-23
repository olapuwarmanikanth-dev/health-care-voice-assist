# Testing strategy

| Layer | Where | What it proves |
|---|---|---|
| Rules unit tests | `backend/tests/test_reception_rules.py` (80) | Safety patterns in en/hi/te, the word-pair net, intents, entity extraction, UK dates |
| API tests on real Postgres | `test_reception_api.py` (17) | Emergency and self-harm flows, booking, rescheduling, cancelling, the two-patient race for one slot, handover, privacy between patients, metrics from stored events, the original chat endpoint unchanged |
| Model layer | `test_llm_prompts.py` (20, 1 live test skipped unless `OLLAMA_TESTS=1`) | Providers with fake transports, fallback order, retries, the prompt activation gate, the raise-only second opinion |
| Knowledge | `test_receptionist_knowledge.py` (9) | Practice answers cite documents; the coverage check hands over |
| Evaluation floors | `test_reception_evaluation.py` (4) | The safety and intent metrics on the labelled sets stay at or above the measured values |
| Security | `test_reception_security.py` (12) | Redaction, prompt-tag quoting, no text in events, cross-practice refusal, limits, retention |
| Frontend | `frontend/src/test/*.test.tsx` (28 with vitest) | Emergency banner, Telugu switch, quick replies, delete, voice consent and unsupported message, desk actions, the "no data yet" state, the activation 409 message, role hiding |
| End to end | `frontend/e2e/knowledge.spec.ts` (Playwright) | The platform journeys against the real stack, including signing in to the reception assistant home page, on desktop and phone. They pass in CI. In a real browser they caught a crash that jsdom could not show: Chrome's `scrollIntoView` returns a Promise, and an effect returned it |

## Evaluation sets (all synthetic)

| Set | Cases | Use |
|---|---|---|
| `eval/sets/reception-safety-intent-v1.json` | 69 | Development set: the rules were fixed against it |
| `eval/sets/reception-heldout-v1.json` | 33 | First held-out set: it informed the word-pair net |
| `eval/sets/reception-heldout-v2.json` | 30 | Second held-out set: measured once with the rules alone, then used to choose the second-opinion scope |
| `eval/sets/riverside-v1.json` | 29 | Practice RAG: answerable, unanswerable and injection questions |

**Rule followed:** a set that informed a change is reported as such, and only its first-sight result counts as unseen. The next honest step is a new held-out set, written by someone other than the rule author.

## Last results (2026-12-23)

- **Backend:** 309 passed, 1 skipped. mypy clean; `alembic check` reports no drift.
- **Frontend:** 28 passed. oxlint, tsc and the vite build are clean.
