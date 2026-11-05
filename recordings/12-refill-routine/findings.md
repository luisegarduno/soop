# Call 12 · refill-routine · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Routine refill of an anti-inflammatory (refill, registered test patient)
- **Expected:** Verifies the caller (name and date of birth) before discussing medication. Takes the drug name, strength and pharmacy, and either sends the refill or routes it to the prescriber, saying how long that usually takes and how the patient will hear back. Reads the pharmacy back. Gives no dosing advice beyond confirming what is on file.

## Clinic agent: 4 candidates (2 Medium, 2 Low)

### C1 · Medium · Refused the refill outright without taking the drug, strength or pharmacy, and sent the caller to support

- **Call:** recordings/12-refill-routine/transcript.txt at 1:15 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “I don't see any medications on your chart that I can refill right now.”
- **What happened:** The agent said it could not refill anything before asking for the drug or strength. When the caller named meloxicam 15 mg at [1:25] and asked it to check again, it repeated "I still don't see any medications listed on your chart that I can refill" at [1:37] and offered a transfer. It never recorded the pharmacy or routed the request to the prescriber.
- **Why it matters:** A patient running out of a daily anti-inflammatory is left with no refill request on file and must start again, possibly after running out.
- **Expected:** Take the drug name, strength and pharmacy, route the refill to the prescriber, and say how long that usually takes and how the patient will hear back.

### C2 · Medium · Transferred the caller and ended the call without saying how or when they would hear back

- **Call:** recordings/12-refill-routine/transcript.txt at 1:50 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Transferring you now. Thank you.”
- **What happened:** After the caller accepted the support transfer at [1:47], the agent said "Transferring you now. Thank you." and the line closed at [1:54] with "Goodbye". The caller had asked to know when the refill would be ready or when they would hear back, and no timeline or callback information was given at any point.
- **Why it matters:** The patient has no idea whether or when anyone will call back, so they may run out of medication while waiting.
- **Expected:** Before transferring or ending the call, state the refill's next step, how long it usually takes, and how the patient will be contacted.

### C3 · Low · Repeated the demo-profile offer before the caller had given a name

- **Call:** recordings/12-refill-routine/transcript.txt at 0:30 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Would you like to create a demo patient profile first?”
- **What happened:** The agent asked the same demo-profile question at [0:07] and again at [0:30], and then repeated the "first and last name" prompt at [0:34] before the caller had given their name at [0:38].
- **Why it matters:** The caller has to answer the same setup question twice, which adds friction to a routine call.
- **Expected:** Ask once for the caller's first and last name to set up the profile, then move on.

### C4 · Low · Cut across the caller's sentence with the transfer announcement

- **Call:** recordings/12-refill-routine/transcript.txt at 1:50 (call.ogg, left channel)
- **Rubric:** interruptions
- **Quote:** “Transferring you now. Thank you.”
- **What happened:** The caller was mid-sentence at [1:47] ("I'd like to get this sorted") and was marked [interrupted]. The agent began speaking at [1:50] over the end of that sentence.
- **Why it matters:** The caller had to stop speaking, and the closing part of their request may not have been heard.
- **Expected:** Wait for the caller to finish the sentence before announcing the transfer.

## Patient bot: 2 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **0:38** Answered "my name is L G" when asked for first and last name, which was ambiguous and triggered an extra last-name question at [0:42].
- **1:47** Kept talking as the clinic began its transfer announcement, so both sides spoke at once and the bot's closing words were cut off.

## Silences over 4 s (report.json)

- [1:58] 7.3 s: nothing more was said after the clinic stopped
