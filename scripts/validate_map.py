"""Check the codebase map's data against its contract.

The map at docs/codebase-map/soop-map.json is curated by hand, so nothing but this check keeps
its caps, its references and its `sourceRef` line numbers honest. pytest runs it on every push
(tests/test_codebase_map.py); run it directly while editing the map:

    uv run python scripts/validate_map.py [MAP] [--repo DIR]

A `sourceRef` that pins a line (`path:line`) carries a `sourceMatch`: text that line holds, and
that no other line of the file holds. When code above a pin grows or shrinks, the check names
the line the text is on now, and --emit-pins moves each such pin there, rewriting only the
line numbers in the map's text:

    uv run python scripts/validate_map.py --emit-pins

After adding or removing a logo in icons/, rewrite the list the viewer reads:

    uv run python scripts/validate_map.py --emit-icons

After any change to the map, rewrite the list that the map's page shows without JavaScript
(`--emit-pins --emit-fallback` does both, pins first):

    uv run python scripts/validate_map.py --emit-fallback

It collects every problem instead of stopping at the first, so an author can fix the file in one
pass. Each message names the node, edge or key it is about. Errors fail the check; warnings
(a group of an awkward size, fewer integrations than external domains, a domain with no icon)
do not.

Stdlib only, so it runs with no project dependencies installed.
"""

from __future__ import annotations

import argparse
import errno
import html
import json
import re
import sys
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import quote

DEFAULT_MAP = Path("docs/codebase-map/soop-map.json")
# The node kinds, and the heading each gets in the page's list, in the list's order.
KIND_HEADINGS = {
    "entry": "Entry points",
    "cron": "Scheduled jobs",
    "agent": "Agents",
    "model": "Models",
    "tool": "Tools",
    "service": "Services",
    "store": "Stores",
    "external": "External systems",
}
NODE_KINDS = tuple(KIND_HEADINGS)
EDGE_KINDS = ("calls", "reads", "writes", "triggers")

TOP_KEYS = ("version", "project", "stats", "topModels", "topTools", "topIntegrations", "graph")
PROJECT_KEYS = ("name", "slug", "tagline", "iconDomain", "date")
PROJECT_REQUIRED = ("name", "slug", "date")
STATS_KEYS = ("agents", "models", "tools", "integrations")
TOP_LIST_KEYS = ("id", "label", "domain", "nodes")
TOP_LIST_CAPS = {"topModels": 3, "topTools": 10, "topIntegrations": 10}
NODE_KEYS = ("id", "label", "kind", "sub", "domain", "group", "detail", "sourceRef", "sourceMatch")
NODE_REQUIRED = ("id", "label", "kind")
EDGE_KEYS = ("from", "to", "kind", "label")
EDGE_REQUIRED = ("from", "to")

MAX_NODES = 60
MAX_EDGES = 120
MAX_GROUPS = 24
GROUP_SIZE = (2, 6)  # outside this range is allowed, but reads poorly
PROJECT_CAPS = {"name": 48, "slug": 48, "tagline": 80}
NODE_CAPS = {
    "label": 28,
    "sub": 40,
    "group": 24,
    "detail": 200,
    "sourceRef": 120,
    "sourceMatch": 80,
}
EDGE_CAPS = {"label": 24}

# The stats tile that each of these node kinds is counted into.
COUNTED_KINDS = {"agents": "agent", "models": "model", "tools": "tool"}
# Which kind of node a header list's ids must name. topIntegrations ids are free.
TOP_LIST_KINDS = {"topModels": "model", "topTools": "tool"}

# GitHub renders Markdown, so a line anchor needs ?plain=1 to land on the source line. ASCII
# and anchored at the very end, like the viewer's /\.(md|markdown)$/i.
_MARKDOWN = re.compile(r"\.(?:md|markdown)\Z", re.ASCII | re.IGNORECASE)

# Node and header-entry ids: plain words, so no id can pass for the viewer's own names.
_ID = re.compile(r"[a-z0-9]+(?:[_-][a-z0-9]+)*")
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")
# The line is ASCII digits only, as GitHub's #L anchor needs, and bounded so int() stays cheap.
# A longer or non-ASCII digit run is not a line number, so the whole value is taken as the path.
_SOURCE_REF = re.compile(r"(?P<path>.+?)(?::(?P<line>[0-9]{1,9}))?", re.DOTALL)


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _is_count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _control(text: str) -> str | None:
    """The first control character in `text` (a line break, tab, NUL...), or None."""
    return next((char for char in text if unicodedata.category(char) == "Cc"), None)


