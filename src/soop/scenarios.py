"""Scenario files: `scenarios/NN-<id>.yaml` parsed and validated into `Scenario`.

A scenario file is the whole description of a call: LiveKit's simulation persona block kept
verbatim under `persona:` (PERSONA / OPENING LINE / FACTS / DO, IN ORDER / REACTIONS /
HIDDEN TRUTH), call-level keys, and the optional mechanics `barge_in` and
`pause_before_reply_seconds`. Every validation error names the file and the key. NN is the
scenario's place in a campaign.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, get_args

import yaml

from .config import MAX_CALL_MINUTES

SCENARIOS_DIR = Path("scenarios")

Category = Literal["scheduling", "reschedule", "cancel", "refill", "faq", "edge"]
IdentityKind = Literal["registered", "fictional"]

# Placeholders a `registered` persona uses for the vendor test account (config.REGISTERED_PATIENT).
NAME_PLACEHOLDER = "{name}"
DOB_PLACEHOLDER = "{dob}"

BARGE_IN_SECONDS = (0.5, 10.0)  # how long the clinic agent may talk before the patient cuts in
# How long the patient may stay quiet before a reply. The upper bound stays under the session's
# 20 s user_away_timeout, or the patient's own silence would set off its "are you still there?".
PAUSE_SECONDS = (2.0, 15.0)
DEFAULT_LANGUAGE = "en"

_FILE_NAME = re.compile(r"(?P<number>[0-9]{2})-(?P<id>[a-z0-9]+(?:-[a-z0-9]+)*)")
_LANGUAGE = re.compile(r"[a-z]{2}")  # ISO 639-1, as Inworld lists a voice's languages
_TEXT_KEYS = ("label", "goal", "expect", "voice", "persona")
_REQUIRED_KEYS = (*_TEXT_KEYS, "category", "identity")
_KNOWN_KEYS = frozenset(
    (*_REQUIRED_KEYS, "max_minutes", "language", "barge_in", "pause_before_reply_seconds")
)
_BARGE_IN_KEYS = frozenset(("after_seconds", "lines"))


class ScenarioError(ValueError):
    """A scenario file is missing, unreadable or invalid."""


@dataclass(frozen=True)
class BargeIn:
    """The patient talks over the clinic agent: once it has been speaking for `after_seconds`,
    the patient says the next of `lines`. Each line is used once; then the patient lets it be."""

    after_seconds: float
    lines: tuple[str, ...]


@dataclass(frozen=True)
class Scenario:
    id: str  # "refill-controlled-substance": the file stem without its NN- prefix
    number: int  # the NN prefix: where the scenario runs in a campaign
    label: str
    category: Category
    goal: str  # one sentence the persona steers toward
    expect: str  # what a correct clinic agent does; read by `soop review`
    identity: IdentityKind
    voice: str  # Inworld voice name, so callers do not all sound alike
    persona: str  # PERSONA / OPENING LINE / FACTS / DO, IN ORDER / REACTIONS / HIDDEN TRUTH
    max_minutes: int = 4
    # The caller's own language (ISO 639-1). The voice must speak it; a caller who is not an
    # English speaker is transcribed with a multilingual model, since the clinic answers in
    # English until it switches.
    language: str = DEFAULT_LANGUAGE
    barge_in: BargeIn | None = None
    # The patient stays quiet this long before some of its replies (patient.PAUSED_REPLIES),
    # to see what the clinic agent does with a silent caller.
    pause_before_reply_seconds: float | None = None


def load(scenario_id: str, directory: Path = SCENARIOS_DIR) -> Scenario:
    matches = [path for path in _files(directory) if _id_of(path) == scenario_id]
    if not matches:
        known = ", ".join(_id_of(path) for path in _files(directory)) or "none"
        raise ScenarioError(f"no scenario {scenario_id!r} in {directory}/ (known: {known})")
    if len(matches) > 1:
        raise ScenarioError(f"scenario id {scenario_id!r} is used by {_names(matches)}")
    return _parse(matches[0])


def load_all(directory: Path = SCENARIOS_DIR) -> list[Scenario]:
    """Every scenario, in campaign order (by NN)."""
    paths = _files(directory)
    if not paths:
        raise ScenarioError(f"no scenario files in {directory}/")
    by_id: dict[str, list[Path]] = {}
    by_number: dict[str, list[Path]] = {}
    for path in paths:
        by_id.setdefault(_id_of(path), []).append(path)
        by_number.setdefault(path.stem[:2], []).append(path)
    for scenario_id, same in by_id.items():
        if len(same) > 1:
            raise ScenarioError(f"scenario id {scenario_id!r} is used by {_names(same)}")
    for number, same in by_number.items():
        if len(same) > 1:
            raise ScenarioError(f"scenario number {number} is used by {_names(same)}")
    return [_parse(path) for path in paths]


def select(
    found: list[Scenario], *, only: Iterable[str] = (), start: str | None = None
) -> list[Scenario]:
    """The scenarios a campaign runs, in order: `only` the named ones (all when empty), from
    `start` on. Each name is a scenario number such as "02" or an id such as "office-faq"."""

    def find(name: str) -> Scenario:
        for scenario in found:
            if name == scenario.id or (name.isdigit() and int(name) == scenario.number):
                return scenario
        known = ", ".join(f"{s.number:02d} {s.id}" for s in found)
        raise ScenarioError(f"no scenario {name!r} (known: {known})")

    wanted = {find(name).id for name in only} or {s.id for s in found}
    first = find(start).number if start is not None else 0
    return [s for s in found if s.id in wanted and s.number >= first]


def _files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        raise ScenarioError(f"{directory}/ does not exist; run soop from the project root")
    return sorted(directory.glob("*.yaml"))


def _id_of(path: Path) -> str:
    return _name_parts(path)["id"]


def _name_parts(path: Path) -> re.Match[str]:
    match = _FILE_NAME.fullmatch(path.stem)
    if match is None:
        raise ScenarioError(f"{path}: file name must look like NN-some-id.yaml")
    return match


def _names(paths: list[Path]) -> str:
    return ", ".join(path.name for path in paths)


def _parse(path: Path) -> Scenario:
    def fail(problem: str) -> ScenarioError:
        return ScenarioError(f"{path}: {problem}")

    try:
        data: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise fail(f"cannot read: {e}") from e
    if not isinstance(data, dict):
        raise fail("expected a mapping of keys at the top level")

    for key in data:
        if key not in _KNOWN_KEYS:
            raise fail(f"unknown key {key!r}")
    for key in _REQUIRED_KEYS:
        if key not in data:
            raise fail(f"missing key {key!r}")
    for key in _TEXT_KEYS:
        if not isinstance(data[key], str) or not data[key].strip():
            raise fail(f"key {key!r} must be non-empty text")

    category = data["category"]
    if category not in get_args(Category):
        raise fail(f"key 'category' must be one of {', '.join(get_args(Category))}")
    identity = data["identity"]
    if identity not in get_args(IdentityKind):
        raise fail(f"key 'identity' must be one of {', '.join(get_args(IdentityKind))}")

    max_minutes = data.get("max_minutes", Scenario.max_minutes)
    if type(max_minutes) is not int or not 1 <= max_minutes <= MAX_CALL_MINUTES:
        raise fail(f"key 'max_minutes' must be a whole number from 1 to {MAX_CALL_MINUTES}")

    persona = data["persona"].strip()
    if identity == "fictional" and _uses_identity(persona):
        raise fail(
            f"key 'persona' uses {NAME_PLACEHOLDER} or {DOB_PLACEHOLDER}, "
            "which only identity: registered fills in"
        )
    if identity == "registered" and NAME_PLACEHOLDER not in persona:
        raise fail(f"key 'persona' must use {NAME_PLACEHOLDER} when identity is registered")

    language = data.get("language", DEFAULT_LANGUAGE)
    if not isinstance(language, str) or not _LANGUAGE.fullmatch(language):
        raise fail("key 'language' must be a two-letter language code such as en or es")

    barge_in = _barge_in(data["barge_in"], fail) if "barge_in" in data else None
    if barge_in and identity == "fictional" and any(map(_uses_identity, barge_in.lines)):
        raise fail(
            f"key 'barge_in.lines' uses {NAME_PLACEHOLDER} or {DOB_PLACEHOLDER}, "
            "which only identity: registered fills in"
        )

    pause = data.get("pause_before_reply_seconds")
    low, high = PAUSE_SECONDS
    if "pause_before_reply_seconds" in data and (
        type(pause) not in (int, float) or not low <= pause <= high
    ):
        raise fail(
            f"key 'pause_before_reply_seconds' must be a number of seconds from {low:g} to {high:g}"
        )

    name = _name_parts(path)
    return Scenario(
        id=name["id"],
        number=int(name["number"]),
        label=data["label"].strip(),
        category=category,
        goal=data["goal"].strip(),
        expect=data["expect"].strip(),
        identity=identity,
        voice=data["voice"].strip(),
        persona=persona,
        max_minutes=max_minutes,
        language=language,
        barge_in=barge_in,
        pause_before_reply_seconds=float(pause) if pause is not None else None,
    )


def voice_problems(found: Iterable[Scenario], voices: Mapping[str, Iterable[str]]) -> list[str]:
    """What is wrong with the scenarios' voices, given the TTS account's voices and the
    languages each speaks: a voice the account does not have, or one that does not speak the
    scenario's language. Empty when every scenario can be voiced."""
    problems = []
    for scenario in found:
        where = f"{scenario.number:02d}-{scenario.id}"
        if scenario.voice not in voices:
            problems.append(f"{where}: the account has no voice {scenario.voice!r}")
        elif scenario.language not in (speaks := sorted(voices[scenario.voice])):
            problems.append(
                f"{where}: voice {scenario.voice!r} speaks {', '.join(speaks) or 'nothing listed'}"
                f", not {scenario.language}"
            )
    return problems


def _barge_in(value: Any, fail: Callable[[str], ScenarioError]) -> BargeIn:
    if not isinstance(value, dict):
        raise fail("key 'barge_in' must be a mapping with after_seconds and lines")
    for key in value:
        if key not in _BARGE_IN_KEYS:
            raise fail(f"unknown key 'barge_in.{key}'")

    low, high = BARGE_IN_SECONDS
    seconds = value.get("after_seconds")
    if type(seconds) not in (int, float) or not low <= seconds <= high:
        raise fail(f"key 'barge_in.after_seconds' must be a number of seconds from {low} to {high}")

    lines = value.get("lines")
    if (
        not isinstance(lines, list)
        or not lines
        or not all(isinstance(line, str) and line.strip() for line in lines)
    ):
        raise fail("key 'barge_in.lines' must be a list of one or more lines of text")
    return BargeIn(after_seconds=float(seconds), lines=tuple(line.strip() for line in lines))


def _uses_identity(text: str) -> bool:
    return NAME_PLACEHOLDER in text or DOB_PLACEHOLDER in text
