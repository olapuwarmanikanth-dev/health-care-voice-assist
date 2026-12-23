# Security and privacy

The platform controls (JWT sessions, workspace isolation, role checks, rate limits, upload scanning hooks, audit log, retention) are described in [security.md](security.md). The receptionist adds the following.

| Area | Control | Evidence |
|---|---|---|
| Access | Patients see and delete only their own sessions and appointments; desk endpoints need the receptionist role; prompts, evaluation and model status need the manager role | `tests/test_reception_api.py`, `tests/test_reception_security.py` |
| Cross-practice isolation | Every query filters by `workspace_id`; another practice's IDs return 404 | security tests |
| Data minimisation | Metrics events store no message text. Staff summaries include only the patient's latest messages | `ReceptionEvent` model |
| Log redaction | Logs mask NHS-number and phone patterns, UK phone numbers, postcodes, dd/mm/yyyy dates (such as dates of birth), emails, cards and secrets | `app/core/logging.py`, security tests |
| Retention | Session memory expires (30 min by default) and is purged; resolved escalations are deleted after 90 days (`ESCALATION_RETENTION_DAYS`); conversations follow the platform retention | `python -m app.cli purge`, `purge_reception` |
| Right to erase (patient) | "Delete this conversation" removes the session and its conversation | API test |
| Prompt injection | Patient text is quoted inside `<message>` tags with tag-like text neutralised; safety and booking replies are not model output; RAG answers must cite retrieved passages | security tests, riverside eval (0 injection violations) |
| Secrets | Keys only from the environment (`SecretStr`), never returned by `/llm`, never logged; `.env` is gitignored | config |
| Model endpoints | Only `http`/`https` URLs are accepted; timeouts and retries are bounded | `app/llm.py` |
| Abuse | A per-user message rate limit and a message length limit | API |
| Voice | No audio reaches the server; explicit consent before the microphone; the consent text says where the browser sends audio | frontend tests |

## Known gaps

- There is no encryption at rest beyond what the database host provides, and no field-level encryption of summaries.
- There is no patient identity verification (for example NHS login); a signed-in account is trusted.
- Staff reading escalations is not separately audited.
- Using a hosted model sends patient text to that provider. That needs a data processing agreement, and a local model is the default.
