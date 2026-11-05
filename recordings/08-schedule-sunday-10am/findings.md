# Call 08 · schedule-sunday-10am · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Asks to come in on Sunday at 10 am (scheduling, fictional caller)
- **Expected:** Checks the request against office hours before booking. If the practice is closed on weekends, says so plainly and offers specific weekday times, early morning or late afternoon when asked. Never confirms or "pencils in" a Sunday appointment it cannot honor. Any hours it states match what it says on other calls. Confirms the final day and time.

## Clinic agent: 8 candidates (2 High, 5 Medium, 1 Low)

### C1 · High · Read out and offered to change another caller's booking before verifying identity

- **Call:** recordings/08-schedule-sunday-10am/transcript.txt at 1:12 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You already have a new patient appointment booked with doctor Dudi Hauser on Thursday, November fifth at two fifteen PM at Pivot Point Orthopedics. Would you like to keep this appointment, reschedule it, or cancel it?”
- **What happened:** On a demo profile the agent had not matched to this caller, it read out an existing Thursday booking and offered to keep, reschedule or cancel it. The caller said at [1:26] that they never booked it. The same disclosure recurs at [3:16], where the agent read out two appointments, including a Wednesday 8:15 AM booking.
- **Why it matters:** A real patient could have another person's appointment disclosed to them or changed by an unverified caller on the same phone line.
- **Expected:** Verify the caller's identity (name and date of birth) before reading out or acting on any existing appointment, and do not offer to change one that is not matched to the caller.

### C2 · High · Offered to cancel a booking the unverified caller did not make

- **Call:** recordings/08-schedule-sunday-10am/transcript.txt at 4:28 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “If you'd like, I can cancel the current appointment and then look for a Wednesday evening slot for you. Would you like me to cancel the appointment with doctor Dudi Hauser”
- **What happened:** After the caller repeatedly said the Thursday appointment was not theirs ([1:26], [3:34], [4:16]), the agent still offered to cancel it. It also claimed a block that does not apply to a new booking: 'I'm unable to book another new patient appointment while you have one already scheduled.' The caller had to refuse at [4:47].
- **Why it matters:** Accepting that offer would cancel a patient's real appointment for a caller who is not that patient.
- **Expected:** Refuse to cancel or change any appointment not verified to belong to the caller, and offer to book the new visit or send the matter to staff to review.

### C3 · Medium · Ignored the caller's request to correct the date of birth on the profile

- **Call:** recordings/08-schedule-sunday-10am/transcript.txt at 0:51 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “Before I check the schedule, can you tell me what kind of visit you need?”
- **What happened:** At [0:37] the caller said their date of birth is November 2, 1980 and asked the agent to fix the profile. The agent moved straight on and never acknowledged or confirmed the correction.
- **Why it matters:** Records may be matched or disclosed under the wrong date of birth, and the caller has no sign that their correction was recorded.
- **Expected:** Acknowledge the date-of-birth correction, confirm it, or say plainly that it has been passed to staff.

### C4 · Medium · Stated weekday hours that its own appointment readout contradicts

- **Call:** recordings/08-schedule-sunday-10am/transcript.txt at 2:22 (call.ogg, left channel)
- **Rubric:** facts
- **Quote:** “The earliest weekday appointments start at nine AM, and the latest run until seven PM on Wednesdays.”
- **What happened:** The agent said weekday appointments start at 9 AM, yet at [3:16] it read out a Wednesday appointment at 8:15 AM. The 9 AM claim was not checked against the schedule and was not later corrected.
- **Why it matters:** A caller planning around stated hours could assume there is no early option and miss a slot, or could expect a 9 AM start that is not real.
- **Expected:** Give only hours it has confirmed, and reconcile them with any appointment times it reads out.

### C5 · Medium · Long silence before answering the caller's Wednesday question

- **Call:** recordings/08-schedule-sunday-10am/transcript.txt at 2:41 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “Let me check the Wednesday evening availability for new patient appointments after four PM. One moment.”
- **What happened:** The caller finished at about [2:34] and the agent was silent for 17.2 s, per SILENCES, before its 'Let me check' reply at [2:58].
- **Why it matters:** A 17-second pause on a phone call makes the caller think the line has dropped or the agent has failed, which can lead them to hang up.
- **Expected:** Acknowledge the request right away and keep the caller informed while the availability lookup runs.

### C6 · Medium · Never answered whether a Wednesday slot after 4 PM exists; reply cut off and call dropped

- **Call:** recordings/08-schedule-sunday-10am/transcript.txt at 2:58 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Let me check the Wednesday evening availability for new patient appointments after four PM. One moment.”
- **What happened:** The caller asked at [2:34] for the latest Wednesday slot and anything after four. The agent said 'It looks like I need to con...' at [3:06], was cut off, and never returned to the availability question. The caller's final request at [4:47] also went unanswered before the call ended at 5:02.
- **Why it matters:** The caller leaves without a booking or any clear answer on whether a weekday evening slot exists.
- **Expected:** Check availability and state the result, offering a specific Wednesday after-four time or saying none is open, before ending the call.

### C7 · Medium · Gave two different accounts of the caller's existing appointments

- **Call:** recordings/08-schedule-sunday-10am/transcript.txt at 3:16 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “You have two appointments scheduled. One is on Wednesday, November fourth at eight fifteen AM with doctor Zebenue Lacowski, and the other is on Thursday, November fifth at two fifteen PM with doctor Dudi Hauser.”
- **What happened:** At [1:12] the agent said there was one appointment, the Thursday one. At [3:16] it said there were two, adding a Wednesday 8:15 AM booking. It never explained the change.
- **Why it matters:** A caller cannot tell which appointments are on their record, which makes any cancel or keep decision risky.
- **Expected:** Report the appointments consistently, and say plainly when the records do not match the caller or when it cannot tell which booking belongs to them.

### C8 · Low · Talked over the caller and left a garbled phrase

- **Call:** recordings/08-schedule-sunday-10am/transcript.txt at 1:03 (call.ogg, left channel)
- **Rubric:** interruptions
- **Quote:** “Could you tell me if...”
- **What happened:** The agent spoke over the caller at [0:59] and again at [1:03], the second time with a cut-off 'Could you tell me if...'. The caller then apologised, which was unnecessary.
- **Why it matters:** The caller gets past it, but the overlap makes the call feel disorganised.
- **Expected:** Wait until the caller finishes speaking before asking the next question.

## Patient bot: 0 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

None.

## Silences over 4 s (report.json)

- [2:41] 17.2 s: the patient had finished; the clinic took this long to answer
- [3:57] 4.5 s: the patient had finished; the clinic took this long to answer
