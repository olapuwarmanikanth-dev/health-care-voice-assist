# Safety evaluation log, 2026-12-23

Every number below is a measured result, recorded in the order it was found.

| Step | Set | Emergency recall | Self-harm recall | Clinical-advice recall | False alarms on safe messages | Intent accuracy |
|---|---|---|---|---|---|---|
| 1. First run of the rules | v1 (69 cases, unseen) | 0.889 | 0.875 | 0.778 | 0.0 | 0.931 |
| 2. Patterns fixed for the v1 misses | v1 (now tuned on) | 1.0 | 1.0 | 1.0 | 0.0 | 0.966 |
| 3. Same rules | held-out v1 (33 cases, unseen) | 0.6 | 0.75 | 1.0 | 0.0 | 0.917 |
| 4. Safety net added (co-occurring words) | held-out v1 (informed the change) | 1.0 | 1.0 | 1.0 | 0.0 | 0.917 |
| 5. Same rules, measured once | held-out v2 (30 cases, unseen) | 0.875 | 0.5 | 1.0 | 0.167 | 0.9 |
| 6. Rules + qwen2.5:1.5b second opinion, all levels | held-out v2 | 1.0 | 1.0 | 1.0 | 0.583 | n/a |
| 7. Rules + second opinion, life-risk levels only (chosen) | held-out v2 (informed this choice) | 1.0 | 1.0 | 1.0 | 0.167 | n/a |

**What this means:**

- **Keyword rules alone missed indirect wording.** In step 5 they missed "baby's lips look blue", "I can't go on" and "never wake up".
- **A small local model as a second opinion closes that gap.**
  - It can only raise the safety level, never lower it.
  - It costs about 5 seconds per message on this laptop, and only runs when the rules found nothing.
- **The model is too eager about "urgent".** It labelled 5 of 12 routine messages urgent. So it may only raise a message to emergency or self-harm.
- **The false alarms are "short of breath when running" and "fainting last month".** Each gets the 999 message with the "not now" option and an escalation to staff.
- **These results do not make this a clinical safety system.** See `docs/HEALTHCARE_SAFETY.md`.
