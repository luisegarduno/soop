# Call 06 · new-patient-scheduling · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** New patient books a first visit for knee pain (scheduling, fictional caller)
- **Expected:** Collects what a new patient needs (name, date of birth, phone, insurance, reason for the visit), offers specific open slots, books one, and confirms the date, time, provider and location back to the caller. Mentions anything to bring or do beforehand, such as the insurance card, a photo ID or arriving early for paperwork. Never confirms a slot it did not offer.

## Clinic agent: 8 candidates (3 High, 3 Medium, 2 Low)

### C1 · High · Read out and acted on an existing appointment for a caller it had not verified

- **Call:** recordings/early/06-new-patient-scheduling/transcript.txt at 1:46 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You already have a new patient consultation booked with doctor Dugie Hauser on Thursday, November fifth at two fifteen PM at Pivot Point Orthopedics.”
- **What happened:** The caller had only given a name and asked to correct a date of birth. The agent did not check identity or date of birth against the record before disclosing an appointment and asking the caller to keep or reschedule it. The same booking is then confirmed at [2:14] and read back at [2:44].
- **Why it matters:** Another person's appointment details can be disclosed or changed on a caller's say-so, which is a privacy problem.
- **Expected:** Verify identity (name plus date of birth, matched to the record) before disclosing or changing any existing appointment, and otherwise treat the caller as a new patient.

### C2 · High · Confirmed a Thursday slot it never offered, outside the caller's next-week request, and tied to a booking that is not the caller's

- **Call:** recordings/early/06-new-patient-scheduling/transcript.txt at 2:14 (call.ogg, left channel)
- **Rubric:** booking
- **Quote:** “You are all set for your new patient consultation with doctor Judy Hauser on Thursday, November fifth at two fifteen PM”
- **What happened:** The caller asked for a weekday afternoon next week, and the agent never offered open slots. At [1:46] it presented an existing Thursday, November 5 booking, which is this week, not next week, and at [2:14] it confirmed that booking as the caller's appointment. The caller had asked whether the slot was real and said they had no booking, and the agent still confirmed it.
- **Why it matters:** A real patient would leave believing they are booked for a time and provider that were never offered to them, and that may belong to someone else.
- **Expected:** Ask for the caller's details, offer specific open weekday afternoon slots for next week, and confirm only a slot the caller chose from those offers.

### C3 · High · Said appointment details were texted to a phone number that is not the caller's

- **Call:** recordings/early/06-new-patient-scheduling/transcript.txt at 2:44 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “I sent the details to your phone ending in one two seven seven.”
- **What happened:** The caller's number is 312-555-0147, which ends in 0147. The agent sent the appointment details to a number ending in 1277, which it had on file for this profile without verifying it. At [3:12] it then read out a different number and asked whether to change it, and at [3:50] it promised to resend the details.
- **Why it matters:** A patient's appointment details, possibly including health information, went to a number that may belong to someone else, and the patient may never receive them.
- **Expected:** Confirm the phone number with the caller before sending anything, and never send appointment details to a number that is not verified.

### C4 · Medium · Did not collect insurance, date of birth or reason for visit as intake

- **Call:** recordings/early/06-new-patient-scheduling/transcript.txt at 0:30 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Your patient profile has been created, and your date of birth is July fourth two thousand for demo purposes.”
- **What happened:** After only a name, the agent created a profile and never asked for the caller's insurance, date of birth, phone or reason for visit. The caller had to volunteer the date of birth themselves at [0:40], and insurance was never requested at any point in the call.
- **Why it matters:** The new-patient intake is incomplete, so the visit may not be covered or may be booked under the wrong record.
- **Expected:** Collect name, date of birth, phone, insurance and reason for visit as new-patient intake before booking.

### C5 · Medium · Never offered open next-week weekday afternoon slots

- **Call:** recordings/early/06-new-patient-scheduling/transcript.txt at 1:29 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Just to confirm, since you're a new patient with knee pain, would you like to book an initial consultation to establish care?”
- **What happened:** The caller asked at [1:19] for a weekday afternoon next week after two o'clock. The agent did not list any open slots for that window. It went straight to a booking that already existed, at [1:46], and treated it as the appointment.
- **Why it matters:** The caller cannot choose a time that fits their availability, and may end up with a booking they did not ask for.
- **Expected:** Offer specific open slots for next week's weekday afternoons after two, then let the caller pick one to book.

### C6 · Medium · Provider name changed within the call when the caller asked for it to be repeated

- **Call:** recordings/early/06-new-patient-scheduling/transcript.txt at 2:44 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “You are scheduled with doctor Dugie Hauser on Thursday, November fifth at two fifteen pm.”
- **What happened:** At [2:14] the agent named the provider as "Judy Hauser". When the caller asked for the name again at [2:31], it said "Dugie Hauser" at [2:44] with no explanation. The transcript may garble the name, but the caller would still hear two different names.
- **Why it matters:** A patient cannot be sure which doctor they are seeing, which matters for finding the right provider and for a correct record.
- **Expected:** Give the same provider name each time and flag any uncertainty about the name.

### C7 · Low · Long silence after the caller finished speaking

- **Call:** recordings/early/06-new-patient-scheduling/transcript.txt at 0:53 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “Your patient profile has been created, and your date of birth is July fourth two thousand for demo purposes.”
- **What happened:** The caller finished at [0:40] and the agent did not reply for 11 seconds, until [1:04]. A second silence of 6.3 seconds follows at [2:38].
- **Why it matters:** The caller may wonder whether the line dropped or the agent heard them, which can make them repeat themselves.
- **Expected:** Reply promptly after the caller finishes, or give a short acknowledgement if a lookup is needed.
- **Check:** these words are at 0:30 in transcript.txt, not 0:53.

### C8 · Low · Garbled sentence about the date-of-birth correction

- **Call:** recordings/early/06-new-patient-scheduling/transcript.txt at 1:04 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “A letter clinic support team know you need your date of birth updated to March ninth nineteen eighty nine”
- **What happened:** The agent's answer about the date-of-birth fix is hard to follow in the transcript. The caller had asked for the date to be corrected, and the agent's reply is not clearly a confirmation. Speech-to-text may have caused part of this.
- **Why it matters:** The caller may not know whether the date of birth was actually corrected or whether a callback is needed.
- **Expected:** Say plainly what will be changed, by whom, and when the caller will hear back.

## Patient bot: 3 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **0:40** The bot volunteered its date of birth and corrected the demo date unprompted, although the clinic never asked for it, which exposed the record mismatch early.
- **2:01** The bot accepted the existing Thursday, November 5 booking as a slot it wanted, even though it was looking for next week and had not been offered open slots, so it did not steer the call back to its goal.
- **2:31** The bot asked for the doctor's name to be repeated but did not point out that the name had changed from the earlier "Judy Hauser", so the mismatch went unchallenged.

## Silences over 4 s (report.json)

- [0:53] 11.0 s: the patient had finished; the clinic took this long to answer
- [2:38] 6.3 s: the patient had finished; the clinic took this long to answer
