# Deployment guide

**Not deployed.** CareDesk runs locally, and nothing is hosted. Before any public demo, see [HEALTHCARE_SAFETY.md](HEALTHCARE_SAFETY.md): use synthetic data only, and keep the not-a-medical-device notice.

## Local

See the README, "Run it locally". No API key is needed: the safety rules, the intent rules and the extractive answers all run offline.

## Docker

`docker compose up --build` starts Postgres with pgvector, the API, the worker and the web app (http://localhost:8080). `SEED_ON_START=true` seeds the practice on first start.

## Optional cloud

The platform's `render.yaml` blueprint (web, API and worker, plus a managed Postgres with pgvector) applies unchanged. Every setting is an environment variable; see [ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md).

**Optional Azure OpenAI** works through the OpenAI-compatible provider:

```
LLM_PROVIDERS=["openai_compatible"]
OPENAI_BASE_URL=https://<resource>.openai.azure.com/openai/deployments/<deployment>
OPENAI_API_KEY_HEADER=api-key
OPENAI_API_VERSION=2024-10-21
OPENAI_API_KEY=<from Azure, set as a secret>
OPENAI_MODEL=<deployment name>
```

This path is tested with fake transports only; it **was not run against Azure**. Before using a hosted model with patient data, a data processing agreement and a DPIA are needed.

## Production checklist (beyond this project)

- Run the purge command on a schedule (cron).
- Alert staff about new emergency and self-harm escalations.
- Back up the database, with a tested restore.
- Use TLS everywhere, and set `TRUSTED_PROXY_HOPS` to match the proxy.
- Complete the clinical safety and data protection items in [GDPR_AND_DTAC_GAP_ANALYSIS.md](GDPR_AND_DTAC_GAP_ANALYSIS.md).
