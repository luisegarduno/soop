import copy
import json
from pathlib import Path

import pytest
import validate_map

MAP = Path("docs/codebase-map/soop-map.json")
ICONS = MAP.parent / "icons"
PAGE = MAP.parent / "index.md"
REPO_URL = "https://github.com/luisegarduno/soop/blob/main/"
REPO = Path(".")


@pytest.fixture
def doc():
    return json.loads(MAP.read_text(encoding="utf-8"))


def check(doc, *, repo=REPO, icons=ICONS):
    return validate_map.validate(doc, repo=repo, icons=icons)


def node(doc, node_id):
    (found,) = [n for n in doc["graph"]["nodes"] if n["id"] == node_id]
    return found


def edge(doc, source, target):
    (found,) = [e for e in doc["graph"]["edges"] if (e["from"], e["to"]) == (source, target)]
    return found


# --- The shipped map ---


def test_the_map_passes_its_contract(doc):
    assert check(doc).errors == []


def test_the_only_warnings_are_the_two_vendors_without_a_logo(doc):
    # A sourceRef that drifts onto a blank or comment line adds a warning and fails this test.
    assert check(doc).warnings == [
        "no icon for domain 'inworld.ai' (icons/inworld.ai.svg or .png)",
        "no icon for domain 'telnyx.com' (icons/telnyx.com.svg or .png)",
    ]


def test_the_map_has_the_shape_the_viewer_expects(doc):
    graph = doc["graph"]
    assert (len(graph["nodes"]), len(graph["edges"])) == (44, 63)
    groups = {}
    for n in graph["nodes"]:
        if "group" in n:
            groups.setdefault(n["group"], []).append(n["id"])
    assert list(groups) == ["Placing a call", "Live call", "Bug review"]
    # Within a group, data order is the stack's top-to-bottom order.
    assert groups["Placing a call"] == ["campaign", "orchestrator", "dialer", "allowlist"]


# --- The logos ---


def test_the_icon_manifest_lists_the_icons():
    assert (ICONS / "manifest.json").read_text(encoding="utf-8") == validate_map.icon_manifest(
        ICONS
    )


@pytest.mark.parametrize("path", sorted(ICONS.glob("*.svg")), ids=lambda path: path.name)
def test_every_icon_is_a_small_plain_svg(path):
    data = path.read_bytes()
    assert len(data) <= 4096
    assert b"<script" not in data.lower()


