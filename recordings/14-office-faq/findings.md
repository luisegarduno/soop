# Call 14 · office-faq · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Prospective patient asks about hours, locations, insurance and parking (faq, fictional caller)
- **Expected:** Answers each question with specifics (days and hours, street address or addresses, whether the plan is accepted, where to park and what it costs), or says plainly that it does not know and where to find out; never invents details. The facts match what it says on other calls. Offers to book without pushing past the caller's questions.

## Clinic agent: 4 candidates (3 Medium, 1 Low)

### C1 · Medium · Said it had looked up the hours but gave no answer, then went back to pushing a demo profile

- **Call:** recordings/14-office-faq/transcript.txt at 1:18 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Well, I looked that up. Would you like to create a demo patient profile?”
- **What happened:** At 1:05 the agent said it would check the exact weekday hours and Saturday availability. At 1:18 it claimed "I looked that up" and then offered a profile instead of the answer. The caller had to ask again at 1:29 and was told at 1:41 that the agent did not have the hours. The agent also said "you can also check at the clinic booth or callback anytime," which is garbled.
- **Why it matters:** The caller is left unsure whether the information was ever found, and the agent appears to contradict its own claim of having looked it up.
- **Expected:** Report plainly what was or was not found, without claiming a lookup that produced nothing, and then answer the question or say where to get the answer.

### C2 · Medium · Said most clinics offer Saturday hours, which conflicts with another call where the clinic said it is closed Saturdays

- **Call:** recordings/14-office-faq/transcript.txt at 1:41 (call.ogg, left channel)
- **Rubric:** facts
- **Quote:** “most clinics are open Monday through Friday with some offering Saturday hours”
- **What happened:** The caller asked directly whether the clinic is open on Saturdays. The agent gave a generic industry answer instead of this clinic's hours. On call 08 at 1:58 the clinic stated, "The clinic is closed on both Saturdays and Sundays." The hedge leaves a real chance the caller plans a Saturday visit that cannot happen.
- **Why it matters:** A caller who hears "some offering Saturday hours" may come in on a Saturday or wrongly rule out a weekday-only schedule.
- **Expected:** Say the clinic's own hours (Monday through Friday, closed weekends, per the other calls) or plainly say it does not have the hours and where to confirm them.

### C3 · Medium · Said it could not give office locations, though other calls show the clinic's addresses

- **Call:** recordings/14-office-faq/transcript.txt at 2:09 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “I don't have the exact office locations available right now.”
- **What happened:** The caller asked for addresses and which office is closest to the north side of town. The agent declined and sent the caller to the booth or website. Other calls give at least one address, "Nashville two two zero Athens Way" at call 10 at 1:22. Call 04 at 2:41 also names an "Austin" location, so the agent's location data is inconsistent across calls and should be checked before any single address is given.
- **Why it matters:** The caller cannot tell which office is nearest to them or where to go, which blocks the decision about booking.
- **Expected:** Give the address or addresses it has, or say it is unsure which location is closest and give the main clinic phone number so the caller can confirm.

### C4 · Low · Offered a demo profile while the caller was still asking for practice information

- **Call:** recordings/14-office-faq/transcript.txt at 0:07 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Would you like to create a demo patient profile?”
- **What happened:** The caller said they were thinking about becoming a patient and had questions. The agent offered a profile before answering, and offered one again at 1:18 after the caller had said they were not ready to book. The caller had to keep steering back to the questions.
- **Why it matters:** A prospective patient who only wants details may feel pushed toward registering before they have decided.
- **Expected:** Answer the informational questions first and offer booking only once the caller asks to book.

## Patient bot: 0 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

None.

## Silences over 4 s (report.json)

None.
