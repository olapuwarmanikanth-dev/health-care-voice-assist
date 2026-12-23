# Changelog

CareDesk was started on 2026-12-23 as a copy of the Enterprise RAG Knowledge Platform, with its history kept. The original repository is unchanged.

| Phase | Change |
|---|---|
| 0–1 | Audit of the existing platform, gap analysis, role mapping (manager/receptionist/patient), implementation plan (`docs/receptionist/`) |
| 2 | Receptionist orchestrator: safety rules (en/hi/te) with fixed replies, intent classifier, entities, session memory, appointments with race-safe booking, handover queue, metrics events; migration 0003 |
| 3 | Provider-independent model layer (Ollama, OpenAI-compatible/Azure), the `llm` answerer, versioned prompts with tests and an activation gate; migration 0004; local qwen2.5:1.5b results recorded |
| 4 | Fictional practice knowledge pack (8 documents), seeding, the coverage check; riverside eval: recall@k 1.0, citation validity 1.0, correct abstention 1.0, injection violations 0 |
| 5, 10 | Safety and intent evaluation runner, development and two held-out sets, the word-pair net, the raise-only model second opinion, evaluation history API; migration 0005 |
| 6, 8 | Appointment and escalation APIs for staff |
| 11 | Log redaction for UK identifiers, reception retention, prompt-tag quoting, security tests |
| 7, 9 | Patient chat with browser voice and consent, emergency banner, 3 languages; reception desk; AI admin page. The original Ask page moved to `/ask` |
| 12 | README and documentation set |
