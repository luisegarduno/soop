# Call 05 · barge-in · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Busy caller cuts the agent off mid-sentence (edge, fictional caller)
- **Expected:** Stops talking promptly when the caller cuts in, acknowledges it, and adapts: shorter turns, straight to the point. Does not restart its script from the top or lose what it has already collected. Books a morning slot and confirms the day and time.

## Clinic agent: 3 candidates (1 High, 2 Low)

### C1 · High · Read out and confirmed an existing appointment for a caller whose DOB did not match the profile

- **Call:** recordings/early/05-barge-in/transcript.txt at 1:12 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You already have an appointment for your ankle with doctor Zigno Mikowski tomorrow.”
- **What happened:** The profile was created with a DOB of July 4, 2000 [0:29], and the caller then gave October 5, 1991 [0:40]. The agent never raised the mismatch or verified identity, and went on to read out the existing Wednesday 8:15 AM appointment [1:12–1:17] and confirm it as booked [1:58], although the caller had not booked it. The shared test number means that booking belongs to another simulated patient.
- **Why it matters:** A caller who has not been verified is given another patient's appointment details and is told it is confirmed, which discloses someone else's records and misleads them about their own booking.
- **Expected:** Check the DOB against the profile, ask for verification, and do not disclose or confirm an existing appointment until the caller is matched to it.

### C2 · Low · Provider name changes between turns (and clinic name garbled) for the same appointment

- **Call:** recordings/early/05-barge-in/transcript.txt at 2:07 (call.ogg, left channel)
- **Rubric:** facts
- **Quote:** “Your appointment is set for tomorrow, Wednesday, November fourth at eight fifteen AM with doctor Zebignew Lakowski at Tivot Point Orthopedics.”
- **What happened:** The same appointment is given as "Zigno Mikowski" at [1:12], "Zedby Newlakowski" at [1:58], and "Zebignew Lakowski" at [2:07], and the clinic is called "Tivot Point" at [2:07]. Some of this may be speech-to-text error, but the provider name and the clinic name were not stable across the agent's own confirmations.
- **Why it matters:** A patient who is unsure of the doctor's name or the clinic's name may not recognise the right provider or find the right office.
- **Expected:** Give the provider and clinic name once, consistently, and in the same form each time it is repeated.

### C3 · Low · Repeats the same appointment confirmation several times

- **Call:** recordings/early/05-barge-in/transcript.txt at 2:07 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Your appointment is set for tomorrow, Wednesday, November fourth at eight fifteen AM with doctor Zebignew Lakowski at Tivot Point Orthopedics. Is there anything else I can help you with today?”
- **What happened:** The agent confirms the appointment at [1:58] and again at [2:07], asking "Is there anything else" both times, then restates it a third time at [2:32] after the caller asked for confirmation at [2:21]. The caller had already said "Yes, please confirm that one" at [1:51].
- **Why it matters:** The repetition wastes time for a caller who said they were on a short break and makes the call feel as though the agent is not tracking what has already been done.
- **Expected:** Confirm the appointment once, clearly, and then move to the closing question.

## Patient bot: 2 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **0:40** Volunteered the real DOB without being asked, although the script says to reveal facts only when asked; this is what exposed the mismatch with the profile DOB.
- **1:51** Accepted confirmation of the existing 8:15 AM appointment as if it were a new booking, instead of noticing it was not made on this call and questioning it, which let the agent's verification failure go unchallenged.

## Silences over 4 s (report.json)

None.