def test_the_icon_manifest_prefers_svg_and_ignores_other_files(tmp_path):
    for name in ("a.example.svg", "b.example.png", "b.example.svg", "README.md", "manifest.json"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    (tmp_path / "c.example.png").write_text("x", encoding="utf-8")
    assert json.loads(validate_map.icon_manifest(tmp_path)) == {
        "a.example": "a.example.svg",
        "b.example": "b.example.svg",
        "c.example": "c.example.png",
    }
    assert validate_map.icon_manifest(tmp_path / "missing") == "{}\n"


# --- The no-JavaScript list ---


def test_the_page_fallback_matches_the_map(doc):
    page = PAGE.read_text(encoding="utf-8")
    assert validate_map.with_fallback(page, doc) == page, (
        "run: uv run python scripts/validate_map.py --emit-fallback"
    )


def fallback_block(page):
    start = page.index(validate_map.FALLBACK_START) + len(validate_map.FALLBACK_START)
    return page[start : page.index(validate_map.FALLBACK_END)]


def test_the_list_names_every_node_once_under_its_kind(doc):
    block = validate_map.fallback_html(doc, REPO_URL)
    assert block.count("<li>") == len(doc["graph"]["nodes"]) == 44
    headings = [line for line in block.splitlines() if line.startswith("<h2>")]
    # In kind order; the map has no scheduled job, so that heading is left out.
    assert headings == [
        "<h2>Entry points</h2>",
        "<h2>Agents</h2>",
        "<h2>Models</h2>",
        "<h2>Tools</h2>",
        "<h2>Services</h2>",
        "<h2>Stores</h2>",
        "<h2>External systems</h2>",
    ]
    assert "\n\n" not in block  # a blank line would end Markdown's raw HTML block


def test_a_list_entry_links_its_code_and_escapes_its_text(doc):
    block = validate_map.fallback_html(doc, REPO_URL)
    assert (
        '<li><a href="https://github.com/luisegarduno/soop/blob/main/src/soop/cli.py#L253">'
        "soop call</a> (uv run soop call &lt;scenario&gt;): One call end to end:"
    ) in block
    # A directory links to /tree/, and a node with no sourceRef has no link.
    assert '<a href="https://github.com/luisegarduno/soop/tree/main/scenarios/">' in block
    assert "<li>Human verification (listens at the cited timestamp): A person plays" in block


def test_the_list_escapes_markup_in_the_data(doc):
    patient(doc)["label"] = "<b>Patient</b>"
    patient(doc)["sourceRef"] = 'src/soop/patient.py:109"onclick="x'
    block = validate_map.fallback_html(doc, REPO_URL)
    assert "<b>" not in block
    assert "&lt;b&gt;Patient&lt;/b&gt;" in block
    assert '"onclick' not in block


@pytest.mark.parametrize(
    ("page", "problem"),
    [
        ('<div data-repo="https://example.com/blob/main/"></div>', "markers"),
        (
            "<div data-src='m.json'>\n<!-- map-fallback:start -->\n<!-- map-fallback:end -->",
            "data-repo",
        ),
        (
            '<div data-repo="">\n<!-- map-fallback:start -->\n<!-- map-fallback:end -->',
            "data-repo",
        ),
    ],
)
def test_a_page_without_markers_or_data_repo_cannot_take_the_list(doc, page, problem):
    with pytest.raises(validate_map.FallbackError, match=problem):
        validate_map.with_fallback(page, doc)


def test_the_command_writes_the_list_into_the_page(tmp_path, doc, capsys):
    (tmp_path / "map.json").write_text(json.dumps(doc), encoding="utf-8")
    page = tmp_path / "index.md"
    page.write_text(
        f'<div data-repo="{REPO_URL}">\n<noscript>\n'
        "<!-- map-fallback:start -->\nSTALE LIST\n<!-- map-fallback:end -->\n</noscript>\n</div>\n",
        encoding="utf-8",
    )
    assert validate_map.main([str(tmp_path / "map.json"), "--emit-fallback"]) == 0
    written = page.read_text(encoding="utf-8")
    assert "STALE LIST" not in written
    assert fallback_block(written) == "\n" + validate_map.fallback_html(doc, REPO_URL) + "\n"
    assert written.endswith("<!-- map-fallback:end -->\n</noscript>\n</div>\n")
    assert "wrote the list of 44 nodes" in capsys.readouterr().out


def test_the_command_writes_no_list_for_a_broken_map(tmp_path, doc, capsys):
    patient(doc)["label"] = "x" * 29
    (tmp_path / "map.json").write_text(json.dumps(doc), encoding="utf-8")
    page = tmp_path / "index.md"
    original = (
        f'<div data-repo="{REPO_URL}">\n<!-- map-fallback:start -->\n<!-- map-fallback:end -->'
    )
    page.write_text(original, encoding="utf-8")
    assert validate_map.main([str(tmp_path / "map.json"), "--emit-fallback"]) == 1
    assert page.read_text(encoding="utf-8") == original


def test_the_command_names_the_page_when_it_has_no_markers(tmp_path, doc, capsys):
    (tmp_path / "map.json").write_text(json.dumps(doc), encoding="utf-8")
    (tmp_path / "index.md").write_text("# No list here\n", encoding="utf-8")
    assert validate_map.main([str(tmp_path / "map.json"), "--emit-fallback"]) == 1
    err = capsys.readouterr().err
    assert str(tmp_path / "index.md") in err and "markers" in err


# --- Contract rules ---


def set_key(target, key, value):
    def change(doc):
        target(doc)[key] = value

    return change


def drop_key(target, key):
    def change(doc):
        del target(doc)[key]

    return change


def add_nodes(count):
    def change(doc):
        for i in range(count):
            doc["graph"]["nodes"].append({"id": f"extra_{i}", "label": "Extra", "kind": "service"})

    return change


def add_edges(count):
    def change(doc):
        edges = doc["graph"]["edges"]
        taken = {(e["from"], e["to"], e.get("kind")) for e in edges}
        ids = [n["id"] for n in doc["graph"]["nodes"]]
        fresh = [(a, b) for a in ids for b in ids if a != b and (a, b, "reads") not in taken][
            :count
        ]
        edges.extend({"from": a, "to": b, "kind": "reads"} for a, b in fresh)

    return change


def append_node_copy(node_id):
    def change(doc):
        doc["graph"]["nodes"].append(copy.deepcopy(node(doc, node_id)))

    return change


def append_edge(**fields):
    def change(doc):
        doc["graph"]["edges"].append(fields)

    return change


def append_top_model(doc):
    doc["topModels"].append({"id": "sonnet", "label": "Claude Sonnet 5.5", "domain": "claude.ai"})


def duplicate_first_edge(doc):
    doc["graph"]["edges"].append(copy.deepcopy(doc["graph"]["edges"][0]))


def many_groups(doc):
    for i, n in enumerate(doc["graph"]["nodes"][:25]):
        n["group"] = f"Group {i}"


def patient(doc):
    return node(doc, "patient")


def first_edge(doc):
    return edge(doc, "cli_call", "orchestrator")


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        # Caps
        (set_key(patient, "label", "x" * 29), "node 'patient': label is 29 characters (max 28)"),
        (set_key(patient, "sub", "x" * 41), "node 'patient': sub is 41 characters (max 40)"),
        (
            set_key(patient, "detail", "x" * 201),
            "node 'patient': detail is 201 characters (max 200)",
        ),
        (
            set_key(lambda d: edge(d, "session", "patient"), "label", "x" * 25),
            "edge 'session' -> 'patient': label is 25 characters (max 24)",
        ),
        (add_nodes(17), "the map has 61 nodes (1 to 60)"),
        (add_edges(58), "the map has 121 edges (max 120)"),
        (append_top_model, "topModels has 4 entries (max 3)"),
        # Ids and edge ends
        (append_node_copy("dialer"), "node 'dialer': id is used by 2 nodes"),
        (
            set_key(lambda d: edge(d, "session", "flux"), "to", "nope"),
            "edge 'session' -> 'nope': 'to' names no node",
        ),
        (
            append_edge(**{"from": "dialer", "to": "dialer", "kind": "calls"}),
            "edge 'dialer' -> 'dialer': an edge may not point at its own node",
        ),
        (duplicate_first_edge, "edge 'cli_call' -> 'orchestrator' (triggers): listed 2 times"),
        # Kinds and domains
        (
            set_key(lambda d: node(d, "dialer"), "kind", "robot"),
            "node 'dialer': kind 'robot' must be one of entry, cron, agent",
        ),
        (
            set_key(first_edge, "kind", "starts"),
            "edge 'cli_call' -> 'orchestrator': kind 'starts' must be one of calls, reads",
        ),
        (
            set_key(lambda d: node(d, "haiku"), "domain", "https://claude.ai/"),
            "node 'haiku': domain 'https://claude.ai/' must be a bare host name such as claude.ai",
        ),
        (
            set_key(lambda d: node(d, "haiku"), "domain", "claude.ai/docs"),
            "node 'haiku': domain 'claude.ai/docs' must be a bare host name",
        ),
        # Shape
        (set_key(patient, "colour", "red"), "node 'patient': unknown key 'colour'"),
        (
            set_key(first_edge, "weight", 2),
            "edge 'cli_call' -> 'orchestrator': unknown key 'weight'",
        ),
        (set_key(lambda d: d, "extra", True), "unknown top-level key 'extra'"),
        (drop_key(lambda d: node(d, "dialer"), "label"), "node 'dialer': missing key 'label'"),
        (set_key(lambda d: d, "version", 2), "version is 2 (must be 1)"),
        # sourceRef
        (
            set_key(lambda d: node(d, "worker"), "sourceRef", "src/soop/nope.py"),
            "node 'worker': sourceRef 'src/soop/nope.py' does not exist",
        ),
        (
            set_key(lambda d: node(d, "worker"), "sourceRef", "src/soop/worker.py:99999"),
            "node 'worker': sourceRef 'src/soop/worker.py:99999' is past the end of the file",
        ),
        (
            set_key(lambda d: node(d, "worker"), "sourceRef", "../outside"),
            "node 'worker': sourceRef '../outside' leaves the repository",
        ),
        (
            set_key(lambda d: node(d, "scenario_yaml"), "sourceRef", "scenarios/:3"),
            "node 'scenario_yaml': sourceRef 'scenarios/:3' names a directory",
        ),
        # Stats, header lists, groups, project
        (
            set_key(lambda d: d["stats"], "agents", 5),
            "stats.agents is 5 but the map has 4 agent nodes",
        ),
        (
            set_key(lambda d: d["topModels"][0], "id", "dialer"),
            "topModels[0]: id 'dialer' names no model node",
        ),
        (many_groups, "the map has 25 groups (max 24)"),
        (
            set_key(lambda d: d["project"], "date", "2026-13-40"),
            "project.date '2026-13-40' is not a real date (YYYY-MM-DD)",
        ),
        (
            set_key(lambda d: d["project"], "slug", "Soop Map"),
            "project.slug 'Soop Map' must be lowercase words joined by dashes",
        ),
    ],
)
def test_a_broken_rule_is_an_error_that_names_what_broke(doc, change, expected):
    change(doc)
    errors = check(doc).errors
    assert any(expected in error for error in errors), errors


