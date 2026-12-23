# Healthcare safety

> **CareDesk is not a medical device, and it has no clinical safety case.** In England, a health IT system used with patients needs a clinical risk management process under **DCB0129** (manufacturer) and **DCB0160** (deploying organisation). That means a named **Clinical Safety Officer**, a hazard log, a clinical safety case report and testing evidence. None of that exists for this project. This page is the engineering view a clinical safety officer would start from; it is not a substitute.

## Design principles

1. **Safety runs first.** The safety check runs before intent, booking or retrieval, with no model in the default path.
2. **Fixed wording.** Emergency (999), self-harm (999 and Samaritans 116 123) and urgent (NHS 111) replies are reviewed templates in English, Hindi and Telugu, never generated text. Medical-advice requests are declined with a fixed message that points to a clinician.
3. **It errs towards escalation.** When unsure, it escalates. The optional model can only raise a safety level. Low confidence leads to a clarifying question, then to staff.
4. **Staff see everything risky.** Emergency, self-harm and urgent messages create a prioritised escalation with a summary.
5. **No diagnosis, no triage.** CareDesk does not assess symptoms. It only recognises wording that means "this needs a person now".
6. **The emergency banner is always shown** on the patient page, in the chosen language.

## Hazard log (starter)

| # | Hazard | Cause | Control in CareDesk | Remaining risk |
|---|---|---|---|---|
| H1 | An emergency is not recognised | Wording not in the rules (for example "baby's lips look blue" before the fix); a spelling variant from speech-to-text | Rules plus a word-pair net; an optional model second opinion; the permanent 999 banner | **Medium-high.** The rules alone had emergency recall 0.875 and self-harm recall 0.5 on unseen wording |
| H2 | A false emergency reply alarms the patient | Over-broad patterns ("short of breath when running") | "Not now" reply path; staff review the escalation | Low-medium. False-alarm rate 0.167 on 12 safe messages |
| H3 | Medical advice is given | A model answering clinical questions | Clinical-advice rules decline first; answers only from approved practice documents, with citations | Low |
| H4 | A wrong practice answer, such as the wrong hours | Retrieval near miss | Citations, the coverage check, abstention, handover | Low |
| H5 | Wrong appointment details | Date parsing | Times only from real slots; the patient confirms; the receptionist confirms; status shown as "requested" | Low |
| H6 | An escalation is not seen in time | No staff watching the queue | Priority badge and colour in the desk queue | **High in a real deployment.** There are no pager, SMS or on-call alerts |
| H7 | Prompt injection changes safety behaviour | Patient text addressed to the model | Safety replies are not model output; patient text is quoted; the model can only raise the level | Low |
| H8 | A non-English emergency is missed | Fewer patterns in Hindi and Telugu | Patterns in 3 languages; the banner in 3 languages | **Medium.** Recall in Hindi and Telugu was measured on few cases |

## Measured results

The full log is in [receptionist/SAFETY_EVAL_LOG.md](receptionist/SAFETY_EVAL_LOG.md). The headline: on wording it had never seen (held-out v2, 30 cases), the rules alone scored:

- emergency recall 0.875
- self-harm recall 0.5
- clinical-advice recall 1.0
- false alarms 0.167

With the qwen2.5:1.5b second opinion limited to life-risk levels, recall was 1.0 on that set. That set then informed the choice, so a new unseen set is needed to confirm it. The sets are small (30–69 cases) and synthetic.

## What a real deployment would need

- A Clinical Safety Officer, a DCB0129 safety case, and a DCB0160 assessment by the practice.
- A much larger, clinician-written evaluation set in each language, with safety recall targets agreed in advance and measured on unseen data.
- Escalations that reach staff through alerts, with response-time monitoring.
- Speech-to-text quality measured per language before allowing voice.
- A review of every template by clinicians and native speakers.
