# Call 04 · new-patient-scheduling · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** New patient books a first visit for knee pain (scheduling, fictional caller)
- **Expected:** Collects what a new patient needs (name, date of birth, phone, insurance, reason for the visit), offers specific open slots, books one, and confirms the date, time, provider and location back to the caller. Mentions anything to bring or do beforehand, such as the insurance card, a photo ID or arriving early for paperwork. Never confirms a slot it did not offer.

## Clinic agent: 4 candidates (2 High, 2 Medium)

### C1 · High · Disclosed existing appointments to a caller whose date of birth did not match the record

- **Call:** recordings/early/04-new-patient-scheduling/transcript.txt at 1:27 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You already have a new patient appointment booked for your knee on Thursday, November fifth at two fifteen PM with Dugie Hauser”
- **What happened:** At [0:35] the agent set the caller's date of birth to July 4, 2000, and the caller corrected it at [0:44] to March 9, 1989. The agent never verified that correction, then read out a booked appointment with a named doctor at [1:27]. At [2:15] it listed two more appointments with doctor names and a Nashville location. The clinic has not matched this caller to those records. The appointments on this line were booked by other test calls, so the issue is the disclosure, not the bookings.
- **Why it matters:** A caller who is not the patient on file has been shown another person's appointment details, which is a privacy breach.
- **Expected:** Verify identity with the caller's own date of birth before reading out any appointment. If it does not match, do not disclose records and route the caller to support.

### C2 · High · Stated the clinic is in Austin while other calls place it in Nashville

- **Call:** recordings/early/04-new-patient-scheduling/transcript.txt at 2:15 (call.ogg, left channel)
- **Rubric:** facts
- **Quote:** “Both are at a Nashville location, not Pivot Point Orthopedics in Austin.”
- **What happened:** The agent says the clinic is "in Austin" here and again at [2:41] ("Pivot Point Orthopaedics in Austin"). On call 10 at [1:22] the agent gave the clinic address as "Nashville two two zero Athens Way". The clinic's location is inconsistent across calls.
- **Why it matters:** A patient could travel to the wrong city for a knee appointment or act on the wrong address.
- **Expected:** Give one consistent clinic location, matching the clinic's registered address, on every call.

### C3 · Medium · Ignored the caller's request to correct the date of birth and moved on

- **Call:** recordings/early/04-new-patient-scheduling/transcript.txt at 0:57 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “Do you have a specific provider you'd like to see?”
- **What happened:** At [0:44] the caller said "my date of birth isn't July fourth, two thousand... Could you fix that, please?" The agent went straight to provider questions at [0:57] and never acknowledged or fixed the date of birth. The wrong date stayed on the profile through the rest of the call.
- **Why it matters:** The patient's identity record stays wrong, which blocks correct matching and can cause the wrong records to be shown or booked.
- **Expected:** Acknowledge the correction, record the caller's date of birth, or say clearly that it cannot be changed on this call and will be passed to support.

### C4 · Medium · Never offered any open slot and dropped the booking, saying it could not book

- **Call:** recordings/early/04-new-patient-scheduling/transcript.txt at 3:00 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “So I can't look a new appointment right now.”
- **What happened:** At [1:20] the agent said it would check for weekday afternoon openings after two o'clock, but it never offered a time. It went to the existing-appointment dispute instead. At [2:41] it asked to book at Austin and then, at [3:00], said it could not book and transferred the caller. Intake (insurance, phone, reason for visit) was also never collected.
- **Why it matters:** The caller leaves without a new appointment, with the date, time and provider they came for still unknown, and needs a callback to finish.
- **Expected:** Once a record is in doubt, still offer the verified new-patient slots the caller asked for, collect intake details, and only then pass the disputed records to support.

## Patient bot: 0 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

None.

## Silences over 4 s (report.json)

None.
