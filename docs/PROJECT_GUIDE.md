# Health Care Voice Assist: project guide

*Code name inside the app: CareDesk AI Receptionist.*

One page for anyone, technical or not: **what it does, how it works, every feature, and how to make your own copy for your requirements.** The technical details are in the [README](https://github.com/olapuwarmanikanth-dev/caredesk-ai-receptionist#readme).

## In one minute

An AI receptionist for a fictional GP practice. Patients type or speak in English, Hindi or Telugu to book, change or cancel appointment requests and ask about the practice. Emergencies get fixed 999 / NHS 111 messages and go to staff first. It never gives medical advice. Not a medical device; synthetic data only.

**Who it is for:** Healthcare and front-desk teams exploring safe AI reception (as a prototype, not for real patients).

## How it works

1. The patient writes or speaks (browser voice, with consent).
2. Safety rules check the message first. An emergency, self-harm or urgent message gets a fixed reply and an escalation to staff.
3. An intent classifier decides what the patient wants. If unsure, it asks; after two tries it hands over to staff.
4. Appointments are requested from real free slots; a receptionist confirms them. Practice questions are answered from the practice's documents, with sources.
5. Staff work from the reception desk (escalations, appointments, slots); the manager manages prompts, evaluation and the AI model.

## All features

| Feature | What it means |
|---|---|
| Safety first | rules in 3 languages, fixed reviewed replies, optional AI second opinion that can only raise the level |
| Appointments | slot filling, one booking per slot even under races, receptionist confirmation |
| Practice answers | from approved documents with citations; hands over when not covered |
| Handover | escalations with priority, reason and summary |
| Voice | browser speech in en-GB, hi-IN, te-IN with consent; read-aloud with stop |
| Staff pages | reception desk and AI admin (versioned prompts with a test gate, safety evaluation, model status) |
| AI models | optional Ollama or OpenAI-compatible (Azure); works fully without any model |
| Privacy | log redaction for UK identifiers, retention, patient-deletable conversations |

## Try it

- **No hosted demo.** Run it on your computer (below).
- **Animated video guide:** [English](https://olapuwarmanikanth-dev.github.io/project-guide/?p=healthvoice&lang=en) · [తెలుగు](https://olapuwarmanikanth-dev.github.io/project-guide/?p=healthvoice&lang=te) · [हिन्दी](https://olapuwarmanikanth-dev.github.io/project-guide/?p=healthvoice&lang=hi) · [தமிழ்](https://olapuwarmanikanth-dev.github.io/project-guide/?p=healthvoice&lang=ta) · [ಕನ್ನಡ](https://olapuwarmanikanth-dev.github.io/project-guide/?p=healthvoice&lang=kn)
- **Run it yourself:** follow [the README](https://github.com/olapuwarmanikanth-dev/caredesk-ai-receptionist#run-it-locally). All sample data is fictional.

## Make your own copy for your requirements

This app is not in the chat customizer yet, so copying it needs a developer.

1. Fork or clone https://github.com/olapuwarmanikanth-dev/caredesk-ai-receptionist.
2. Run it locally ([README](https://github.com/olapuwarmanikanth-dev/caredesk-ai-receptionist#run-it-locally)) and run its tests, so you know the starting point works.
3. Change what you need:

| Requirement | Where |
|---|---|
| Your practice information | replace the documents in `sample_data/gp_practice/` and re-run `seed` |
| Clinics and slots | edit `CLINICS` in `backend/app/reception/demo_data.py`, or add slots on the reception desk |
| Reply wording | `backend/app/reception/texts.py`; safety wording in `safety.py` only with clinical review |
| AI model | [docs/ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md) |
| Before any real use | [docs/HEALTHCARE_SAFETY.md](HEALTHCARE_SAFETY.md), [docs/GDPR_AND_DTAC_GAP_ANALYSIS.md](GDPR_AND_DTAC_GAP_ANALYSIS.md) |

4. Run the tests again before you use your copy.

**Before you use real data:** the demo uses only fictional data. Put real personal or company data in it only after your own security, privacy and legal checks.

## Licence

MIT: you may copy, change and use it, including commercially, as long as you keep the copyright and licence notice. See [LICENSE](../LICENSE).

Created and maintained by **Manikanth Olapuwar**: [LinkedIn](https://www.linkedin.com/in/manikanth-olapuwar-6aa813324) · [all projects](https://github.com/olapuwarmanikanth-dev)
