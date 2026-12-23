# Local model check, 2026-12-23

Model: `qwen2.5:1.5b` through Ollama 0.40.25, on a laptop with 8 GB RAM and no GPU. The prompts were the reviewed defaults in `backend/prompts/`, and the cases were in `backend/prompts/tests/`.

| Prompt | Cases passed | Notes |
|---|---|---|
| intent_classification | 3 / 5 | Wrong on "text about my bloods" (answered `referral`) and "jabs for travelling" (answered `prescription`). Each call took about 5 s. |
| information_answer | 1 / 3 | It returned `insufficient_evidence` even when the passage held the answer. That is a safe failure: it refused, it did not invent anything. |

**Decision:** keep the defaults. Intent comes from the rules (with the LLM fallback off), and answers come from the extractive answerer. With this model the activation gate would refuse a prompt version whose regression run fails. A larger local model or a hosted one can be tried with the same test cases. Only switch if it passes them.