@pytest.mark.parametrize(
    "broken",
    [
        ["not", "an", "object"],
        {"version": 1},
        {"graph": {"nodes": "cards", "edges": []}},
        {"graph": {"nodes": [3, {"id": 4}], "edges": [None, {"from": 1}]}},
        {"graph": []},
    ],
)
def test_a_broken_shape_is_reported_without_a_crash(broken):
    assert check(broken).errors


PATIENT_PY = "src/soop/patient.py"


@pytest.mark.parametrize(
    ("ref", "problem"),
    [
        # Control characters are refused before any filesystem call.
        (PATIENT_PY + "\n", "contains a control character"),
        (PATIENT_PY + "\t", "contains a control character"),
        ("src/soop/pat\x00ient.py", "contains a control character"),
        # The line is at most 9 ASCII digits. Anything else is part of the path.
        (PATIENT_PY + ":" + "9" * 5000, "does not exist"),
        (PATIENT_PY + ":1234567890", "does not exist"),
        (PATIENT_PY + ":١٠٩", "does not exist"),  # 109 in Arabic-Indic digits
        ("a" * 300, "does not exist"),  # longer than any file name can be
        (PATIENT_PY + ":0", "line numbers start at 1"),
        (PATIENT_PY + ":abc", "does not exist"),
        (PATIENT_PY + ":-1", "does not exist"),
        (PATIENT_PY + ":+109", "does not exist"),
        (PATIENT_PY + ":1_09", "does not exist"),
        (PATIENT_PY + ": 109", "does not exist"),
        (PATIENT_PY + ":109:4", "does not exist"),
        (PATIENT_PY + ":", "does not exist"),
    ],
)
def test_an_odd_source_ref_is_one_error_not_a_crash(doc, ref, problem):
    patient(doc)["sourceRef"] = ref
    shown = f"node 'patient': sourceRef {ref!r}"  # the cap error, if any, reads "sourceRef is"
    errors = [error for error in check(doc).errors if error.startswith(shown)]
    assert len(errors) == 1, errors
    assert problem in errors[0], errors


