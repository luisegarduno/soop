"""Check the codebase map's data against its contract.

The map at docs/codebase-map/soop-map.json is curated by hand, so nothing but this check keeps
its caps, its references and its `sourceRef` line numbers honest. pytest runs it on every push
(tests/test_codebase_map.py); run it directly while editing the map:

    uv run python scripts/validate_map.py [MAP] [--repo DIR]

After adding or removing a logo in icons/, rewrite the list the viewer reads:

    uv run python scripts/validate_map.py --emit-icons

After any change to the map, rewrite the list that the map's page shows without JavaScript:

    uv run python scripts/validate_map.py --emit-fallback

It collects every problem instead of stopping at the first, so an author can fix the file in one
pass. Each message names the node, edge or key it is about. Errors fail the check; warnings
(a group of an awkward size, a `sourceRef` landing on a blank or comment line, a domain with no
icon) do not.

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
NODE_KINDS = ("entry", "cron", "agent", "model", "tool", "service", "store", "external")
EDGE_KINDS = ("calls", "reads", "writes", "triggers")

TOP_KEYS = ("version", "project", "stats", "topModels", "topTools", "topIntegrations", "graph")
PROJECT_KEYS = ("name", "slug", "tagline", "iconDomain", "date")
PROJECT_REQUIRED = ("name", "slug", "date")
STATS_KEYS = ("agents", "models", "tools", "integrations")
TOP_LIST_KEYS = ("id", "label", "domain")
TOP_LIST_CAPS = {"topModels": 3, "topTools": 10, "topIntegrations": 10}
NODE_KEYS = ("id", "label", "kind", "sub", "domain", "group", "detail", "sourceRef")
NODE_REQUIRED = ("id", "label", "kind")
EDGE_KEYS = ("from", "to", "kind", "label")
EDGE_REQUIRED = ("from", "to")

MAX_NODES = 60
MAX_EDGES = 120
MAX_GROUPS = 24
GROUP_SIZE = (2, 6)  # outside this range is allowed, but reads poorly
PROJECT_CAPS = {"name": 48, "slug": 48, "tagline": 80}
NODE_CAPS = {"label": 28, "sub": 40, "group": 24, "detail": 200, "sourceRef": 120}
EDGE_CAPS = {"label": 24}

# The stats tile that each of these node kinds is counted into.
COUNTED_KINDS = {"agents": "agent", "models": "model", "tools": "tool"}
# Which kind of node a header list's ids must name. topIntegrations ids are free.
TOP_LIST_KINDS = {"topModels": "model", "topTools": "tool"}

# In these files a line starting with `#` is a comment. In Markdown it is a heading.
HASH_COMMENT_SUFFIXES = (".py", ".yaml", ".yml", ".toml", ".sh")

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


class _Checker:
    """One validation run. Methods add to `report`; none of them raises."""

    def __init__(self, repo: Path, icons: Path) -> None:
        self.repo = repo
        self.icons = icons
        self.report = Report()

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
        """The value of an optional text key, or None when absent or wrong; checks its cap."""
        if key not in data:
            return None
        value = data[key]
        if not isinstance(value, str) or not value.strip():
            self.error(where, f"{key} must be non-empty text")
            return None
        if cap is not None and len(value) > cap:
            self.error(where, f"{key} is {len(value)} characters (max {cap})")
        return value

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
            self.text(where, entry, "label")
            domain = self.domain(where, entry)
            good.append({"index": index, "id": entry_id, "domain": domain})
        return good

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
            for key, cap in NODE_CAPS.items():
                self.text(where, node, key, cap)
            kind = self.text(where, node, "kind")
            if kind is not None and kind not in NODE_KINDS:
                self.error(where, f"kind {kind!r} must be one of {', '.join(NODE_KINDS)}")
                kind = None
            domain = self.domain(where, node)
            if node_id is not None:
                good.append({**node, "kind": kind, "domain": domain, "where": where})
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

    # --- Rule 6: sourceRef ---

    def source_ref(self, where: str, ref: str) -> None:
        shown = f"sourceRef {ref!r}"
        # Before any filesystem call: a line break or NUL is never part of a repo path.
        if any(unicodedata.category(char) == "Cc" for char in ref):
            self.error(where, f"{shown} contains a control character")
            return
        match = _SOURCE_REF.fullmatch(ref)
        if match is None:  # cannot happen once control characters are out; never crash on it
            self.error(where, f"{shown} is not a path or path:line")
            return
        relative, line_text = match["path"], match["line"]
        if Path(relative).is_absolute():
            self.error(where, f"{shown} must be a path inside the repository, not an absolute one")
            return
        try:
            root = self.repo.resolve()
            path = (root / relative).resolve()
            if not path.is_relative_to(root):
                self.error(where, f"{shown} leaves the repository")
                return
            if not path.exists():
                self.error(where, f"{shown} does not exist")
                return
            is_dir = path.is_dir()
        except (OSError, ValueError) as e:
            if isinstance(e, OSError) and e.errno == errno.ENAMETOOLONG:
                self.error(where, f"{shown} does not exist")  # no file can have that name
            else:
                reason = e.strerror if isinstance(e, OSError) and e.strerror else str(e)
                self.error(where, f"{shown} cannot be looked up ({reason})")
            return
        if is_dir:
            if line_text is not None:
                self.error(where, f"{shown} names a directory, which takes no line")
            return
        if relative.endswith("/"):
            self.error(where, f"{shown} ends in / but names a file")
            return
        if line_text is None:
            return
        number = int(line_text)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            self.error(where, f"{shown} cannot be read as text: {e}")
            return
        lines = text.split("\n")
        if text.endswith("\n"):
            lines.pop()
        if number < 1:
            self.error(where, f"{shown}: line numbers start at 1")
        elif number > len(lines):
            self.error(where, f"{shown} is past the end of the file ({len(lines)} lines)")
        else:
            line = lines[number - 1].strip()
            if not line:
                self.warn(where, f"{shown} points at a blank line (did the code move?)")
            elif line.startswith("#") and path.suffix in HASH_COMMENT_SUFFIXES:
                self.warn(where, f"{shown} points at a comment (did the code move?)")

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

    # --- Rule 9: header lists name real nodes ---

    def top_ids(
        self, name: str, entries: list[dict[str, Any]], nodes: list[dict[str, Any]]
    ) -> None:
        kind = TOP_LIST_KINDS[name]
        ids = {node["id"] for node in nodes if node["kind"] == kind}
        for entry in entries:
            if entry["id"] is not None and entry["id"] not in ids:
                self.error(f"{name}[{entry['index']}]", f"id {entry['id']!r} names no {kind} node")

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
            ref = node.get("sourceRef")
            if isinstance(ref, str) and ref.strip():
                self.source_ref(node["where"], ref)
        self.counts(stats, good)
        domains += [node["domain"] for node in good if node["domain"]]
        self.icon_warnings(domains)
        for name, entries in tops.items():
            if name in TOP_LIST_KINDS:
                self.top_ids(name, entries, good)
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
# The page's list has one heading per node kind, in this order.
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
_DATA_REPO = re.compile(r"""\bdata-repo=(?:"([^"]*)"|'([^']*)')""")