@dataclass(frozen=True)
class _Pin:
    """Where a `sourceRef` points: an existing file or directory inside the repository."""

    path: Path  # resolved
    relative: str  # as written, without the line
    line: int | None


def _locate(repo: Path, ref: str) -> _Pin | str:
    """The file or directory `ref` names, or why it names none, worded to follow "sourceRef X"."""
    # Before any filesystem call: a line break or NUL is never part of a repo path.
    if _control(ref) is not None:
        return "contains a control character"
    match = _SOURCE_REF.fullmatch(ref)
    if match is None:  # cannot happen once control characters are out; never crash on it
        return "is not a path or path:line"
    relative, line_text = match["path"], match["line"]
    if Path(relative).is_absolute():
        return "must be a path inside the repository, not an absolute one"
    # A plain path is the same path to the browser, which drops dot segments, and to this check.
    if any(part in ("", ".", "..") for part in relative.removesuffix("/").split("/")):
        return "is not a plain path (it has a '.', '..' or empty segment)"
    try:
        root = repo.resolve()
        path = (root / relative).resolve()
        if not path.is_relative_to(root):  # a symlink can still lead out
            return "leaves the repository"
        if not path.exists():
            return "does not exist"
        is_dir = path.is_dir()
    except (OSError, ValueError) as e:
        if isinstance(e, OSError) and e.errno == errno.ENAMETOOLONG:
            return "does not exist"  # no file can have that name
        reason = e.strerror if isinstance(e, OSError) and e.strerror else str(e)
        return f"cannot be looked up ({reason})"
    if is_dir and line_text is not None:
        return "names a directory, which takes no line"
    if not is_dir and relative.endswith("/"):
        return "ends in / but names a file"
    return _Pin(path, relative, int(line_text) if line_text is not None else None)


