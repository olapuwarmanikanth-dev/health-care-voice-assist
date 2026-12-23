# Database schema: receptionist tables

These are added by migrations `0003_receptionist`, `0004_llm_prompts` and `0005_reception_eval_runs`. The platform tables are described in [data-model.md](data-model.md). Every table is scoped by `workspace_id` with `ON DELETE CASCADE`. Constraint names follow the project naming convention, and CI runs `alembic check` to catch drift.

| Table | Key columns | Notes |
|---|---|---|
| `reception_sessions` | user_id, conversation_id, language, state (JSONB), expires_at | Flow state (current task, filled slots, clarification count). Expires after `RECEPTION_SESSION_MINUTES`; purged by `python -m app.cli purge` |
| `reception_events` | session_id, channel (text/voice), language, intent, confidence, safety_level, outcome, latency_ms | One row per message for metrics. **No message text** |
| `escalations` | patient_id, reason, priority, status, summary, assigned_to, resolution_note, resolved_at | Check constraints on reason, priority and status. Resolved rows are deleted after `ESCALATION_RETENTION_DAYS` (default 90) |
| `appointment_slots` | department, clinician, starts_at, duration_min (5–120), is_open | Unique (workspace, clinician, starts_at) |
| `appointments` | reference (unique), patient_id, slot_id, status, rescheduled_from, decided_by, decision_note | **Partial unique index on slot_id where status is requested or confirmed**: one active booking per slot, even under races |
| `prompt_versions` | name, version, body, variables, status (draft/active/retired), change_note, activated_at | One active version per prompt and workspace |
| `prompt_test_runs` | prompt_version_id, passed, score, model, results (JSONB) | The activation gate reads the latest run |
| `reception_eval_runs` | dataset, metrics (JSONB) | Safety and intent evaluation history |

`usage_records.kind` also accepts `classify`, `summary` and `prompt_test`, so model calls made by the receptionist are counted in the existing usage and budget views.

The patient's messages are stored as `messages` in the platform's `conversations` table, under the existing conversation retention. They are deleted together with the session when the patient presses "Delete this conversation".