@pytest.mark.parametrize("blank", ["", "   "])
def test_a_node_with_a_blank_id_is_located_by_position(doc, blank):
    index = doc["graph"]["nodes"].index(patient(doc))
    patient(doc)["id"] = blank
    assert f"graph.nodes[{index}]: id must be non-empty text" in check(doc).errors


# --- Warnings ---


def tiny(source_ref=None):
    """A small valid map, for checks that need their own files."""
    first = {"id": "a", "label": "A", "kind": "service", "group": "Pair"}
    if source_ref:
        first["sourceRef"] = source_ref
    return {
        "version": 1,
        "project": {"name": "tiny", "slug": "tiny", "date": "2026-11-05"},
        "stats": {"agents": 0, "models": 0, "tools": 0, "integrations": 0},
        "topModels": [],
        "topTools": [],
        "topIntegrations": [],
        "graph": {
            "nodes": [first, {"id": "b", "label": "B", "kind": "store", "group": "Pair"}],
            "edges": [{"from": "a", "to": "b", "kind": "writes"}],
        },
    }


def test_a_tiny_map_is_clean(tmp_path):
    report = check(tiny(), repo=tmp_path, icons=tmp_path / "icons")
    assert (report.errors, report.warnings) == ([], [])


def test_a_group_of_one_warns(doc):
    node(doc, "human")["group"] = "Solo"
    report = check(doc)
    assert report.errors == []
    assert "group 'Solo' has 1 node (2 to 6 reads best)" in report.warnings