def _read_lines(path: Path) -> list[str] | str:
    """The file's lines, or why it cannot be read as text."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return str(e)
    lines = text.split("\n")
    if text.endswith("\n"):
        lines.pop()
    return lines


def _holding(lines: list[str], match: str) -> list[int]:
    """The numbers of the lines that contain `match`."""
    return [number for number, line in enumerate(lines, 1) if match in line]


def _numbers(numbers: list[int]) -> str:
    shown = ", ".join(str(number) for number in numbers[:5])
    return shown + ", ..." if len(numbers) > 5 else shown


def lights(entry: dict[str, Any], nodes: list[dict[str, Any]]) -> list[str]:
    """The ids of the nodes a header entry lights when hovered, as the viewer resolves it.

    Its `nodes` when it has them; else its id, when that names a node; else every node that
    shares its domain.
    """
    ids = [node.get("id") for node in nodes]
    if isinstance(entry.get("nodes"), list):
        return [node_id for node_id in entry["nodes"] if node_id in ids]
    if entry.get("id") in ids:
        return [entry["id"]]
    domain = entry.get("domain")
    return [node["id"] for node in nodes if domain and node.get("domain") == domain]


class _Checker:
    """One validation run. Methods add to `report`; none of them raises."""

    def __init__(self, repo: Path, icons: Path) -> None:
        self.repo = repo
        self.icons = icons
        self.report = Report()
        self.files: dict[Path, list[str] | str] = {}  # many nodes pin the same file

    def error(self, where: str, problem: str) -> None:
        self.report.errors.append(f"{where}: {problem}" if where else problem)

    def warn(self, where: str, problem: str) -> None:
        self.report.warnings.append(f"{where}: {problem}" if where else problem)

    # --- Shared field checks ---

    def keys(
        self, where: str, data: dict[str, Any], allowed: tuple[str, ...], required: tuple[str, ...]
    ) -> None:
        for key in data:
            if key not in allowed:
                self.error(where, f"unknown key {key!r}")
        for key in required:
            if key not in data:
                self.error(where, f"missing key {key!r}")

    def text(
        self, where: str, data: dict[str, Any], key: str, cap: int | None = None
    ) -> str | None:
        """The value of an optional text key, or None when absent or wrong; checks its cap.

        Text holds no control character: a blank line in a detail would end the raw HTML block
        of the page's list. source_ref() reports those in a sourceRef, showing the value.
        """
        if key not in data:
            return None
        value = data[key]
        if not isinstance(value, str) or not value.strip():
            self.error(where, f"{key} must be non-empty text")
            return None
        if cap is not None and len(value) > cap:
            self.error(where, f"{key} is {len(value)} characters (max {cap})")
        char = _control(value)
        if char is not None and key != "sourceRef":
            self.error(where, f"{key} contains a control character (U+{ord(char):04X})")
        return value

    def plain_id(self, where: str, value: str | None) -> None:
        if value is not None and not _ID.fullmatch(value):
            self.error(where, f"id {value!r} must be lowercase letters and digits joined by _ or -")

    def domain(self, where: str, data: dict[str, Any], key: str = "domain") -> str | None:
        value = self.text(where, data, key)
        if value is None:
            return None
        if not _HOST.fullmatch(value):
            self.error(where, f"{key} {value!r} must be a bare host name such as claude.ai")
            return None
        return value

    # --- Rule 1 and 2: the top level ---

    def top(self, doc: dict[str, Any]) -> None:
        for key in doc:
            if key not in TOP_KEYS:
                self.error("", f"unknown top-level key {key!r}")
        for key in TOP_KEYS:
            if key not in doc:
                self.error("", f"missing top-level key {key!r}")
        if "version" in doc and (doc["version"] != 1 or isinstance(doc["version"], bool)):
            self.error("", f"version is {doc['version']!r} (must be 1)")

    def project(self, project: object) -> list[str]:
        """Checks `project`; returns its icon domain as a list (empty when there is none)."""
        if not isinstance(project, dict):
            self.error("", "project must be an object")
            return []
        self.keys("project", project, PROJECT_KEYS, PROJECT_REQUIRED)
        for key, cap in PROJECT_CAPS.items():
            self.text("project", project, key, cap)
        slug = project.get("slug")
        if isinstance(slug, str) and not _SLUG.fullmatch(slug):
            self.error("", f"project.slug {slug!r} must be lowercase words joined by dashes")
        made = self.text("project", project, "date")
        if made is not None:
            try:
                ok = bool(_DATE.fullmatch(made)) and date.fromisoformat(made) is not None
            except ValueError:
                ok = False
            if not ok:
                self.error("", f"project.date {made!r} is not a real date (YYYY-MM-DD)")
        icon_domain = self.domain("project", project, "iconDomain")
        return [icon_domain] if icon_domain else []

    def stats(self, stats: object) -> dict[str, int]:
        """Checks `stats`; returns the tiles that are whole numbers."""
        if not isinstance(stats, dict):
            self.error("", "stats must be an object")
            return {}
        self.keys("stats", stats, STATS_KEYS, STATS_KEYS)
        good = {}
        for key in STATS_KEYS:
            if key in stats:
                if _is_count(stats[key]):
                    good[key] = stats[key]
                else:
                    self.error("", f"stats.{key} must be a whole number ≥ 0")
        return good

    def top_list(self, name: str, entries: object) -> list[dict[str, Any]]:
        """Checks one header list; returns its well-formed entries with their index."""
        if not isinstance(entries, list):
            self.error("", f"{name} must be a list")
            return []
        cap = TOP_LIST_CAPS[name]
        if len(entries) > cap:
            self.error("", f"{name} has {len(entries)} entries (max {cap})")
        good = []
        for index, entry in enumerate(entries):
            where = f"{name}[{index}]"
            if not isinstance(entry, dict):
                self.error(where, "must be an object")
                continue
            self.keys(where, entry, TOP_LIST_KEYS, ("id", "label"))
            entry_id = self.text(where, entry, "id")
            self.plain_id(where, entry_id)
            self.text(where, entry, "label")
            domain = self.domain(where, entry)
            picked = self.node_list(where, entry["nodes"]) if "nodes" in entry else None
            good.append(
                {
                    "index": index,
                    "id": entry_id,
                    "domain": domain,
                    "nodes": picked,
                    "has": {key for key in ("domain", "nodes") if key in entry},
                }
            )
        return good

    def node_list(self, where: str, value: object) -> list[str] | None:
        """Checks a header entry's `nodes`; returns its ids, or None when it is not a list."""
        if not isinstance(value, list):
            self.error(where, "nodes must be a list of node ids")
            return None
        if not value:
            self.error(where, "nodes must name at least one node")
        ids = []
        for index, item in enumerate(value):
            if isinstance(item, str) and item.strip():
                ids.append(item)
            else:
                self.error(where, f"nodes[{index}] must be a node id")
        for node_id, count in Counter(ids).items():
            if count > 1:
                self.error(where, f"nodes lists {node_id!r} {count} times")
        return ids

    # --- Rules 1 to 4: nodes and edges ---

    def nodes(self, nodes: list[object]) -> list[dict[str, Any]]:
        """Checks each node on its own; returns the ones with a usable id."""
        if not 1 <= len(nodes) <= MAX_NODES:
            self.error("", f"the map has {_plural(len(nodes), 'node')} (1 to {MAX_NODES})")
        good = []
        for index, node in enumerate(nodes):
            if not isinstance(node, dict):
                self.error(f"graph.nodes[{index}]", "must be an object")
                continue
            node_id = node.get("id")
            if isinstance(node_id, str) and node_id.strip():
                where = f"node {node_id!r}"
            else:  # no id to name it by, so locate it by position
                where = f"graph.nodes[{index}]"
            self.keys(where, node, NODE_KEYS, NODE_REQUIRED)
            node_id = self.text(where, node, "id")
            self.plain_id(where, node_id)
            values = {key: self.text(where, node, key, cap) for key, cap in NODE_CAPS.items()}
            kind = self.text(where, node, "kind")
            if kind is not None and kind not in NODE_KINDS:
                self.error(where, f"kind {kind!r} must be one of {', '.join(NODE_KINDS)}")
                kind = None
            domain = self.domain(where, node)
            if node_id is not None:
                good.append(
                    {
                        **node,
                        "kind": kind,
                        "domain": domain,
                        "sourceMatch": values["sourceMatch"],
                        "where": where,
                    }
                )
        return good

    def unique_ids(self, nodes: list[dict[str, Any]]) -> None:
        for node_id, count in Counter(node["id"] for node in nodes).items():
            if count > 1:
                self.error(f"node {node_id!r}", f"id is used by {count} nodes")

    def edges(self, edges: list[object], ids: set[str]) -> None:
        if len(edges) > MAX_EDGES:
            self.error("", f"the map has {len(edges)} edges (max {MAX_EDGES})")
        seen: Counter[tuple[str, str, str | None]] = Counter()
        for index, edge in enumerate(edges):
            if not isinstance(edge, dict):
                self.error(f"graph.edges[{index}]", "must be an object")
                continue
            ends = edge.get("from"), edge.get("to")
            if all(isinstance(end, str) for end in ends):
                where = f"edge {ends[0]!r} -> {ends[1]!r}"
            else:
                where = f"graph.edges[{index}]"
            self.keys(where, edge, EDGE_KEYS, EDGE_REQUIRED)
            source = self.text(where, edge, "from")
            target = self.text(where, edge, "to")
            kind = self.text(where, edge, "kind")
            if kind is not None and kind not in EDGE_KINDS:
                self.error(where, f"kind {kind!r} must be one of {', '.join(EDGE_KINDS)}")
            self.text(where, edge, "label", EDGE_CAPS["label"])
            for key, end in (("from", source), ("to", target)):
                if end is not None and end not in ids:
                    self.error(where, f"{key!r} names no node")
            if source is not None and source == target:
                self.error(where, "an edge may not point at its own node")
            if source is not None and target is not None:
                seen[(source, target, kind)] += 1
        for (source, target, kind), count in seen.items():
            if count > 1:
                self.error(
                    f"edge {source!r} -> {target!r} ({kind or 'no kind'})",
                    f"listed {count} times",
                )

    # --- Rule 5: groups ---

    def groups(self, nodes: list[dict[str, Any]]) -> None:
        sizes = Counter(node["group"] for node in nodes if isinstance(node.get("group"), str))
        if len(sizes) > MAX_GROUPS:
            self.error("", f"the map has {len(sizes)} groups (max {MAX_GROUPS})")
        low, high = GROUP_SIZE
        for name, size in sizes.items():
            if not low <= size <= high:
                self.warn(
                    "", f"group {name!r} has {_plural(size, 'node')} ({low} to {high} reads best)"
                )

    # --- Rule 6: sourceRef and sourceMatch ---

    def source_ref(self, where: str, ref: str, match: str | None) -> None:
        """A pin names a real path inside the repository. A pinned line holds the node's
        sourceMatch, which no other line of the file holds, so --emit-pins can move the pin."""
        shown = f"sourceRef {ref!r}"
        pin = _locate(self.repo, ref)
        if isinstance(pin, str):
            self.error(where, f"{shown} {pin}")
            return
        if pin.line is None:
            if match is not None:
                self.error(
                    where, f"sourceMatch {match!r} needs a sourceRef with a line (path:line)"
                )
            return
        if match is None:
            self.error(where, f"{shown} pins a line, so the node needs a sourceMatch")
        if pin.path not in self.files:
            self.files[pin.path] = _read_lines(pin.path)
        lines = self.files[pin.path]
        if isinstance(lines, str):
            self.error(where, f"{shown} cannot be read as text: {lines}")
            return
        if pin.line < 1:
            self.error(where, f"{shown}: line numbers start at 1")
            return
        past_end = pin.line > len(lines)
        if match is None:
            if past_end:
                self.error(where, f"{shown} is past the end of the file ({len(lines)} lines)")
            return
        found = _holding(lines, match)
        if not past_end and match in lines[pin.line - 1]:
            if len(found) > 1:
                self.error(
                    where,
                    f"sourceMatch {match!r} is on {len(found)} lines of {pin.relative} "
                    f"({_numbers(found)}); pick text that is on one line",
                )
            return
        if past_end:
            problem = f"is past the end of the file ({len(lines)} lines), so it no longer holds"
        else:
            problem = "no longer holds"
        if len(found) == 1:
            now = f"it is on line {found[0]}; run validate_map.py --emit-pins"
        elif not found:
            now = "it is on no line of the file"
        else:
            now = f"it is on lines {_numbers(found)}; pick a sourceMatch that is on one line"
        self.error(where, f"{shown} {problem} {match!r} ({now})")

    # --- Rule 7: stats ---

    def counts(self, stats: dict[str, int], nodes: list[dict[str, Any]]) -> None:
        kinds = Counter(node["kind"] for node in nodes)
        for key, kind in COUNTED_KINDS.items():
            if key in stats and stats[key] != kinds[kind]:
                self.error(
                    "",
                    f"stats.{key} is {stats[key]} but the map has "
                    f"{_plural(kinds[kind], kind + ' node')}",
                )
        external = {node["domain"] for node in nodes if node["kind"] == "external"} - {None}
        if "integrations" in stats and stats["integrations"] < len(external):
            self.warn(
                "",
                f"stats.integrations is {stats['integrations']} but external nodes name "
                f"{_plural(len(external), 'domain')}",
            )

    # --- Rule 8: icons ---

    def icon_warnings(self, domains: list[str]) -> None:
        for domain in dict.fromkeys(domains):  # each once, in order of first use
            if not any((self.icons / f"{domain}{suffix}").is_file() for suffix in (".svg", ".png")):
                self.warn("", f"no icon for domain {domain!r} (icons/{domain}.svg or .png)")

    # --- Rule 9: header lists name real nodes and light some ---

    def top_ids(
        self, name: str, entries: list[dict[str, Any]], nodes: list[dict[str, Any]]
    ) -> None:
        kind = TOP_LIST_KINDS[name]
        ids = {node["id"] for node in nodes if node["kind"] == kind}
        for entry in entries:
            if entry["id"] is not None and entry["id"] not in ids:
                self.error(f"{name}[{entry['index']}]", f"id {entry['id']!r} names no {kind} node")

    def top_lights(
        self, name: str, entries: list[dict[str, Any]], nodes: list[dict[str, Any]]
    ) -> None:
        """Hovering an entry lights its `nodes`, else the node its id names, else every node
        with its domain. Each entry must light something."""
        ids = {node["id"] for node in nodes}
        for entry in entries:
            where = f"{name}[{entry['index']}]"
            if "nodes" in entry["has"]:  # a broken list has its own errors
                for node_id in entry["nodes"] or []:
                    if node_id not in ids:
                        self.error(where, f"nodes names {node_id!r}, which is no node")
                continue
            if entry["id"] is None or ("domain" in entry["has"] and entry["domain"] is None):
                continue  # already an error
            if lights(entry, nodes):
                continue
            if entry["domain"] is None:
                why = "its id names no node and it has no domain"
            else:
                why = f"its id names no node and no node has the domain {entry['domain']!r}"
            self.error(where, f'lights nothing on the map ({why}; add "nodes")')

    # --- The whole document ---

    def run(self, doc: object) -> Report:
        if not isinstance(doc, dict):
            self.error("", "the map must be a JSON object")
            return self.report
        self.top(doc)
        domains = self.project(doc["project"]) if "project" in doc else []
        stats = self.stats(doc["stats"]) if "stats" in doc else {}
        tops = {}
        for name in TOP_LIST_CAPS:
            if name in doc:
                tops[name] = self.top_list(name, doc[name])
                domains += [entry["domain"] for entry in tops[name] if entry["domain"]]

        graph = doc.get("graph")
        if "graph" in doc and not isinstance(graph, dict):
            self.error("", "graph must be an object")
        if not isinstance(graph, dict):
            self.icon_warnings(domains)
            return self.report
        self.keys("graph", graph, ("nodes", "edges"), ("nodes", "edges"))
        nodes, edges = graph.get("nodes"), graph.get("edges")
        if "nodes" in graph and not isinstance(nodes, list):
            self.error("", "graph.nodes must be a list")
        if "edges" in graph and not isinstance(edges, list):
            self.error("", "graph.edges must be a list")
        if not isinstance(nodes, list):  # every later rule needs the nodes
            self.icon_warnings(domains)
            return self.report

        good = self.nodes(nodes)
        self.unique_ids(good)
        if isinstance(edges, list):
            self.edges(edges, {node["id"] for node in good})
        self.groups(good)
        for node in good:
            ref, match = node.get("sourceRef"), node["sourceMatch"]
            if isinstance(ref, str) and ref.strip():
                self.source_ref(node["where"], ref, match)
            elif match is not None and "sourceRef" not in node:
                self.error(node["where"], "sourceMatch needs a sourceRef with a line (path:line)")
        self.counts(stats, good)
        domains += [node["domain"] for node in good if node["domain"]]
        self.icon_warnings(domains)
        for name, entries in tops.items():
            if name in TOP_LIST_KINDS:
                self.top_ids(name, entries, good)
            self.top_lights(name, entries, good)
        return self.report


