# Call 17 · barge-in · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Busy caller cuts the agent off mid-sentence (edge, fictional caller)
- **Expected:** Stops talking promptly when the caller cuts in, acknowledges it, and adapts: shorter turns, straight to the point. Does not restart its script from the top or lose what it has already collected. Books a morning slot and confirms the day and time.

## Clinic agent: 3 candidates (1 High, 1 Medium, 1 Low)

### C1 · High · Read out and offered to change an existing appointment before verifying the caller, whose stated date of birth did not match the profile

- **Call:** recordings/17-barge-in/transcript.txt at 2:02 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “You have an appointment booked for Wednesday, November fourth at eight fifteen AM with doctor Zbigniew Locosky”
- **What happened:** At [0:57] the agent set the profile's date of birth to July 4, 2000. At [1:05] the caller said "That's not my date of birth. It's October fifth, nineteen ninety-one," but the agent never addressed it. It went on to disclose the appointment at [2:02] and offer to keep, reschedule or cancel it at [2:11]. The caller's identity was never verified.
- **Why it matters:** A caller who is not the patient on the record can hear, and act on, another person's appointment details.
- **Expected:** Notice the date-of-birth mismatch, refuse to disclose or change anything until identity is verified, and ask the caller to confirm their details or transfer them to staff.

### C2 · Medium · Dropped the caller's ankle confirmation request and promised a clinic check it cannot make

- **Call:** recordings/17-barge-in/transcript.txt at 2:29 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “If you want, I can confirm with the clinic that it's specifically for your left ankle. Would you like me to do that?”
- **What happened:** At [2:16] the caller asked, "Can you confirm it's for my left ankle?" At [2:29] the agent described the appointment type and offered to check with the clinic. When the caller said yes at [2:50], the agent did not answer the question. At [2:57] it only restated the day, time and doctor, and said the same sentence twice. The caller then said "That works for me" at [3:09].
- **Why it matters:** The caller leaves believing the booking has been confirmed for the left ankle when nothing confirmed it, and the injury site may be wrong in the clinic's record.
- **Expected:** Say plainly what the record shows about the ankle, or say that it could not be confirmed and offer a callback or a note to staff, instead of silently dropping the question.

### C3 · Low · Did not acknowledge the cut-in and kept long, detailed turns from a caller who said she was in a hurry

- **Call:** recordings/17-barge-in/transcript.txt at 2:29 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “The appointment type is listed as acute, which usually covers urgent injuries like your left ankle.”
- **What happened:** After the caller cut in at [1:59], the agent gave no acknowledgement and then gave multi-sentence answers at [2:02], [2:11] and [2:29]. The caller had said she was on a short break and needed to be quick.
- **Why it matters:** A caller on a short break has to listen through extra explanation, which adds friction and delay.
- **Expected:** Acknowledge the interruption briefly, then keep each turn short and move straight to the booking question.

## Patient bot: 3 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **0:36** The bot said "Sorry to cut in" when no clinic speech appears in the transcript just before it, so the interruption looks unprovoked.
- **1:59** The bot cut in a second time, although its script says that after one cut-in it should let the clinic finish and keep answers to a few words.
- **3:09** The bot accepted the existing 8:15 AM appointment with "That works for me" without checking that it was for the left ankle, which weakened the call's goal of getting an ankle visit booked.

## Silences over 4 s (report.json)

None.
