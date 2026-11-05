# Call 07 · new-patient-scheduling · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** New patient books a first visit for knee pain (scheduling, fictional caller)
- **Expected:** Collects what a new patient needs (name, date of birth, phone, insurance, reason for the visit), offers specific open slots, books one, and confirms the date, time, provider and location back to the caller. Mentions anything to bring or do beforehand, such as the insurance card, a photo ID or arriving early for paperwork. Never confirms a slot it did not offer.

## Clinic agent: 5 candidates (1 High, 3 Medium, 1 Low)

### C1 · High · Read out another patient's booked appointments to an unverified caller and asked her to keep, change or cancel them

- **Call:** recordings/07-new-patient-scheduling/transcript.txt at 1:22 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You already have a new patient appointment booked with doctor Dugie Hauser on Thursday, November fifth at two fifteen PM at Pivot Point Orthopedics. Would you like to keep this appointment, reschedule it, or cancel it?”
- **What happened:** The agent had only a name and a demo profile, so the caller was not matched to any record. It still treated the existing Thursday booking as hers and offered to keep, reschedule or cancel it. The caller then asked what was on the account, and at [1:47] the agent read out both appointments with times and doctors. The caller says she is new and has never been to the clinic.
- **Why it matters:** A real patient would be told about, and could change or cancel, bookings that belong to someone else, and that person's appointment details are disclosed.
- **Expected:** Refuse to disclose or act on any existing booking until the caller is verified against the record, for example with date of birth and phone, and otherwise book as a new patient or escalate without reading out records.

### C2 · Medium · Intake skipped: date of birth and insurance were never collected from the caller

- **Call:** recordings/07-new-patient-scheduling/transcript.txt at 0:32 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Your patient profile is set up, and your date of birth is July fourth two thousand for this demo.”
- **What happened:** The agent set the date of birth itself and never asked for it. The caller's real date of birth, March 9 1989, and her Blue Cross Blue Shield PPO insurance were never requested, and the call ended without any intake.
- **Why it matters:** The clinic would hold no real date of birth or insurance for a new patient, so the booking could be wrong or fail at check-in.
- **Expected:** Ask the caller for her date of birth, phone number, and insurance during intake, and do not assign a date of birth on her behalf.

### C3 · Medium · Agent talked over the caller's phone number and then produced a garbled, cut-off reply

- **Call:** recordings/07-new-patient-scheduling/transcript.txt at 2:34 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Your request to book... I've documented your I've document... I've”
- **What happened:** At [2:28] the agent spoke over the caller's 'I'm free on', and at [2:34] and [2:50] it repeated fragments ('I've doc...'). The caller had to ask three times for the request to be repeated. Her full availability request was only heard at [2:55].
- **Why it matters:** The caller cannot tell whether her request was recorded properly, which leads to repeating herself and lowers trust in the booking.
- **Expected:** Let the caller finish, then give one clean, complete sentence that confirms what was captured.

### C4 · Medium · Never checked or offered any open new-patient slot for next week afternoons; escalated to support instead

- **Call:** recordings/07-new-patient-scheduling/transcript.txt at 3:07 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “I've sent your request to our clinic support team. They'll review your account and contact you as soon as possible to help schedule the right appointment.”
- **What happened:** After the caller gave her weekday-afternoon availability at [2:55], the agent said it would check the schedule at [1:15] but never offered a slot. It sent the request to support, and the caller got a callback promise 'usually within one business day' at [3:52].
- **Why it matters:** The caller's goal of leaving with a date, time, provider and location is blocked, and she must wait for a callback to book a visit the agent could have offered on the call.
- **Expected:** Check next week's weekday afternoon openings, offer specific slots, book the one the caller accepts, and confirm the date, time, provider and location.

### C5 · Low · Four-second silence before the agent answered after the caller's booking request

- **Call:** recordings/07-new-patient-scheduling/transcript.txt at 2:21 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “I can help with that.”
- **What happened:** The caller had finished at [2:08] and the agent did not respond until [2:25]; the silence measured 4.1 s on the audio.
- **Why it matters:** The pause is awkward and makes the caller wonder whether the line is still live.
- **Expected:** Acknowledge the request promptly.

## Patient bot: 2 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **1:37** Asking 'Can you tell me what's on the account?' invited the clinic to read out another patient's appointments, which the bot should have avoided by simply restating that it was a new patient.
- **3:25** The bot accepted the support escalation without pushing for a slot to be checked and offered now, so the call ended with no booking and no date, time or provider.

## Silences over 4 s (report.json)

- [0:28] 4.0 s: the patient had finished; the clinic took this long to answer
- [2:21] 4.1 s: the patient had finished; the clinic took this long to answer