class FallbackError(Exception):
    """The page beside the map cannot take the list (no markers, or no data-repo)."""


def code_url(repo: str, ref: str) -> str:
    """The code link for a `sourceRef`, as the viewer builds it (codeUrl() in map.js).

    `repo` is a `/blob/<branch>/` address. `path:N` becomes `path#LN`, and a directory (a path
    ending in `/`) swaps `/blob/` for `/tree/`.
    """
    match = _SOURCE_REF.fullmatch(ref)
    path, line = (match["path"], match["line"]) if match else (ref, None)
    base = repo if repo.endswith("/") else repo + "/"
    if path.endswith("/"):
        base = base.replace("/blob/", "/tree/", 1)
    url = base + quote(path, safe="/")
    return f"{url}#L{line}" if line else url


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


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = Counter(key for key, _ in pairs)
    repeated = [key for key, count in keys.items() if count > 1]
    if repeated:
        raise ValueError(f"key {repeated[0]!r} appears twice in one object")
    return dict(pairs)


def main(argv: list[str] | None = None) -> int:
    """`validate_map.py [MAP] [--repo DIR] [--emit-icons | --emit-fallback]`: print each problem,
    return 1 on any error. `--emit-icons` instead rewrites icons/manifest.json beside the map.
    `--emit-fallback` validates, then rewrites the no-JavaScript list in the index.md beside it."""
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
        "--emit-fallback",
        action="store_true",
        help="after a clean check, rewrite the no-JavaScript list in the index.md beside the map",
    )
    args = parser.parse_args(argv)
    if args.emit_icons and args.emit_fallback:
        parser.error("--emit-icons and --emit-fallback are separate steps; run one at a time")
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
        doc = json.loads(args.map.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_keys)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        print(f"{shown}: error: cannot read the map: {e}", file=sys.stderr)
        return 1

    report = validate(doc, repo=args.repo, icons=args.map.parent / "icons")
    for problem in report.errors:
        print(f"{shown}: error: {problem}", file=sys.stderr)
    for problem in report.warnings:
        print(f"{shown}: warning: {problem}", file=sys.stderr)
    warnings = _plural(len(report.warnings), "warning")
    if report.errors:
        print(f"{shown}: failed: {_plural(len(report.errors), 'error')}, {warnings}")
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