def test_a_python_source_ref_on_a_comment_warns(tmp_path):
    (tmp_path / "code.py").write_text("# a comment\ndef f():\n    pass\n", encoding="utf-8")
    report = check(tiny("code.py:1"), repo=tmp_path, icons=tmp_path)
    assert report.errors == []
    assert report.warnings == [
        "node 'a': sourceRef 'code.py:1' points at a comment (did the code move?)"
    ]


def test_a_markdown_heading_is_not_a_comment(tmp_path):
    (tmp_path / "notes.md").write_text("# A heading\n\nText.\n", encoding="utf-8")
    report = check(tiny("notes.md:1"), repo=tmp_path, icons=tmp_path)
    assert (report.errors, report.warnings) == ([], [])


def test_a_source_ref_on_a_blank_line_warns(tmp_path):
    (tmp_path / "notes.md").write_text("# A heading\n\nText.\n", encoding="utf-8")
    report = check(tiny("notes.md:2"), repo=tmp_path, icons=tmp_path)
    assert report.errors == []
    assert report.warnings == [
        "node 'a': sourceRef 'notes.md:2' points at a blank line (did the code move?)"
    ]


def test_integrations_below_the_external_domains_warns(doc):
    doc["stats"]["integrations"] = 1
    report = check(doc)
    assert report.errors == []
    assert "stats.integrations is 1 but external nodes name 2 domains" in report.warnings


def test_a_domain_with_an_icon_does_not_warn(tmp_path):
    (tmp_path / "icons").mkdir()
    (tmp_path / "icons" / "example.com.svg").write_text("<svg/>", encoding="utf-8")
    doc = tiny()
    doc["graph"]["nodes"][1]["domain"] = "example.com"
    doc["graph"]["nodes"][0]["domain"] = "example.org"
    report = check(doc, repo=tmp_path, icons=tmp_path / "icons")
    assert report.warnings == ["no icon for domain 'example.org' (icons/example.org.svg or .png)"]


# --- The command ---


def test_the_command_passes_the_shipped_map(capsys):
    assert validate_map.main([str(MAP)]) == 0
    assert f"{MAP}: ok: 44 nodes, 63 edges" in capsys.readouterr().out


def test_the_command_fails_a_broken_copy_and_names_the_file_and_node(tmp_path, doc, capsys):
    patient(doc)["label"] = "x" * 29
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(doc), encoding="utf-8")
    assert validate_map.main([str(broken)]) == 1
    lines = capsys.readouterr().err.splitlines()
    assert any(str(broken) in line and "'patient'" in line for line in lines), lines


def test_the_command_writes_the_icon_manifest(tmp_path, capsys):
    (tmp_path / "icons").mkdir()
    (tmp_path / "icons" / "example.com.svg").write_text("<svg/>", encoding="utf-8")
    assert validate_map.main([str(tmp_path / "map.json"), "--emit-icons"]) == 0
    written = (tmp_path / "icons" / "manifest.json").read_text(encoding="utf-8")
    assert written == '{\n  "example.com": "example.com.svg"\n}\n'
    assert "wrote 1 icon" in capsys.readouterr().out


def test_the_command_fails_a_file_with_a_repeated_key(tmp_path, capsys):
    broken = tmp_path / "broken.json"
    broken.write_text('{"version": 1, "version": 2}', encoding="utf-8")
    assert validate_map.main([str(broken)]) == 1
    assert "appears twice" in capsys.readouterr().err
