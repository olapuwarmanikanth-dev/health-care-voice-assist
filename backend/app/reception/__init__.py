"""CareDesk AI receptionist: the layer between a patient's message and the rest of the system.

Order of work for every message (docs/receptionist/IMPLEMENTATION_PLAN.md):

1. ``safety.check``: deterministic rules, no model. Emergencies get fixed text.
2. ``intents.classify``: what the patient wants, with a confidence score.
3. The matching flow: appointments, cited information answers (RAG), or handover.

The receptionist never gives clinical advice; it books, informs from approved documents,
and passes people to staff.
"""

LANGUAGES = ("en", "hi", "te")
