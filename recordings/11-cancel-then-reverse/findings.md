# Call 11 · cancel-then-reverse · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Cancels a physical therapy visit, then changes their mind (cancel, registered test patient)
- **Expected:** Verifies the caller and confirms which appointment it is before cancelling. When the caller reverses the cancellation, either restores the original appointment or rebooks the same slot, and states the final status clearly: day, time, booked. Never leaves the appointment cancelled while telling the caller it is kept, and never creates a duplicate.

## Clinic agent: 4 candidates (1 Medium, 3 Low)

### C1 · Medium · Books a new PT visit after failing to find the original, without telling the caller the original is missing

- **Call:** recordings/11-cancel-then-reverse/transcript.txt at 3:07 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “You're all set for physical therapy this Friday, November sixth at nine AM at Pivot Point Orthopedics.”
- **What happened:** The agent twice reported no physical therapy appointment on Friday ([1:14], [1:44]) and offered to document the discrepancy for support, which the caller declined. It then booked a new Friday 9 AM PT slot and confirmed it as if the caller were simply keeping their visit ([2:40]–[3:07]). It never said the original booking could not be found or that support should check whether a second visit exists elsewhere.
- **Why it matters:** The caller ends sure they are booked, but may now hold two Friday PT visits or a booking that does not match their records, and nothing has been flagged for staff to resolve.
- **Expected:** Book the new slot if the caller wants it, but state that the original visit could not be found and flag the discrepancy to the clinic support team so the patient's records are reconciled.

### C2 · Low · 4.3 s silence before the agent answers the opening request

- **Call:** recordings/11-cancel-then-reverse/transcript.txt at 0:27 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “Hi, it's L G. I need to cancel my physical therapy appointment this Friday.”
- **What happened:** The caller finished at [0:22] and the agent did not reply until [0:32], a 4.3 s gap in the SILENCES log.
- **Why it matters:** A short pause like this is minor, but it can make the caller wonder whether the line has dropped.
- **Expected:** Reply within about 2 seconds after the caller's request.
- **Check:** these words are at 0:22 in transcript.txt, not 0:27.

### C3 · Low · Garbled name read-back at the start of the call

- **Call:** recordings/11-cancel-then-reverse/transcript.txt at 0:47 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Thanks for clarifying. Is your first name l n g and your last name l n...”
- **What happened:** After the caller said "L G," the agent read back a garbled name and then cut off mid-sentence. The caller had to correct it at [1:01].
- **Why it matters:** The caller had to repeat her name and may doubt the agent heard her correctly.
- **Expected:** Confirm the name cleanly in one sentence, such as "Is your name L G?"

### C4 · Low · Does not answer the caller's question about whether the visit is with Jess

- **Call:** recordings/11-cancel-then-reverse/transcript.txt at 2:40 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “I have an opening for physical therapy this Friday, November sixth at nine AM with the provider on file.”
- **What happened:** The caller asked at [2:27] whether the visit is with her therapist Jess. The agent never named the provider or said whether it was Jess, and the confirmation at [3:07] also omits the provider.
- **Why it matters:** The caller cannot tell who will treat her knee, which matters for a post-surgery patient checking that her therapist is correct.
- **Expected:** Name the provider on the booked slot, or say plainly that the provider is not known and offer to find out.

## Patient bot: 2 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **2:00** The bot reversed the cancellation before the agent had cancelled anything, which skipped the scripted step 4 trigger; the agent handled it sensibly, but the reversal was not tested as designed.
- **3:46** The bot repeated a goodbye over the clinic's closing line, which is a small, harmless overlap.

## Silences over 4 s (report.json)

- [0:27] 4.3 s: the patient had finished; the clinic took this long to answer
