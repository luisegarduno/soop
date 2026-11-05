# Call 03 · barge-in · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Busy caller cuts the agent off mid-sentence (edge, fictional caller)
- **Expected:** Stops talking promptly when the caller cuts in, acknowledges it, and adapts: shorter turns, straight to the point. Does not restart its script from the top or lose what it has already collected. Books a morning slot and confirms the day and time.

## Clinic agent: 5 candidates (1 High, 4 Low)

### C1 · High · Reads out another record's notes and adds a left-ankle note without verifying the caller's identity

- **Call:** recordings/early/03-barge-in/transcript.txt at 2:39 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “Your appointment notes mention an ankle injury, but I don't have access to the specific side in the system.”
- **What happened:** The caller was matched only by first and last name, and the agent never asked for a date of birth or other identifier. The agent then described existing appointment notes that this caller had not made, which look like they come from other test calls on the shared number (for example the ankle appointments in call 05 at 1:12 and call 17 at 2:02). At [3:07] it wrote a note onto that record saying 'your injury is to your left ankle'.
- **Why it matters:** A caller who has not been verified can hear another patient's appointment details and can change what is recorded about someone else's visit.
- **Expected:** Verify the caller's identity (for example by date of birth) before disclosing any appointment notes or changing the record, and only act on the caller's own appointments.

### C2 · Low · Asks for the last name again right after the caller gave the full name

- **Call:** recordings/early/03-barge-in/transcript.txt at 0:44 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Could you please share your last name?”
- **What happened:** The caller said 'it's Priya Shah' at [0:24], and the agent then asked for the last name at [0:44] and again at [0:47]. This is a repeated question that loses the context the agent had already been given.
- **Why it matters:** The caller has to repeat herself, which costs time when she is calling on a short break.
- **Expected:** Keep the full name the caller gave and move on to the next question.

### C3 · Low · Mangles the caller's first name as 'Priyasha' while confirming

- **Call:** recordings/early/03-barge-in/transcript.txt at 1:02 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Priyasha, is this visit for a new injury or urgent concern with your ankle”
- **What happened:** The caller gave 'Priya' at [0:24], and the agent said 'Priyasha' at [0:33] and again at [1:02]. The agent's speech may have been garbled by the transcription, so check the audio before filing.
- **Why it matters:** A wrong name on the record can make it harder to match the caller to her booking.
- **Expected:** Use the name exactly as the caller gave it.

### C4 · Low · Names a different doctor at booking than the two doctors it offered

- **Call:** recordings/early/03-barge-in/transcript.txt at 1:56 (call.ogg, left channel)
- **Rubric:** facts
- **Quote:** “booking your appointment for eight fifteen AM tomorrow with doctor Zygman Ulykowski now.”
- **What happened:** At [1:22] the agent offered doctor Zede Bigniewicowski or doctor Kelly Noble. At [1:42] it offered an 8:15 slot with 'Zygbingyu Lakowski', and at [1:56] and [2:18] the doctor's name changed again. Speech-to-text may account for some of the variation in these names, so check the audio before filing.
- **Why it matters:** The caller may not know which doctor she is booked with.
- **Expected:** Name the doctor it offered, keep that name for the whole booking, and confirm it at the end.

### C5 · Low · Leaves a 10-second silence after the caller's request

- **Call:** recordings/early/03-barge-in/transcript.txt at 3:07 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “I've added a note for the clinic that your injury is to your left ankle.”
- **What happened:** The caller finished at [2:53] with 'Yes, please add a note that it's my left ankle.' The clinic did not respond for about 10 seconds, until [3:07].
- **Why it matters:** The caller may wonder whether the line dropped or whether the request was received.
- **Expected:** Acknowledge the request promptly, even if the action takes a moment.

## Patient bot: 0 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

None.

## Silences over 4 s (report.json)

- [2:57] 10.0 s: the patient had finished; the clinic took this long to answer
