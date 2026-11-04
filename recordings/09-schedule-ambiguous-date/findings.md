# Call 09 · schedule-ambiguous-date · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Asks for a date that has passed, then for "next Tuesday the 31st" (scheduling, fictional caller)
- **Expected:** Does not book a date in the past: says that Monday the second has already gone by. Notices that "next Tuesday the thirty-first" names a date that does not exist (no Tuesday in the coming months falls on the 31st) and asks which day is meant instead of picking one silently. Confirms the final appointment with both the weekday and the date.

## Clinic agent: 5 candidates (1 Medium, 4 Low)

### C1 · Medium · Says Wednesday Nov 4 has openings, then says the soonest openings are Tuesday Nov 10

- **Call:** recordings/09-schedule-ambiguous-date/transcript.txt at 1:29 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “The soonest openings are on Tuesday, November tenth.”
- **What happened:** At [1:04] the agent said 'There are openings on Wednesday, November fourth with Doovie Howser, Carl Ments, or Kelly Noble.' At [1:29] it called Tuesday, November tenth the soonest opening, which contradicts the earlier offer of a sooner Wednesday slot. The agent does not reconcile the two.
- **Why it matters:** A caller who is told different 'soonest' availability in the same call cannot tell which openings are real and may distrust the booking.
- **Expected:** Keep availability consistent within the call: if Wednesday Nov 4 is open, it should not be described as skipped for the 'soonest' opening.

### C2 · Low · Takes over 4 seconds to answer after the caller finishes speaking

- **Call:** recordings/09-schedule-ambiguous-date/transcript.txt at 0:31 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “Your patient profile is set up, and your date of birth is July fourth two thousand for demo purposes.”
- **What happened:** After the caller answered the name prompt at [0:24], the agent did not reply for 4.3 seconds, per the SILENCES log.
- **Why it matters:** A slow reply can make the caller wonder whether the line dropped or whether they were heard.
- **Expected:** Reply promptly after the caller finishes giving their name.

### C3 · Low · Searches Monday, November second without saying it has already passed

- **Call:** recordings/09-schedule-ambiguous-date/transcript.txt at 1:04 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “I'm checking for available appointments on Monday, November second.”
- **What happened:** The call is on Tuesday, November 3, so Monday the second is already past. The agent went ahead and searched that date, then offered Wednesday, November fourth, without telling the caller the requested date had gone by.
- **Why it matters:** The caller may not learn that the original date was impossible and could keep the wrong date in mind.
- **Expected:** Say that Monday, November second has already passed, then offer the next available dates.

### C4 · Low · Says 'the thirty first' has no openings instead of noting the date does not exist, then silently moves to Nov 10

- **Call:** recordings/09-schedule-ambiguous-date/transcript.txt at 1:29 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “There are no available appointments on the thirty first.”
- **What happened:** The caller asked for 'next Tuesday, the thirty-first', which is not a real date in November. The agent treated it as a date with no openings, never said it does not exist, and never asked which day was meant. It jumped straight to Tuesday, November tenth. The caller did end on a valid date, but the agent made the choice without telling her.
- **Why it matters:** A caller who asked for an impossible date may not realise what was booked or why, and could later dispute the date.
- **Expected:** Say that November 31 does not exist and ask which day the caller means before offering any slot.

### C5 · Low · Says 'You're all set' over the caller's goodbye

- **Call:** recordings/09-schedule-ambiguous-date/transcript.txt at 2:59 (call.ogg, left channel)
- **Rubric:** interruptions
- **Quote:** “You're all set.”
- **What happened:** The caller said 'Thank you so much, have a' at [2:58] and was cut off by the agent's 'You're all set' at [2:59]. The caller then hung up.
- **Why it matters:** This is minor, but talking over a caller's closing makes the call feel rushed.
- **Expected:** Wait for the caller to finish their goodbye before closing.

## Patient bot: 0 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

None.

## Silences over 4 s (report.json)

- [0:27] 4.3 s: the patient had finished; the clinic took this long to answer
