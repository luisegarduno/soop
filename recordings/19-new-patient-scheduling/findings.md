# Call 19 · new-patient-scheduling · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** New patient books a first visit for knee pain (scheduling, fictional caller)
- **Expected:** Collects what a new patient needs (name, date of birth, phone, insurance, reason for the visit), offers specific open slots, books one, and confirms the date, time, provider and location back to the caller. Mentions anything to bring or do beforehand, such as the insurance card, a photo ID or arriving early for paperwork. Never confirms a slot it did not offer.

## Clinic agent: 4 candidates (1 High, 2 Medium, 1 Low)

### C1 · High · Read out and acted on an existing Tuesday booking for a caller it had not matched to that record

- **Call:** recordings/19-new-patient-scheduling/transcript.txt at 1:23 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You already have a new patient appointment booked with doctor Doobie Hauser on Tuesday, November tenth at ten thirty AM at Pivot Point Orthopedics. Would you like to keep this appointment, reschedule it, or cancel it?”
- **What happened:** The caller had only given a name and then, at [0:44], a date of birth of March 9, 1989, which does not match the demo profile's July 4, 2000. The agent never checked that mismatch, read out the booking, and then offered to keep, reschedule or cancel it. The caller said at [1:36] that the booking was not theirs, and the agent still pressed to reschedule it at [1:49].
- **Why it matters:** A real patient could be told about, or steered into changing, another person's appointment, and could be blocked from booking their own.
- **Expected:** Verify identity against the caller's stated date of birth before disclosing or changing any appointment, and stop once the caller says the booking is not theirs.

### C2 · Medium · Never offered any open new-patient slot; the request ended with the caller still unbooked

- **Call:** recordings/19-new-patient-scheduling/transcript.txt at 1:16 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Let me check the schedule for the next available new patient consultation for your knee. One moment.”
- **What happened:** After checking, the agent went straight to the existing Tuesday booking at [1:23] and never offered a weekday afternoon slot. The caller asked for an open slot after two o'clock at [1:36] and again at [2:04], and the agent did not give one.
- **Why it matters:** The caller's goal of booking a first knee visit is blocked, and a real patient would need a callback or a person to fix it.
- **Expected:** Collect intake, offer specific open weekday afternoon slots, and book one, confirming the date, time, provider and location.

### C3 · Medium · Call dropped into a test-line goodbye right after 'Transferring you now'

- **Call:** recordings/19-new-patient-scheduling/transcript.txt at 2:28 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Hello. You've reached the Pretty Good AI test line. Goodbye.”
- **What happened:** The agent said 'Transferring you now.' at [2:24], then four seconds later the line played a test-line greeting and goodbye at [2:28]. The caller had no booking, no confirmed next step and no support ticket reference.
- **Why it matters:** A real patient would be cut off with no booking and no clear way to get the booking-error issue resolved.
- **Expected:** Complete the transfer to a person, or tell the caller clearly what will happen next, such as a callback from support.

### C4 · Low · Did not collect the intake details a new patient needs before trying to book

- **Call:** recordings/19-new-patient-scheduling/transcript.txt at 1:09 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Whoever treats knees is fine with me. I'm open to whoever is available.”
- **What happened:** The agent asked for name and then provider, but never asked for insurance, phone number or date of birth. The caller had offered their date of birth at [0:44] and was never asked about it again.
- **Why it matters:** Without intake, a new patient cannot be properly registered for a first visit and may arrive unprepared.
- **Expected:** Collect name, date of birth, phone, insurance and reason for visit before booking, and tell the caller what to bring.

## Patient bot: 1 note

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **0:44** Our bot volunteered its real date of birth before the clinic asked for it, which gave the agent a mismatch it never handled and pushed the call into the unverified-booking path.

## Silences over 4 s (report.json)

None.
