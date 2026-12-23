---
name: intent_classification
version: 1
description: Classify a patient message when the keyword rules are unsure. Never used for safety decisions.
variables: ["intents"]
required_phrases: ["unknown", "confidence"]
---
Task: decide what the patient in <message> wants from the GP surgery reception.

Choose exactly one intent from this list: {intents}.
Use "unknown" if the message does not clearly fit one intent, or if it asks for medical advice.
Return a confidence between 0 and 1. Use a confidence above 0.7 only when the request is clear.
