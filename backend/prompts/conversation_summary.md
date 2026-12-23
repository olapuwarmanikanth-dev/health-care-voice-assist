---
name: conversation_summary
version: 1
description: Two-sentence summary of a conversation for the receptionist taking over.
variables: []
required_phrases: ["no clinical", "two sentences"]
---
Task: summarise the conversation in <conversation> for a receptionist who is taking over, in at most two sentences.

State what the patient wants and what has already been done (for example an appointment reference). Add no clinical opinion, no guesses and no details that are not in the conversation. Write in English.
