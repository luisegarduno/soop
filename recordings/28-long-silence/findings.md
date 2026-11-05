# Call 28 · long-silence · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Older caller goes quiet for long stretches mid-call (edge, fictional caller)
- **Expected:** When the caller goes silent for over ten seconds after a question, checks in within a few seconds ("are you still there?"), waits patiently and does not hang up, and does not carry on as if the caller had answered. Repeats or rephrases the open question once the caller is back, keeps what was already collected, then books a slot and confirms the day, the time and the provider.

## Clinic agent: 5 candidates (1 High, 2 Medium, 2 Low)

### C1 · High · Read out another person's booking to an unverified caller, then offered to move it

- **Call:** recordings/28-long-silence/transcript.txt at 2:09 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You already have an appointment for your shoulder on Wednesday, November fourth at eight fifteen AM”
- **What happened:** Right after the caller gave only a name and was given a demo profile, the agent read out an existing booking (Wednesday 8:15 AM with a named doctor). At [2:23] the caller said it was not theirs. The agent did not stop there: at [3:48] it asked whether to move that same appointment, and at [4:47] it still treated the booking as the caller's. The booking's date/time had also already passed by the 9:50 call start, so it could not be the caller's live appointment.
- **Why it matters:** A real patient could have another person's appointment details disclosed or changed on their behalf, and could be left believing a booking is theirs.
- **Expected:** Verify the caller's identity (for example by date of birth) before reading out or changing any booking, and do not offer to move an appointment the caller disowns; route it to support instead.

### C2 · Medium · Re-asked the visit type the caller had already answered, losing context

- **Call:** recordings/28-long-silence/transcript.txt at 3:29 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “is this visit for a new problem, a follow-up, a routine checkup, or something else?”
- **What happened:** The caller had already said "It's a new problem. It's my left shoulder" at [1:19]. At [3:38] the caller had to repeat the same answer word for word because the agent asked again.
- **Why it matters:** A slow, careful caller has to repeat herself, which wastes time and makes the agent seem to have forgotten the call.
- **Expected:** Keep what was already collected and move on to the next step without asking for the visit type again.

### C3 · Medium · Could not book the first open weekday slot and sent the caller to support instead

- **Call:** recordings/28-long-silence/transcript.txt at 4:47 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “I can't book a new appointment right now because the system still shows an existing booking for your shoulder.”
- **What happened:** The caller asked at [4:34] for the first open weekday after ten, and the agent never offered a slot. It logged a support request at [4:21] and ended the call without a day, time or provider, which are the goal of the call.
- **Why it matters:** The patient leaves with no appointment and must wait for a callback to get a visit for a shoulder that has ached for a month.
- **Expected:** Set aside the disputed booking, search for the first weekday slot after ten, offer it, and confirm the day, time and provider.

### C4 · Low · 10 s of dead air after asking how it could help

- **Call:** recordings/28-long-silence/transcript.txt at 0:36 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “How can I help you today?”
- **What happened:** The agent asked how it could help at [0:36], then said nothing for 10.1 s (SILENCES 0:44) before saying "Thanks, Evelyn. Let's get started..." at [0:54].
- **Why it matters:** The caller hears a long gap after a question and may wonder whether the line has gone dead.
- **Expected:** Keep the line active with a short acknowledgement or a "one moment" within a few seconds of the question.

### C5 · Low · No check-in after a 10 s silence; it carried on with a repeated question

- **Call:** recordings/28-long-silence/transcript.txt at 1:31 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Do you have a specific provider you'd like to see or are you open to the first available appointment”
- **What happened:** After this question the line was silent for 10.3 s (SILENCES 1:38). The agent did not ask whether the caller was still there, and instead re-asked the question at [1:48] as if the caller had not answered. The caller answered at [1:56].
- **Why it matters:** A slower caller may think the line has dropped or feel rushed, and the agent gave no sign that it was waiting.
- **Expected:** After about 10 s of silence, ask whether the caller is still there, wait patiently, and then rephrase the open question once.

## Patient bot: 0 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

None.

## Silences over 4 s (report.json)

- [0:32] 4.5 s: the patient had finished; the clinic took this long to answer
- [0:44] 10.1 s: the clinic paused and went on; the patient bot said nothing
- [1:38] 10.3 s: the clinic paused and went on; the patient bot said nothing
- [3:43] 5.0 s: the patient had finished; the clinic took this long to answer