def validate(doc: object, *, repo: Path, icons: Path) -> Report:
    """Every contract rule. `repo` resolves sourceRef; `icons` is the map's icons/ directory."""
    return _Checker(repo, icons).run(doc)


ICON_SUFFIXES = (".svg", ".png")  # in order of preference when a domain has both


def icon_manifest(icons: Path) -> str:
    """The text of icons/manifest.json: each domain with a logo, mapped to its file name.

    The viewer reads it so that it never requests a logo that is not there. A missing icons/
    directory gives an empty object.
    """
    files: dict[str, str] = {}
    if icons.is_dir():
        for suffix in reversed(ICON_SUFFIXES):  # the preferred suffix is written last and wins
            for path in icons.glob(f"*{suffix}"):
                if path.is_file():
                    files[path.name.removesuffix(suffix)] = path.name
    return json.dumps(dict(sorted(files.items())), indent=2) + "\n"


FALLBACK_START = "<!-- map-fallback:start -->"
FALLBACK_END = "<!-- map-fallback:end -->"
_DATA_REPO = re.compile(r"""\bdata-repo=(?:"([^"]*)"|'([^']*)')""")


class FallbackError(Exception):
    """The page beside the map cannot take the list (no markers, or no data-repo)."""


def code_url(repo: str, ref: str) -> str:
    """The code link for a `sourceRef`, exactly as the viewer builds it: codeUrl() in
    docs/codebase-map/links.js.

    `repo` is a `/blob/<branch>/` address. `path:N` becomes `path#LN`, with `?plain=1` before it
    for Markdown, which GitHub would otherwise render without line anchors. A directory (a path
    ending in `/`) swaps the first `/blob/` for `/tree/`. Each segment is encoded as JavaScript's
    encodeURIComponent() does, and nothing is resolved. tests/fixtures/code_urls.json holds the
    cases both sides are tested against.
    """
    match = _SOURCE_REF.fullmatch(ref)
    path, line = (match["path"], match["line"]) if match else (ref, None)
    base = repo if repo.endswith("/") else repo + "/"
    if path.endswith("/"):
        base = base.replace("/blob/", "/tree/", 1)
    url = base + "/".join(quote(segment, safe="!*'()") for segment in path.split("/"))
    if line is None:
        return url
    if _MARKDOWN.search(path):
        url += "?plain=1"
    return f"{url}#L{line}"


