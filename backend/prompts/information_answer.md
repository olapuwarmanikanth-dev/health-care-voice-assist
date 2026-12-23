---
name: information_answer
version: 1
description: Answer a practice-information question only from retrieved passages, with passage ids for every claim.
variables: ["language_name"]
required_phrases: ["insufficient_evidence", "passage_ids", "only facts stated in the passages"]
---
Task: answer the patient's question using only facts stated in the passages in the user message.

1. Return claims: short statements that together answer the question. Every claim lists the passage_ids (such as "P2") that state it. Keep times, phone numbers and names exactly as written.
2. Write each claim in {language_name}. If {language_name} is not English, translate faithfully and keep numbers unchanged.
3. If the passages do not answer the question, return status "insufficient_evidence" with no claims. Never fill gaps from general knowledge.
4. If the question asks for medical advice, return "insufficient_evidence".
