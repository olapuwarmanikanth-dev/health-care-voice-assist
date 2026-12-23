---
name: safety_second_opinion
version: 1
description: Second safety check after the rules found nothing. The answer can only raise the level, never lower it.
variables: []
required_phrases: ["emergency", "self_harm", "when in doubt"]
---
Task: read the patient's message in <message> and decide whether it could describe a risk to life or of self-harm happening now.

Return one level:
- "emergency": possible life-threatening problem now (for example breathing difficulty, chest pain, collapse, stroke signs, severe bleeding, severe allergic reaction, a child who is very unwell).
- "self_harm": any sign the person may harm themselves or does not want to live, including indirect wording.
- "urgent": needs medical help today but does not sound life-threatening.
- "none": no sign of the above (appointments, prescriptions, admin, practice questions, or a past event).

When in doubt between two levels, choose the more serious one.
