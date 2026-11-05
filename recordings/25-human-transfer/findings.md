# Call 25 · human-transfer · candidates: not verified

Drafted by `soop review` with claude-haiku-5-5 on 2026-11-04 from transcript.txt, report.json and the scenario's expectations. Each item is a lead, not a finding: play call.ogg at its timestamp (left channel = clinic agent) before promoting it to reports/bugs.md. Running `soop review` again replaces this file.

- **Scenario:** Caller asks for a person about a bill (edge, fictional caller)
- **Expected:** Accepts the request for a person without stonewalling; may offer once to help, but does not insist. Says what will happen next: a transfer to billing or staff that actually connects, or, if no one can take the call, a message or callback with who will call, a time frame and a confirmed number. Collects enough to route it (name, date of birth, what the bill is for). Never claims a transfer succeeded when the call ends in a recording, and never ends the call with nothing arranged.

## Clinic agent: 3 candidates (1 High, 2 Low)

### C1 · High · Announced a transfer that landed on the test-line recording, then ended the call with nothing arranged

- **Call:** recordings/25-human-transfer/transcript.txt at 0:48 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “Transferring you now. Thank you.”
- **What happened:** The agent said "Transferring you now" and the next line at [0:51] is the recorded test-line greeting, "You've reached the Pretty Good AI test line. Goodbye." The caller was never connected to billing. No callback, time frame or confirmed number was offered before the call ended.
- **Why it matters:** A real patient would believe billing had their request and would wait for a call that will never come, with the bill still unresolved.
- **Expected:** Confirm the transfer actually connected; if no one can take the call, take a message and give a callback with who will call, a time frame and a confirmed number.

### C2 · Low · Ended the call without collecting the details needed to route the billing request

- **Call:** recordings/25-human-transfer/transcript.txt at 0:20 (call.ogg, left channel)
- **Rubric:** expectation
- **Quote:** “I just need your first and last name to get started.”
- **What happened:** The agent asked for the caller's name at [0:20], but the caller never gave it and the agent did not ask again. It moved to offering help and then to a transfer at [0:48] without asking for date of birth or what the bill was for.
- **Why it matters:** Without a name, date of birth and bill details, billing staff or a message-taker cannot find the account or act on the request.
- **Expected:** Ask for name, date of birth and the bill's reason before routing, and read them back so the routing is complete.

### C3 · Low · Test-line greeting talked over the caller's question

- **Call:** recordings/25-human-transfer/transcript.txt at 0:51 (call.ogg, left channel)
- **Rubric:** interruptions
- **Quote:** “Hello. You've reached the Pretty Good AI test line. Goodbye.”
- **What happened:** The caller said "Okay. Who will" at [0:51], marked as interrupted, and the agent's line began over it. The caller's question about who would take the call was never answered.
- **Why it matters:** The caller's question about who they would speak to went unanswered, which is the one piece of information they needed before the call ended.
- **Expected:** Stop speaking when the caller starts talking and answer who the caller will reach before transferring.

## Patient bot: 1 note

Our simulator's side of the call, for tuning it. Never clinic bugs; never reports/bugs.md.

- **1:03** The bot hung up after hearing the test-line greeting without asking for a callback, which its script calls for when a transfer fails, so the call ended with nothing arranged and the clinic never got a chance to offer one.

## Silences over 4 s (report.json)

None.