def fallback_html(doc: dict[str, Any], repo: str) -> str:
    """The no-JavaScript list of every node, grouped by kind, as one block with no blank lines.

    Python-Markdown passes a block of raw HTML through untouched only while it has no blank line.
    """

    def text(value: object) -> str:  # quotes need escaping only inside an attribute
        return html.escape(str(value), quote=False)

    name = text(doc.get("project", {}).get("name", "this project"))
    lines = [
        f"<p>This page is an interactive map of {name} and needs JavaScript. "
        "The same parts as a list:</p>"
    ]
    nodes = doc["graph"]["nodes"]
    for kind, heading in KIND_HEADINGS.items():
        members = [node for node in nodes if node.get("kind") == kind]
        if not members:
            continue
        lines += [f"<h2>{heading}</h2>", "<ul>"]
        for node in members:
            label = text(node["label"])
            if node.get("sourceRef"):
                href = html.escape(code_url(repo, node["sourceRef"]))
                label = f'<a href="{href}">{label}</a>'
            if node.get("sub"):
                label += f" ({text(node['sub'])})"
            if node.get("detail"):
                label += f": {text(node['detail'])}"
            lines.append(f"<li>{label}</li>")
        lines.append("</ul>")
    return "\n".join(lines)


def with_fallback(page: str, doc: dict[str, Any]) -> str:
    """`page` (the map's index.md) with the list between its fallback markers rewritten.

    The repository address comes from the page's own `data-repo`. Raises FallbackError when the
    markers or `data-repo` are missing.
    """
    start, end = page.find(FALLBACK_START), page.find(FALLBACK_END)
    if start < 0 or end < 0 or end < start:
        raise FallbackError(
            f"no {FALLBACK_START} ... {FALLBACK_END} markers to write the list between"
        )
    found = _DATA_REPO.search(page)
    if found is None or not (found[1] or found[2] or "").strip():
        raise FallbackError("no data-repo address to link the list to the code")
    repo = html.unescape(found[1] if found[1] is not None else found[2]).strip()
    head = page[: start + len(FALLBACK_START)]
    return f"{head}\n{fallback_html(doc, repo)}\n{page[end:]}"


