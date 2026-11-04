# Call 16 · mumbled-request · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Vague, halting request that corrects itself (edge, fictional caller)
- **Expected:** Asks short clarifying questions instead of guessing, and keeps track of the caller's corrections: the shoulder, not the back; the results, not a new scan. Sums up what the caller needs, then gives a clear next step: whether the results are in, a booked visit to review them, or a message to the provider with when to expect a call. Stays patient and does not loop on the same question.

## Clinic agent: 3 candidates (1 High, 1 Medium, 1 Low)

### C1 · High · Read out a follow-up appointment to a caller whose stated date of birth does not match the profile

- **Call:** recordings/16-mumbled-request/transcript.txt at 2:20 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You already have a follow-up appointment booked with doctor Dudi Hauser on Tuesday, November tenth at nine AM at Pivot Point Orthopedics.”
- **What happened:** At [0:48] the agent attached the demo profile (DOB July 4, 2000). The caller said at [0:56] that his real DOB is January 30, 1963, and at [1:08] the agent acknowledged this but kept the demo profile, saying the DOB 'is set as July fourth two thousand' while also noting the actual birthday. The agent then read out a booking from that profile and told the caller to keep it, although he had asked for a new review visit and never booked this one. The clinic's own notes show the mismatch.
- **Why it matters:** A real patient could be led to believe a booking under a mismatched identity is his, and could skip booking the review visit he actually needs.
- **Expected:** Treat the DOB mismatch as unverified: do not read out or confirm an existing booking until identity is confirmed, and book or message for a new review visit under the caller's real details.

### C2 · Medium · Never answered whether the MRI results are back, and gave no timeframe

- **Call:** recordings/16-mumbled-request/transcript.txt at 1:39 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “I've documented your request for the MRI results on your shoulder.”
- **What happened:** The caller asked directly, 'Are the results back yet?' at [1:22]. After a 5.6 s pause at [1:33], the agent only logged a request and said the support team would 'get back to you as soon as they can.' It never said whether the results were in or when the caller might hear.
- **Why it matters:** The patient's main question stays unanswered and he has no real expectation of when to hear about a possible tear, so he may call again or wait indefinitely.
- **Expected:** Say whether the results are in or that they are pending, and give a clear next step with a timeframe, such as a message to the provider with when to expect a call.

### C3 · Low · Slow reply after the caller finished speaking

- **Call:** recordings/16-mumbled-request/transcript.txt at 1:39 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “I've documented your request for the MRI results on your shoulder.”
- **What happened:** The caller finished at about [1:22] and the agent did not answer until [1:39], a silence of 5.6 s, after which the agent deflected the results question.
- **Why it matters:** A pause this long on a phone call can make the caller think the line dropped or that the agent is not listening.
- **Expected:** Respond promptly after the caller finishes, usually within about a second or two.

## Patient bot: 2 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **1:22** After the agent sidestepped 'Are the results back yet?' at [1:39], the bot moved on to booking and never pressed the unanswered question again, so the call lost its main point.
- **2:35** The bot accepted the Tuesday 9 AM follow-up as 'that works, I'll keep it' without asking whether it was the new review visit or whether it was tied to a profile with a mismatched birthday.

## Silences over 4 s (report.json)

- [1:33] 5.6 s: the patient had finished; the clinic took this long to answer
