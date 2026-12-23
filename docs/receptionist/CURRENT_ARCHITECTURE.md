# Current architecture (before the receptionist work)

This is the architecture inherited from Enterprise RAG Knowledge Platform. The detailed design is in `docs/architecture.md`, `docs/data-model.md` and `docs/security.md`. This page only summarises the parts the receptionist work builds on.

```mermaid
flowchart LR
  UI[React SPA] -->|JWT| API[FastAPI /api/v1]
  API --> DB[(PostgreSQL 16 + pgvector)]
  API --> Files[Write-once file store]
  Worker[Ingestion worker] --> DB
  Worker --> Files
  API --> Ret[Retriever: vector + full-text, RRF]
  API --> Ans[Answer adapter: extractive / anthropic]
  Ans --> Val[Grounding validator]
```

## Modules that are reused unchanged

| Module | Used for |
|---|---|
| `app/api/auth.py`, `core/security.py` | Login, JWT, roles |
| `app/api/documents.py`, `app/ingest/*`, `app/parsing`, `app/chunking.py` | The receptionist knowledge base (upload, parse, chunk, index, re-index, delete) |
| `app/retrieval.py`, `app/embeddings.py`, `app/rerank.py` | Retrieval for practice information |
| `app/answering/grounding.py`, `answering/injection.py` | Citations, abstention, flagging instruction-like text |
| `app/services/chat.py` (`ask`) | Cited answers to information questions |
| `app/evaluation.py` | Retrieval and answer evaluation |
| `app/services/audit.py`, `services/retention.py`, `core/ratelimit.py` | Audit, retention, rate limits |

## Request path for an information question (unchanged)

The user asks a question. The API checks membership and the rate limit, then retrieves passages. It abstains when the best score is below the threshold. Otherwise the answerer drafts claims, and the validator keeps only claims that cite a retrieved passage. The message, citations and usage are stored.
