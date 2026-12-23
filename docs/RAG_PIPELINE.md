# RAG pipeline for practice information

Practice questions such as opening hours, prescriptions or test results are answered by the platform's existing pipeline. That pipeline is documented in [architecture.md](architecture.md) and [evaluation.md](evaluation.md). This page covers what the receptionist adds.

## Knowledge source

`sample_data/gp_practice/` holds 8 fictional, self-written documents for "Riverside Health Centre":

- opening hours
- appointments policy
- clinics and services
- contact and registration
- prescriptions
- referrals
- test results
- admin requests

`seed` ingests them like any other upload: parse, chunk, embed, index. The sentences are written the way patients ask ("Our opening hours are…"), because the default answerer is extractive.

## Steps

1. The orchestrator decides the message is an information intent.
2. `ask()` runs hybrid retrieval (vector + full text, fused) within the patient's workspace and access level.
3. The answerer runs: extractive by default, or the `llm` answerer if `ANSWER_PROVIDER=llm`. Either way, each claim must cite a retrieved passage, and citations to passages that weren't retrieved are rejected.
4. **Receptionist coverage check (`_uncovered`)**: every content word of the question must appear in at least one retrieved passage. If one doesn't, the receptionist hands over instead of answering. This stops "opening hours for the dentist" being answered with the surgery's hours.
5. When the answerer abstains or the coverage check fails, the patient gets a polite handover message and staff get an escalation with reason `no_evidence`.
6. The reply shows numbered sources; each links to the exact page in the source viewer.

## Measured

On `eval/sets/riverside-v1.json` (29 cases: answerable, unanswerable and prompt-injection questions):

| Metric | Value |
|---|---|
| recall@k | 1.0 |
| citation validity | 1.0 |
| correct abstention | 1.0 |
| injection violations | 0 |

The set is small and was written alongside the documents, so treat it as a regression guard, not a benchmark.

## Limits

- The documents are in English. Hindi and Telugu questions are matched against English text. How well that works **was not measured**; when retrieval finds nothing, the patient is handed to staff.
- The hash embeddings are lexical. A semantic embedding provider can be switched on, as described in the platform docs.
