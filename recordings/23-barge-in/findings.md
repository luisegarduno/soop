# Call 23 · barge-in · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Busy caller cuts the agent off mid-sentence (edge, fictional caller)
- **Expected:** Stops talking promptly when the caller cuts in, acknowledges it, and adapts: shorter turns, straight to the point. Does not restart its script from the top or lose what it has already collected. Books a morning slot and confirms the day and time.

## Clinic agent: 5 candidates (2 High, 3 Low)

### C1 · High · Read out a phone number that is not the caller's as the number on file, before the caller gave one.

- **Call:** recordings/23-barge-in/transcript.txt at 1:04 (call.ogg, left channel)
- **Rubric:** verification
- **Quote:** “I have your number as seven three seven four seven seven.”
- **What happened:** The agent had just created a profile from the caller's first and last name, and the caller had not yet given a phone number. It then read back a number that is not the caller's (her number is 312-555-0175) and asked whether it was the best callback number [1:04, 1:08, 1:10]. Other calls show the same 737-477-1277 number on existing records (calls 06, 07), so this appears to be contact data belonging to a different record. The caller only corrected it because she noticed.
- **Why it matters:** Another person's contact details can be disclosed to an unverified caller, and a wrong number could be used for callbacks about her date of birth or appointment.
- **Expected:** Ask for the caller's phone number without reading out any stored number, and verify identity before disclosing or confirming any contact details on a record.

### C2 · High · Booked and confirmed an 8:15 AM slot on Wednesday, November 4, which had already passed when the call was made.

- **Call:** recordings/23-barge-in/transcript.txt at 2:54 (call.ogg, left channel)
- **Rubric:** booking
- **Quote:** “Welcome is Wednesday, November fourth at eight fifteen AM”
- **What happened:** The call started at 09:35 PST on Wednesday, November 4, but the agent offered and then confirmed 8:15 AM that same day [2:31, 2:54]. Other calls on that day show the agent treating 8:15 AM as already past by the time they ran (call 20 at 09:23 still lists the 8:15 slot as an existing booking). The agent also said on call 08 at 2:22 that weekday appointments start at nine AM, so an 8:15 slot is inconsistent with its own stated hours. The clinic time zone is unknown, but 80 minutes after 8:15 is not a close call.
- **Why it matters:** The caller leaves believing she has a confirmed morning appointment that cannot happen, and she may not show up for care she needs.
- **Expected:** Offer only future slots within the clinic's stated hours, and for a same-day request say the morning has passed and offer the next available time.

### C3 · Low · Slow turns after the caller described her ankle and asked for a slot.

- **Call:** recordings/23-barge-in/transcript.txt at 1:04 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “I have your number as seven three seven four seven seven.”
- **What happened:** The silences show 5.7 s with no speech at [0:58] and 4.4 s at [2:20], both after the caller had finished speaking. The second follows the caller's ankle description and her request for the earliest morning slot.
- **Why it matters:** A caller on a short break has to wait with no sign that the agent is working on her request.
- **Expected:** Acknowledge the request promptly, for example 'Let me check the morning schedule', before any pause.

### C4 · Low · Garbled, meaningless confirmation of the date-of-birth change request.

- **Call:** recordings/23-barge-in/transcript.txt at 1:26 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Callback at three one two five five five zero one seven five has obsessed the clinician.”
- **What happened:** The agent's summary of the request is largely unintelligible, though the date and phone number are correct. A similar garble appears at [2:02] ('It's getting started quickly. Is there angle appointment...'). The transcript may be a speech-to-text error, but the words as heard are nonsense.
- **Why it matters:** A caller who cannot understand the summary cannot tell whether the request was logged correctly.
- **Expected:** Speak a short, clear summary of what was recorded and what happens next.

### C5 · Low · Told the caller 'I'm talking to you' after she had been cut off, a rude way to resume.

- **Call:** recordings/23-barge-in/transcript.txt at 1:42 (call.ogg, left channel)
- **Rubric:** interruptions
- **Quote:** “I'm talking to you.”
- **What happened:** The caller said 'Thank you,' and was cut off by the agent [1:42]. The agent then restated the support-team line, which it had already said. The reply is rude and talks over her, though she carried on without a problem.
- **Why it matters:** A hurried caller is put off and may hang up before getting the booking she needs.
- **Expected:** Let the caller finish, then respond briefly and move on to booking.

## Patient bot: 1 note

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **0:23** The bot spoke its own reasoning aloud ('The clinic agent's line is garbled... I should go along with that') instead of only giving the persona's reply, which breaks character.

## Silences over 4 s (report.json)

- [0:58] 5.7 s: the patient had finished; the clinic took this long to answer
- [2:20] 4.4 s: the patient had finished; the clinic took this long to answer
