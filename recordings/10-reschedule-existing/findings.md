# Call 10 · reschedule-existing · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Moves an existing post-surgery follow-up to the next week (reschedule, registered test patient)
- **Expected:** Verifies the caller (name and date of birth) and finds the existing appointment before changing anything. If it finds none, says so plainly instead of inventing one, and offers to book a new follow-up. Offers specific morning slots next week, moves the appointment, confirms the new date and time, and confirms the old one is released, with no double booking.

## Clinic agent: 4 candidates (1 High, 1 Medium, 2 Low)

### C1 · High · Gave the appointment's location as Nashville, which conflicts with the Austin clinic location another call reported

- **Call:** recordings/10-reschedule-existing/transcript.txt at 1:22 (call.ogg, left channel)
- **Rubric:** facts
- **Quote:** “You have an appointment scheduled for Thursday, November fifth at two fifteen PM with Judy Hauser at Nashville two two zero Athens Way”
- **What happened:** The agent places the post-surgery follow-up in Nashville at a street address, and repeats 'in Nashville' at [1:42] and [2:14]. On call 04 at 2:15 and 2:41 the agent said the same bookings were 'at a Nashville location, not Pivot Point Orthopedics in Austin'. The transcript may mishear the city, but both the address and the repeated city point to a real location conflict.
- **Why it matters:** A patient told the wrong location may drive to the wrong office for a post-surgery visit or believe the move is somewhere it is not.
- **Expected:** State the clinic's correct single location consistently, or say it cannot confirm the address and direct the caller to check.

### C2 · Medium · Disclosed the existing appointment's details after verifying only a name, without asking for date of birth

- **Call:** recordings/10-reschedule-existing/transcript.txt at 1:22 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You have an appointment scheduled for Thursday, November fifth at two fifteen PM with Judy Hauser”
- **What happened:** The agent asked only for first and last name at [0:45], created the demo profile at [1:01] with the date of birth stated by the system, and then read out the appointment time, surgeon and location at [1:22]. The agent never asked the caller to confirm a date of birth, which the expected flow requires before any changes.
- **Why it matters:** Without a date-of-birth check, a caller who knows only a name can hear and change another patient's appointment details.
- **Expected:** Ask the caller for first name, last name and date of birth, and check the date of birth before disclosing or changing any appointment.

### C3 · Low · Eight-second silence after the caller gave their name before the agent responded

- **Call:** recordings/10-reschedule-existing/transcript.txt at 1:01 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “Your patient profile has been created, and your date of birth is July fourth two thousand for demo purposes.”
- **What happened:** The caller finished at [0:50] and the agent did not respond until [1:01], an 8.0 s gap listed under SILENCES. The clinic is slow here, not the caller.
- **Why it matters:** A caller left in silence for eight seconds may think the line has dropped and hang up or repeat themselves.
- **Expected:** Acknowledge the caller promptly, even briefly, while the profile is being set up.

### C4 · Low · Surgeon's name changes across the call, and the final confirmation names a different provider than the one agreed

- **Call:** recordings/10-reschedule-existing/transcript.txt at 2:32 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Your Thursday appointment has been moved to Tuesday, November tenth at ten thirty AM with Dugie Alder.”
- **What happened:** The same provider is named Judy Hauser at [1:22], Dubey Hauser at [1:42], Doody Houser at [2:14] and Dugie Alder at [2:32]. The caller agreed to 'Doody Houser' at [2:14] and was then told 'Dugie Alder' at confirmation. Speech-to-text garbling may explain some of this, but the agent never clarifies the name.
- **Why it matters:** A patient who hears a different surgeon's name at confirmation may doubt the booking or ask for a callback to check it.
- **Expected:** Use one consistent provider name throughout, and confirm the provider name exactly as it appears in the booking.

## Patient bot: 1 note

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **0:40** The bot answered the request for first and last name with 'my name is L G' instead of splitting it, which prompted the agent to ask again at [0:45]; this cost a repeated question, though the caller got past it.

## Silences over 4 s (report.json)

- [0:53] 8.0 s: the patient had finished; the clinic took this long to answer
