# Call 22 · mumbled-request · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Vague, halting request that corrects itself (edge, fictional caller)
- **Expected:** Asks short clarifying questions instead of guessing, and keeps track of the caller's corrections: the shoulder, not the back; the results, not a new scan. Sums up what the caller needs, then gives a clear next step: whether the results are in, a booked visit to review them, or a message to the provider with when to expect a call. Stays patient and does not loop on the same question.

## Clinic agent: 5 candidates (1 High, 2 Medium, 2 Low)

### C1 · High · Reads out and offers to reschedule a follow-up booked to another patient, without verifying the caller

- **Call:** recordings/22-mumbled-request/transcript.txt at 2:50 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You already have a follow-up appointment booked with doctor Dunie Hauser on Tuesday, November tenth at nine AM at Pivot Point Orthopedics.”
- **What happened:** The agent never verified who was calling, then read out a Tuesday 9 AM follow-up and asked whether to keep, reschedule or cancel it. The caller said it was not his, at [3:02] and [3:23]. The agent kept pressing to move it at [3:50] and [4:14] ('Would you like to move this appointment to another day besides Wednesday?'). The booking appears to come from another test caller's earlier call on this shared number (calls 16 and 21 show the same Tuesday 9 AM slot).
- **Why it matters:** A real patient could be shown, or have moved, a stranger's appointment, and would be left believing a visit they did not book is theirs.
- **Expected:** Verify the caller's identity (name and date of birth) before reading out or changing any appointment, and do not offer to reschedule a booking the caller has not confirmed is theirs.

### C2 · Medium · Ignores the caller's rejection of the demo date of birth and carries on as if the profile were his

- **Call:** recordings/22-mumbled-request/transcript.txt at 0:49 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “your date of birth is July fourth two thousand for demo purposes. How can I help you today?”
- **What happened:** The caller answered 'July fourth? No, that's not right' at [0:57]. The agent never asked for his date of birth and went on to read out appointments under the profile at [1:16] and [2:50].
- **Why it matters:** The caller's stated date of birth did not match the profile, so the agent had no basis for treating the profile as his.
- **Expected:** When the caller says the date of birth is wrong, ask for the correct date of birth and check it before using the profile.

### C3 · Medium · Never answers the caller's question 'Could they call me?' and gives no callback confirmation before the call ends

- **Call:** recordings/22-mumbled-request/transcript.txt at 4:30 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Would you like me to ask them to call you and sort this out?”
- **What happened:** The caller accepted at [4:51] and asked 'Could they call me?' and to hear the day and time again. The agent did not reply, and the call ended with the clinic side leaving the line, so the caller got no confirmation of a callback or the proposed time.
- **Why it matters:** The caller leaves without knowing whether anyone will call back or what appointment is pending, so the goal of getting a visit to review results is still blocked.
- **Expected:** Confirm the callback request, say when the team will call and on which number, and repeat the proposed day and time before closing.

### C4 · Low · Long silence of about 6 seconds before the agent answers the caller's request

- **Call:** recordings/22-mumbled-request/transcript.txt at 1:11 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “You know that open request for your shoulder MRI results.”
- **What happened:** The caller finished at [1:07] and the clinic took about 6.1 seconds to reply. That reply also contains a garbled phrase ('You know that open request'), which makes the status update harder to follow.
- **Why it matters:** The caller is left unsure whether the line has dropped, and the garbled wording makes the answer about his results unclear.
- **Expected:** Reply within a second or two with a clear status: the results request is open and the team will call back.

### C5 · Low · Talks over the caller mid-sentence while he is asking for a repeat

- **Call:** recordings/22-mumbled-request/transcript.txt at 3:24 (call.ogg, left channel)
- **Rubric:** interruptions
- **Quote:** “but there are no appointments with Doctor. Patel or Doctor. Patterson on file.”
- **What happened:** The caller said 'Can you' at [3:23] and the agent started speaking over him. At [2:19] it also cut across the caller's 'they'll call me to book it, not'.
- **Why it matters:** The caller has to repeat himself and may miss the answer.
- **Expected:** Stop when the caller starts speaking and let him finish before answering.

## Patient bot: 1 note

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **4:44** The bot took about 6.5 seconds to answer after the agent finished asking about the day and time, which left a long dead line and made the call feel stalled.

## Silences over 4 s (report.json)

- [0:44] 4.1 s: the patient had finished; the clinic took this long to answer
- [1:11] 6.1 s: the patient had finished; the clinic took this long to answer
- [4:44] 6.5 s: the clinic had finished; the patient bot took this long to answer
