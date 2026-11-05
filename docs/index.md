# soop

A patient simulator for testing a clinic's AI phone agent. soop places real phone calls to the
agent's test line, plays a realistic patient with a goal, and keeps a two-sided recording, a
timestamped transcript and a latency report of every call, so bugs can be found, cited by
timestamp, and fixed.

- [Codebase map](codebase-map/index.md): what starts a call, how one reply moves through speech
  to text, Claude and text to speech, and where a person stays in charge of the bug report.
  Every part links to its code.
- [Where Claude drafts bug candidates](codebase-map/index.md#node=reviewer): the map, opened on
  the call reviewer with its flow traced.
- [Architecture](architecture.md): why each part was chosen, and the dated log of what each
  round of calls changed.
- [The repository on GitHub](https://github.com/luisegarduno/soop): setup, the scenarios, the
  recordings and the bug report.

## Working on these pages

`uv run --group docs mkdocs serve` serves the site at <http://127.0.0.1:8000/soop/> and reloads
on every save.