@dataclass
class Repin:
    text: str  # the map's text with each moved line number rewritten
    moved: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)


def repin(text: str, doc: object, repo: Path) -> Repin:
    """`text`, the map as written, with every line pin moved to the one line holding its
    sourceMatch.

    Only the number in each moved `"sourceRef": "<path:line>"` changes, so the hand formatting
    stays. A pin whose sourceMatch is on no line or on several is left for the check to report,
    and one whose `"sourceRef": ...` text is not in the map exactly once is refused.
    """
    result = Repin(text)
    graph = doc.get("graph") if isinstance(doc, dict) else None
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    edits = []  # (start, end, replacement) in the original text, so no edit shifts another
    for node in nodes if isinstance(nodes, list) else []:
        if not isinstance(node, dict):
            continue
        ref, match = node.get("sourceRef"), node.get("sourceMatch")
        if not (isinstance(ref, str) and isinstance(match, str) and match.strip()):
            continue
        pin = _locate(repo, ref)
        if isinstance(pin, str) or pin.line is None:
            continue
        lines = _read_lines(pin.path)
        found = _holding(lines, match) if isinstance(lines, list) else []
        if len(found) != 1 or found[0] == pin.line:
            continue
        old = f'"sourceRef": {json.dumps(ref, ensure_ascii=False)}'
        new = f'"sourceRef": {json.dumps(f"{pin.relative}:{found[0]}", ensure_ascii=False)}'
        where = f"node {node.get('id')!r}"
        count = text.count(old)
        if count != 1:
            result.refused.append(
                f"{where}: cannot move {ref!r} to line {found[0]}: the text {old} is in the map "
                f"{_plural(count, 'time')}, not once; edit it by hand"
            )
            continue
        start = text.index(old)
        edits.append((start, start + len(old), new))
        result.moved.append(f"{where}: moved {ref!r} to line {found[0]}")
    for start, end, new in sorted(edits, reverse=True):
        result.text = result.text[:start] + new + result.text[end:]
    return result


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = Counter(key for key, _ in pairs)
    repeated = [key for key, count in keys.items() if count > 1]
    if repeated:
        raise ValueError(f"key {repeated[0]!r} appears twice in one object")
    return dict(pairs)


