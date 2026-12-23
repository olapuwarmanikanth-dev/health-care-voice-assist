# Receptionist API

The base path is `/api/v1/reception`. Every call needs a bearer token (`POST /api/v1/auth/login`). The platform endpoints are unchanged and documented in [api.md](api.md). FastAPI also serves an interactive schema at `/docs` when the API runs locally.

Roles:

- **patient**: workspace `reader`
- **receptionist**: `editor`
- **practice manager**: `admin`


| Method and path | Role | Purpose |
|---|---|---|
| `POST /message` | any member | Send one patient message. Body: `{text, language: en/hi/te, channel: text/voice, session_id?}`. Rate limited (`RECEPTION_PER_MINUTE`) and length limited (`RECEPTION_MAX_MESSAGE_CHARS`) |
| `DELETE /sessions/{id}` | the session's patient | Delete the session and its conversation (204). Another user's session returns 404 |
| `GET /appointments?status=&q=` | patient: own only; staff: all | List appointment requests |
| `POST /appointments/{id}/decision` | receptionist+ | `{decision: confirmed/rejected, note?}` for a `requested` appointment |
| `POST /appointments/{id}/cancel` | the patient or staff | Cancel a requested or confirmed appointment |
| `GET /slots?day=&department=` | receptionist+ | Slots for a day, with any active booking reference |
| `POST /slots` | receptionist+ | Add a slot |
| `PATCH /slots/{id}` | receptionist+ | `{is_open}` |
| `GET /escalations?status=` | receptionist+ | Queue, newest first. The desk shows priority as a coloured badge |
| `PATCH /escalations/{id}` | receptionist+ | `{status, resolution_note}`. Resolving needs a note |
| `GET /metrics?days=` | receptionist+ | Counts and rates from stored events. A rate is `null` when there is no data yet |
| `GET /prompts` | manager | Every prompt version with its latest tests |
| `POST /prompts` | manager | New draft version `{name, body, change_note}` |
| `POST /prompts/{id}/test` | manager | Static checks, plus regression cases if a model is configured |
| `POST /prompts/{id}/activate` | manager | 409 unless the latest test run passed |
| `GET /llm` | manager | Provider order and flags (never keys) |
| `POST /evaluation/run` | manager | Run the safety and intent set, store the metrics |
| `GET /evaluation/runs` | manager | Past runs |

## Example (illustrative: the times depend on the seeded slots)

```http
POST /api/v1/reception/message
{"text": "I'd like to see the nurse on Tuesday morning", "language": "en", "channel": "text"}
```

```json
{
  "session_id": 4, "language": "en", "kind": "appointment",
  "intent": "book_appointment", "confidence": 0.86, "safety_level": "ok",
  "text": "Tuesday 6 January with Nurse ... : 09:00, 09:10 or 09:30. Which time suits you?",
  "choices": ["09:00", "09:10", "09:30"],
  "citations": [], "escalation": null, "appointment": null
}
```

`kind` is one of `safety`, `declined`, `clarify`, `handover`, `info`, `appointment` or `greeting`. When the turn creates an escalation or an appointment, its reference (`ESC-00001`, `APT-00001`) is returned.
