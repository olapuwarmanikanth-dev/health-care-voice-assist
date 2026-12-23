# UK GDPR and DTAC gap analysis

> **No compliance is claimed.** This is an engineering gap list for a portfolio project with synthetic data. A real deployment needs a Data Protection Impact Assessment, a lawful basis decided by the data controller (the practice), and a DTAC assessment carried out by the commissioning organisation.

## UK GDPR

| Requirement | Present | Missing |
|---|---|---|
| Lawful basis and special category condition (health data, Art. 6 and 9) | — | Decided by the controller; privacy notice text |
| Data minimisation | Events without text; summaries limited to recent messages | A review of which fields staff really need |
| Storage limitation | Session expiry, escalation retention, conversation retention, purge command | A scheduled purge in deployment; a retention policy agreed with the practice |
| Right of access / portability | Patients can see their appointments | An export of a patient's messages and escalations |
| Right to erasure | Delete conversation | Erasure of escalations and appointments on request (staff workflow) |
| Security (Art. 32) | See [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) | Penetration test; encryption-at-rest evidence; backup policy |
| Processors | A local model by default | DPAs for any hosted model, speech service or host; international transfer assessment (the browser speech service may process audio abroad) |
| DPIA | — | Required (health data, new technology, automated processing) |
| Automated decisions (Art. 22) | No decision about a patient is fully automated: a receptionist confirms appointments, and staff handle escalations | A statement of this in the privacy notice |

## DTAC (Digital Technology Assessment Criteria)

| Section | Status |
|---|---|
| Clinical safety (DCB0129/0160) | Not started; see [HEALTHCARE_SAFETY.md](HEALTHCARE_SAFETY.md) |
| Data protection | Gaps listed above |
| Technical security | Platform controls and tests exist; no Cyber Essentials, no penetration test |
| Interoperability | No GP system integration (GP Connect, FHIR) |
| Usability and accessibility | Keyboard navigation, labels, live regions and 3 languages; no formal WCAG audit and no user testing with patients |