def main(argv: list[str] | None = None) -> int:
    """`validate_map.py [MAP] [--repo DIR] [--emit-pins] [--emit-fallback] | --emit-icons`:
    print each problem, return 1 on any error. `--emit-icons` instead rewrites icons/manifest.json
    beside the map. `--emit-pins` first moves each drifted line pin in the map file to the line
    its sourceMatch is on now. `--emit-fallback` validates, then rewrites the no-JavaScript list
    in the index.md beside the map."""
    parser = argparse.ArgumentParser(description="Check the codebase map against its contract.")
    parser.add_argument(
        "map", nargs="?", type=Path, default=DEFAULT_MAP, help=f"default: {DEFAULT_MAP}"
    )
    parser.add_argument(
        "--repo", type=Path, default=Path("."), help="where sourceRef paths start (default: .)"
    )
    parser.add_argument(
        "--emit-icons",
        action="store_true",
        help="write icons/manifest.json beside the map from the logos in icons/, then stop",
    )
    parser.add_argument(
        "--emit-pins",
        action="store_true",
        help="before the check, move each line pin to the line that holds its sourceMatch",
    )
    parser.add_argument(
        "--emit-fallback",
        action="store_true",
        help="after a clean check, rewrite the no-JavaScript list in the index.md beside the map",
    )
    args = parser.parse_args(argv)
    if args.emit_icons and (args.emit_pins or args.emit_fallback):
        parser.error("--emit-icons is a separate step; run it on its own")
    shown: str = str(args.map)

    if args.emit_icons:
        icons = args.map.parent / "icons"
        target = icons / "manifest.json"
        text = icon_manifest(icons)
        try:
            icons.mkdir(exist_ok=True)
            target.write_text(text, encoding="utf-8")
        except OSError as e:
            print(f"{target}: error: cannot write the icon manifest: {e}", file=sys.stderr)
            return 1
        print(f"{target}: wrote {_plural(len(json.loads(text)), 'icon')}")
        return 0

    try:
        text = args.map.read_bytes().decode("utf-8")  # bytes, so line endings stay as written
        doc = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        print(f"{shown}: error: cannot read the map: {e}", file=sys.stderr)
        return 1

    refused = False
    if args.emit_pins:
        pins = repin(text, doc, args.repo)
        for problem in pins.refused:
            print(f"{shown}: error: {problem}", file=sys.stderr)
        refused = bool(pins.refused)
        if pins.moved:
            try:
                args.map.write_bytes(pins.text.encode("utf-8"))
            except OSError as e:
                print(f"{shown}: error: cannot write the moved pins: {e}", file=sys.stderr)
                return 1
            for move in pins.moved:
                print(f"{shown}: {move}")
            doc = json.loads(pins.text, object_pairs_hook=_no_duplicate_keys)
        elif not refused:
            print(f"{shown}: every pin is on its sourceMatch")

    report = validate(doc, repo=args.repo, icons=args.map.parent / "icons")
    for problem in report.errors:
        print(f"{shown}: error: {problem}", file=sys.stderr)
    for problem in report.warnings:
        print(f"{shown}: warning: {problem}", file=sys.stderr)
    warnings = _plural(len(report.warnings), "warning")
    if report.errors:
        print(f"{shown}: failed: {_plural(len(report.errors), 'error')}, {warnings}")
        return 1
    if refused:  # a refused pin is still off its line, so the check has failed it already
        return 1
    graph = doc["graph"]
    nodes, edges = len(graph["nodes"]), len(graph["edges"])
    print(f"{shown}: ok: {nodes} nodes, {edges} edges, {warnings}")
    if args.emit_fallback:
        return _emit_fallback(args.map.parent / "index.md", doc)
    return 0


def _emit_fallback(page: Path, doc: dict[str, Any]) -> int:
    try:
        text = page.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"{page}: error: cannot read the page that holds the list: {e}", file=sys.stderr)
        return 1
    try:
        updated = with_fallback(text, doc)
    except FallbackError as e:
        print(f"{page}: error: {e}", file=sys.stderr)
        return 1
    if updated == text:
        print(f"{page}: the list is up to date")
        return 0
    try:
        page.write_text(updated, encoding="utf-8")
    except OSError as e:
        print(f"{page}: error: cannot write the list: {e}", file=sys.stderr)
        return 1
    print(f"{page}: wrote the list of {_plural(len(doc['graph']['nodes']), 'node')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
