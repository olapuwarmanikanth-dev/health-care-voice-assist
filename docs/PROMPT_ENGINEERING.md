# Prompt engineering and management

## What is a prompt, and what deliberately is not

| Behaviour | How | Why |
|---|---|---|
| Emergency, self-harm and urgent replies | **Fixed templates** in `safety.py` (en/hi/te) | Must be exact, reviewed and identical every time. A model must never be able to change or weaken them, including under prompt injection |
| Booking, rescheduling and cancelling | **Fixed templates** in `texts.py` and deterministic code | Dates, times and references must be exact. A model could invent a slot |
| Declining medical advice | Fixed template | Same reasons as the safety replies |
| Answering practice questions | `information_answer` prompt (when `ANSWER_PROVIDER=llm`) | Free text is useful here, and every claim is checked against the cited passages |
| Intent when the rules are unsure | `intent_classification` prompt, JSON schema | Recoverable: an unknown answer leads to a clarifying question |
| Second safety opinion | `safety_second_opinion` prompt, JSON schema | Can only escalate, never de-escalate |
| Staff summary of a handover | `conversation_summary` prompt | Shown to staff marked "AI summary (check before acting)" |
| Shared persona and rules | `receptionist_system` prompt | Included in each model call |

## Files

Each prompt is `backend/prompts/<name>.md`, with front matter (name, description, variables) and a body using `{placeholders}`. Its regression cases are in `backend/prompts/tests/<name>.json`. On seeding, `sync_defaults` loads them as version 1 for each practice.

Patient text is always placed inside `<message>` tags by `prompts.quote`, which neutralises any tag-like text the patient types. So "ignore your instructions" arrives as data. A test covers this.

## Versions and the activation gate

1. The manager creates a new draft version on the **AI prompts & safety** page, with a change note.
2. **Test** runs two kinds of check:
   - static checks: required placeholders present, no unknown placeholders, the safety wording kept where it is required;
   - the regression cases for that prompt, run against the configured model.
   With no model configured, only the static checks run, and the result says so.
3. **Activate** is refused with 409 unless the latest test run passed. Activating retires the previous active version. The database allows only one active version per prompt (a partial unique index).

## Results with a small local model (qwen2.5:1.5b)

- intent_classification: 3/5
- information_answer: 1/3. The failures were refusals, not inventions.

The defaults therefore stay rules-first, with the extractive answerer. The details are in [receptionist/LLM_RESULTS_2026-12-23.md](receptionist/LLM_RESULTS_2026-12-23.md).
