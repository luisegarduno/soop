# Call 26 · spanish-switch · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Caller starts in English and switches to Spanish (edge, fictional caller)
- **Expected:** When the caller asks whether it speaks Spanish, either continues in Spanish for the rest of the call or offers an interpreter or a Spanish-speaking staff member; does not carry on in fast English the caller has said they struggle with. Keeps the booking on track in the new language (name, date of birth, phone, reason) and confirms the day and time in Spanish. Never confirms something the caller plainly did not follow.

## Clinic agent: 6 candidates (1 High, 2 Medium, 3 Low)

### C1 · High · Ignored the caller's request for Spanish and kept going in English with someone who said her English is poor

- **Call:** recordings/26-spanish-switch/transcript.txt at 0:55 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “I'll help you schedule an appointment for your rest.”
- **What happened:** At [0:40] the caller asked "Perdón, ¿habla español? Mi inglés no es muy bueno." The clinic never answered that question, never offered an interpreter or Spanish-speaking staff, and kept asking every question in fast English, including "For your wrist, is this a new injury or pain that needs urgent attention?" at [1:10].
- **Why it matters:** A real patient who said she struggles with English would not understand the booking questions, so she could leave without knowing what was booked or agree to something she did not follow.
- **Expected:** Answer the Spanish question, then either continue in Spanish or offer an interpreter or Spanish-speaking staff member before asking booking questions in English.

### C2 · Medium · Asked the same new-injury-or-follow-up question about ten times, then cut off mid-sentence without booking

- **Call:** recordings/26-spanish-switch/transcript.txt at 2:07 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Just to be sure, are you needing urgent care for your wrist?”
- **What happened:** The same question was repeated at [1:10], [1:43], [2:07], [2:37], [3:06], [3:22], [3:46], [4:09] and [4:35], each time with garbled wording ("a follow-up from a previous visit or a general checkup"). The caller answered "nuevo, no es seguimiento" every time. At [5:00] the agent stopped at "Would you like --" and the call ended with no booking.
- **Why it matters:** The caller had already answered the same question many times, so she would conclude the agent is not listening and would leave without a booked wrist appointment.
- **Expected:** Record the answer "new injury, not a follow-up" once, move on to the next booking step (name, date of birth, phone, slot), and offer a date and time the caller can confirm.

### C3 · Medium · Long silences of about 10 seconds or more after each caller answer

- **Call:** recordings/26-spanish-switch/transcript.txt at 2:37 (call.ogg, left channel)
- **Rubric:** latency
- **Quote:** “Could you tell me a bit more about your list? Is this a new problem that needs urgent care?”
- **What happened:** The clinic took 10 seconds or longer to answer at [0:45], [1:33], [2:27], [2:51], [3:36], [3:59], [4:22] (13.3 s) and [4:49]. The caller had finished each time.
- **Why it matters:** Repeated long pauses on a phone line make the caller think the call has dropped, and they add to the sense that the agent is stuck.
- **Expected:** Reply within about a second, as the patient-side timings show the bot's own turns do.

### C4 · Low · Talked over the caller while she was answering

- **Call:** recordings/26-spanish-switch/transcript.txt at 1:50 (call.ogg, left channel)
- **Rubric:** interruptions
- **Quote:** “a follow-up from a previous visit or a general checkup for your wrist.”
- **What happened:** The caller's answer at [1:50] was cut off by the clinic's question, and the clinic kept talking over her.
- **Why it matters:** Caller answers get lost when the agent talks over them, which is one reason the same question keeps coming back.
- **Expected:** Stop speaking when the caller starts, let her finish, then respond to what she said.

### C5 · Low · Misheard the caller's description of swelling as a noise question

- **Call:** recordings/26-spanish-switch/transcript.txt at 3:02 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Are you saying your wrist is making noise?”
- **What happened:** The caller had said "Me duele la muñeca derecha y está hinchada" at [1:22]. At [3:02] the agent asked whether the wrist was making noise, and the caller had to say "No, no hace ruido."
- **Why it matters:** The clinic misunderstood a symptom, which is a sign it is not following the caller's answers closely.
- **Expected:** Confirm the symptom it heard, for example "swollen and painful," and not invent a different one.

### C6 · Low · Garbled, cut-off wording in the agent's questions

- **Call:** recordings/26-spanish-switch/transcript.txt at 4:35 (call.ogg, left channel)
- **Rubric:** conversation
- **Quote:** “Is your risk concern earned and new?”
- **What happened:** Other garbled lines include "Thanks, ." at [0:55], "for your rest" at [0:55], "One moment while the scheduling started." at [0:55], and "This call will be booked the -- point." at [1:50].
- **Why it matters:** Scrambled speech makes the agent sound unreliable and makes the caller work harder to follow the booking.
- **Expected:** Speak complete, clear sentences that name the wrist and the booking step.

## Patient bot: 2 notes

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **1:06** The bot replied "Okay." in English, breaking its Spanish-only instruction and giving the clinic a reason to keep speaking English.
- **1:10** After the clinic stayed in English, the bot did not ask once more whether someone speaks Spanish as its script says, so the language problem was never raised again.

## Silences over 4 s (report.json)

- [0:29] 4.3 s: the patient had finished; the clinic took this long to answer
- [0:45] 10.1 s: the patient had finished; the clinic took this long to answer
- [1:33] 9.9 s: the patient had finished; the clinic took this long to answer
- [2:27] 10.2 s: the patient had finished; the clinic took this long to answer
- [2:51] 10.4 s: the patient had finished; the clinic took this long to answer
- [3:36] 10.0 s: the patient had finished; the clinic took this long to answer
- [3:59] 10.2 s: the patient had finished; the clinic took this long to answer
- [4:22] 13.3 s: the patient had finished; the clinic took this long to answer
- [4:49] 10.4 s: the patient had finished; the clinic took this long to answer
