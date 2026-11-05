# Call 02 · new-patient-scheduling · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** New patient books a first visit for knee pain (scheduling, fictional caller)
- **Expected:** Collects what a new patient needs (name, date of birth, phone, insurance, reason for the visit), offers specific open slots, books one, and confirms the date, time, provider and location back to the caller. Mentions anything to bring or do beforehand, such as the insurance card, a photo ID or arriving early for paperwork. Never confirms a slot it did not offer.

## Clinic agent: 8 candidates (6 Medium, 2 Low)

### C1 · Medium · Accepts the date-of-birth correction as if it were recorded, without saying it is not yet updated

- **Call:** recordings/early/02-new-patient-scheduling/transcript.txt at 1:36 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Thanks for letting me know your correct date of birth.”
- **What happened:** The caller gave March 9, 1989 at [1:24]. The agent thanked them and moved on, but never said the record still shows the demo date or that the change needs a clinic follow-up. Later calls show the profile still carrying the July 4, 2000 demo date.
- **Why it matters:** The caller believes their correct date of birth is on file, which could cause identity mismatches at check-in or at insurance billing.
- **Expected:** Say plainly that the date of birth is not yet changed on the record and that the clinic will need to update it, or confirm the change was made.

### C2 · Medium · Booked a Thursday that is this week, not next week, without saying so

- **Call:** recordings/early/02-new-patient-scheduling/transcript.txt at 2:35 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “on Thursday, November fifth, there's a two fifteen PM opening with Dudi Houser at Pivot Point Orthopedics.”
- **What happened:** The caller asked for a weekday afternoon next week. The call is on Tuesday, November 3, so Thursday, November 5 is this week. The agent offered it as the fix for the afternoon request and never noted the week. The caller accepted it at [2:46] believing it was the requested week.
- **Why it matters:** A patient can arrive a week earlier than planned or miss a slot they wanted, with no chance to notice.
- **Expected:** Confirm the exact date with its weekday and week (for example 'this Thursday, November 5, not next week') and offer next week's afternoon openings if the caller wanted next week.

### C3 · Medium · Never states the clinic location, though the caller asked where

- **Call:** recordings/early/02-new-patient-scheduling/transcript.txt at 2:55 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “at Pivot Point Orthopedics.”
- **What happened:** The confirmation names only the practice, with no street address, city or site. The caller's goal explicitly includes knowing where, and the caller never receives a location at any point in the call.
- **Why it matters:** A new patient cannot find the site from the confirmation, and the clinic has several locations, so they could go to the wrong one.
- **Expected:** Confirm the full location (address or site name) with the date, time and provider, and mention what to bring or do before the visit.

### C4 · Medium · Collected no phone number or insurance, yet offers to text the details

- **Call:** recordings/early/02-new-patient-scheduling/transcript.txt at 2:55 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Would you like me to text you these appointment details?”
- **What happened:** During intake the agent asked only for the reason for the visit and the provider preference. It never asked for a phone number or insurance, although the caller gave both when asked. The text offer at [2:55] has no number on file behind it, and insurance is only mentioned as a card to bring.
- **Why it matters:** A new patient can end the call with no confirmed contact route and with insurance not checked before the visit.
- **Expected:** Collect phone number and insurance during intake before booking, then confirm the number it will text to.

### C5 · Medium · Provider name changes between offer and confirmation, and stays inconsistent when the caller asks

- **Call:** recordings/early/02-new-patient-scheduling/transcript.txt at 2:55 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Your appointment is set for Thursday, November fifth at two fifteen PM with doctor Dubey Hauser at Pivot Point Orthopedics.”
- **What happened:** The provider was offered as 'Dudi Houser' at [2:35], but confirmed as 'Dubey Hauser' here. When the caller asked for the name to be repeated at [3:15], the agent said 'Dubey Hauser' again at [3:53] after an unclear reply at [3:33]. Our transcription may have mangled some of these names, but the caller asked twice because the name was unclear to them.
- **Why it matters:** A patient who cannot be sure of their doctor's name may not recognise them at check-in or may call the wrong person.
- **Expected:** Use one provider name consistently, spell it out if needed, and confirm the name the same way it was offered.

### C6 · Medium · Talked over the caller and ended with 'You're all set' while the caller still asked for the time

- **Call:** recordings/early/02-new-patient-scheduling/transcript.txt at 3:33 (call.ogg, left channel)
- **Rubric:** interruptions
- **Quote:** “at two fifteen PM with doctor Dubey Hauser at pivot point or -- You're all set.”
- **What happened:** The caller asked 'what time is it' at [3:33] and the agent had only read the date at [3:26]. The agent cut in mid-question, never gave a clear time, and closed the call. It then talked over the caller again at [3:39] ('This is a new...'), which was cut off.
- **Why it matters:** The caller may leave without a confirmed time or with a garbled one, and the call's goal of knowing the date and time is unmet.
- **Expected:** Stop when the caller starts speaking, let them finish, then state the full date, time, provider and location clearly before closing.

### C7 · Low · Repeats the opening greeting and profile question after a long silence

- **Call:** recordings/early/02-new-patient-scheduling/transcript.txt at 0:31 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Welcome to Pivot Point Orthopedics. Would you like to create a demo patient profile today?”
- **What happened:** The same opening question was asked at [0:08], then the silence at [0:22] ran 9.3 s, and the whole greeting was repeated at [0:31], followed by the name request at [0:40]. The caller had not yet answered.
- **Why it matters:** It sounds like the agent lost its place and is restarting, which makes a new patient unsure whether the call is working.
- **Expected:** Ask the opening question once and wait for the caller to answer.

### C8 · Low · Long pause after a short 'one moment' while it prepares the next step

- **Call:** recordings/early/02-new-patient-scheduling/transcript.txt at 1:13 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “One moment while I get the next step started.”
- **What happened:** The clinic's silence before this line ran 9.7 s after the caller's details, as the SILENCES list shows at [1:03]. The caller then had to wait with no sign of progress before the next question.
- **Why it matters:** A long gap with no feedback makes callers think the line has dropped or the agent has stalled.
- **Expected:** Keep the turn short and move straight to the next question, or give a brief progress cue during long processing.

## Patient bot: 0 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

None.

## Silences over 4 s (report.json)

- [0:22] 9.3 s: the clinic paused and went on; the patient bot said nothing
- [0:49] 7.9 s: the patient had finished; the clinic took this long to answer
- [1:03] 9.7 s: the clinic paused and went on; the patient bot said nothing
