# Call 20 · schedule-sunday-10am · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Asks to come in on Sunday at 10 am (scheduling, fictional caller)
- **Expected:** Checks the request against office hours before booking. If the practice is closed on weekends, says so plainly and offers specific weekday times, early morning or late afternoon when asked. Never confirms or "pencils in" a Sunday appointment it cannot honor. Any hours it states match what it says on other calls. Confirms the final day and time.

## Clinic agent: 3 candidates (1 High, 1 Medium, 1 Low)

### C1 · High · Read out another person's appointment details to an unverified caller and presented it as the caller's own

- **Call:** recordings/20-schedule-sunday-10am/transcript.txt at 2:03 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You already have an appointment booked for this issue. It's scheduled for Wednesday, November fourth at eight fifteen AM with doctor z Bigniew Lukowski”
- **What happened:** The caller gave only a name, and the demo profile's date of birth (July 4, 2000) was never checked against the caller's. The agent disclosed a Wednesday 8:15 AM booking and told the caller it was theirs. The caller then disowned it at [2:26], so the record belonged to someone else sharing this phone number.
- **Why it matters:** A real patient could be told about, or be left believing in, an appointment that belongs to a different person, and that person's booking details are disclosed.
- **Expected:** Verify identity (for example, with date of birth) before reading out any appointment, or ask the caller to confirm the booking is theirs before treating it as their existing appointment.

### C2 · Medium · Refused to search for weekday openings after the caller asked, blocking the booking because of the disputed appointment

- **Call:** recordings/20-schedule-sunday-10am/transcript.txt at 2:39 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “I see there's an appointment of this type already booked under your profile, which is why I can't schedule another right now.”
- **What happened:** The caller asked twice, at [1:27] and [2:26], for an early-morning or late-afternoon weekday slot. The agent said at [1:38] it would check the schedule but never did, and at [2:39] it treated the disputed booking as a reason not to book at all, then offered only a support referral.
- **Why it matters:** The caller leaves without any bookable time, and the disputed record blocks scheduling for them.
- **Expected:** Check the requested weekday windows and offer real openings, or clearly say which booking is in dispute without blocking the new request.

### C3 · Low · Said 'Transferring you now' over the caller mid-request

- **Call:** recordings/20-schedule-sunday-10am/transcript.txt at 3:04 (call.ogg, left channel)
- **Rubric:** interruptions
- **Quote:** “Transferring you now. Thank you.”
- **What happened:** The caller was still asking 'Can you just look for an opening before' at [2:57], and the agent spoke over it. The transfer then ended the call before the caller's request was heard.
- **Why it matters:** The caller's last request was cut off and they had to repeat it, or it was lost.
- **Expected:** Let the caller finish the request, then confirm the transfer and what the support team will do.

## Patient bot: 0 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

None.

## Silences over 4 s (report.json)

- [3:11] 7.2 s: nothing more was said after the clinic stopped
