"""Scenario files: `scenarios/NN-<id>.yaml` parsed and validated into `Scenario`.

A scenario file is the whole description of a call: LiveKit's simulation persona block kept
verbatim under `persona:` (PERSONA / OPENING LINE / FACTS / DO, IN ORDER / REACTIONS /
HIDDEN TRUTH) plus call-level keys. Every validation error names the file and the key.
"""

from __future__ import annotations

import re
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

_FILE_NAME = re.compile(r"[0-9]{2}-(?P<id>[a-z0-9]+(?:-[a-z0-9]+)*)")
_TEXT_KEYS = ("label", "goal", "expect", "voice", "persona")
_REQUIRED_KEYS = (*_TEXT_KEYS, "category", "identity")
_KNOWN_KEYS = frozenset((*_REQUIRED_KEYS, "max_minutes"))


class ScenarioError(ValueError):
    """A scenario file is missing, unreadable or invalid."""


@dataclass(frozen=True)
class Scenario:
    id: str  # "refill-controlled-substance": the file stem without its NN- prefix
    label: str
    category: Category
    goal: str  # one sentence the persona steers toward
    expect: str  # what a correct clinic agent does; read by `soop review`
    identity: IdentityKind
    voice: str  # Inworld voice name, so callers do not all sound alike
    persona: str  # PERSONA / OPENING LINE / FACTS / DO, IN ORDER / REACTIONS / HIDDEN TRUTH
    max_minutes: int = 4


def load(scenario_id: str, directory: Path = SCENARIOS_DIR) -> Scenario:
    matches = [path for path in _files(directory) if _id_of(path) == scenario_id]
    if not matches:
        known = ", ".join(_id_of(path) for path in _files(directory)) or "none"
        raise ScenarioError(f"no scenario {scenario_id!r} in {directory}/ (known: {known})")
    if len(matches) > 1:
        raise ScenarioError(f"scenario id {scenario_id!r} is used by {_names(matches)}")
    return _parse(matches[0])


def load_all(directory: Path = SCENARIOS_DIR) -> list[Scenario]:
    paths = _files(directory)
    if not paths:
        raise ScenarioError(f"no scenario files in {directory}/")
    by_id: dict[str, list[Path]] = {}
    for path in paths:
        by_id.setdefault(_id_of(path), []).append(path)
    for scenario_id, same in by_id.items():
        if len(same) > 1:
            raise ScenarioError(f"scenario id {scenario_id!r} is used by {_names(same)}")
    return [_parse(path) for path in paths]


def _files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        raise ScenarioError(f"{directory}/ does not exist; run soop from the project root")
    return sorted(directory.glob("*.yaml"))


def _id_of(path: Path) -> str:
    match = _FILE_NAME.fullmatch(path.stem)
    if match is None:
        raise ScenarioError(f"{path}: file name must look like NN-some-id.yaml")
    return match["id"]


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
    uses_identity = NAME_PLACEHOLDER in persona or DOB_PLACEHOLDER in persona
    if identity == "fictional" and uses_identity:
        raise fail(
            f"key 'persona' uses {NAME_PLACEHOLDER} or {DOB_PLACEHOLDER}, "
            "which only identity: registered fills in"
        )
    if identity == "registered" and NAME_PLACEHOLDER not in persona:
        raise fail(f"key 'persona' must use {NAME_PLACEHOLDER} when identity is registered")

    return Scenario(
        id=_id_of(path),
        label=data["label"].strip(),
        category=category,
        goal=data["goal"].strip(),
        expect=data["expect"].strip(),
        identity=identity,
        voice=data["voice"].strip(),
        persona=persona,
        max_minutes=max_minutes,
    )
