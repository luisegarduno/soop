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
URL_CASES = json.loads(Path("tests/fixtures/code_urls.json").read_text(encoding="utf-8"))["cases"]


@pytest.fixture
def doc():
    return json.loads(MAP.read_text(encoding="utf-8"))


def check(doc, *, repo=REPO, icons=ICONS):
    return validate_map.validate(doc, repo=repo, icons=icons)


def node(doc, node_id):
    (found,) = [n for n in doc["graph"]["nodes"] if n["id"] == node_id]
    return found


def edge(doc, source, target, kind=None):
    (found,) = [
        e
        for e in doc["graph"]["edges"]
        if (e["from"], e["to"]) == (source, target) and kind in (None, e.get("kind"))
    ]
    return found


def header(doc, name, entry_id):
    (found,) = [e for e in doc[name] if e["id"] == entry_id]
    return found


# --- The shipped map ---


def test_the_map_passes_its_contract(doc):
    assert check(doc).errors == []


def test_the_only_warnings_are_the_two_vendors_without_a_logo(doc):
    assert check(doc).warnings == [
        "no icon for domain 'inworld.ai' (icons/inworld.ai.svg or .png)",
        "no icon for domain 'telnyx.com' (icons/telnyx.com.svg or .png)",
    ]


def test_the_map_has_the_shape_the_viewer_expects(doc):
    graph = doc["graph"]
    assert (len(graph["nodes"]), len(graph["edges"])) == (44, 65)
    groups = {}
    for n in graph["nodes"]:
        if "group" in n:
            groups.setdefault(n["group"], []).append(n["id"])
    assert list(groups) == ["Placing a call", "Live call", "Bug review"]
    # Within a group, data order is the stack's top-to-bottom order.
    assert groups["Placing a call"] == ["campaign", "orchestrator", "dialer", "allowlist"]


def test_every_line_pin_names_its_code(doc):
    nodes = doc["graph"]["nodes"]
    matches = {n["id"]: n["sourceMatch"] for n in nodes if "sourceMatch" in n}
    assert set(matches) == {n["id"] for n in nodes if ":" in n.get("sourceRef", "")}
    assert matches["cli_call"] == "def call("
    assert matches["grouper"] == "async def write_overall("
    assert matches["silero"] == "LiveKit's Silero VAD still runs"


def test_only_a_call_with_mp3_runs_ffmpeg(doc):
    # cli.call() runs artifacts.to_mp3 for soop call --mp3 and soop dial --mp3; save_call does not.
    callers = {e["from"] for e in doc["graph"]["edges"] if e["to"] == "ffmpeg"}
    assert callers == {"cli_call", "cli_worker_dial"}


def test_soop_review_runs_the_grouper_itself(doc):
    # cli.review() calls write_overall() after the per-call reviews, or alone with --overall.
    callers = {(e["from"], e["kind"]) for e in doc["graph"]["edges"] if e["to"] == "grouper"}
    assert callers == {("cli_review", "triggers")}
    assert edge(doc, "grouper", "findings", "reads")  # write_overall reads every findings.md
    assert edge(doc, "grouper", "findings", "writes")


def test_each_header_entry_lights_the_nodes_it_stands_for(doc):
    nodes = doc["graph"]["nodes"]
    lit = {
        entry["id"]: validate_map.lights(entry, nodes)
        for name in validate_map.TOP_LIST_CAPS
        for entry in doc[name]
    }
    assert lit == {
        "haiku": ["haiku"],
        "flux": ["flux"],
        "inworld": ["inworld"],
        "end_call": ["end_call"],
        "ffmpeg": ["ffmpeg"],
        "livekit": ["livekit"],
        "telnyx": ["telnyx"],
        "anthropic": ["haiku", "sonnet"],  # the Claude models' domain is claude.ai
        "deepgram": ["flux"],
        "inworld-api": ["inworld"],
        "insights": ["insights"],
        "inference": ["gpt41mini"],  # the persona judge is LiveKit Inference's only user
        "assemblyai": ["assemblyai"],
        "cartesia": ["cartesia"],
    }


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
    # A Markdown line link asks for the source; GitHub would render the file and drop the anchor.
    assert (
        '<a href="https://github.com/luisegarduno/soop/blob/main/'
        'golden-docs/architecture.md?plain=1#L213">Silero VAD</a>'
    ) in block
    assert "<li>Human verification (listens at the cited timestamp): A person plays" in block


@pytest.mark.parametrize("case", URL_CASES, ids=[case["ref"] for case in URL_CASES])
def test_code_url_builds_the_link_the_viewer_builds(case):
    # The viewer's codeUrl() is tested against the same file.
    assert validate_map.code_url(case["repo"], case["ref"]) == case["url"]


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


@pytest.mark.parametrize(
    ("key", "value"), [("label", "x" * 29), ("detail", "Two\n\nparagraphs")], ids=["cap", "break"]
)
def test_the_command_writes_no_list_for_a_broken_map(tmp_path, doc, capsys, key, value):
    patient(doc)[key] = value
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


def anthropic(doc):
    return header(doc, "topIntegrations", "anthropic")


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
        (add_edges(56), "the map has 121 edges (max 120)"),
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
            "node 'worker': sourceRef '../outside' is not a plain path",
        ),
        # sourceMatch
        (
            set_key(lambda d: node(d, "worker"), "sourceRef", "src/soop/worker.py:40"),
            "node 'worker': sourceRef 'src/soop/worker.py:40' no longer holds "
            "'@server.rtc_session(' (it is on line 39; run validate_map.py --emit-pins)",
        ),
        (
            drop_key(lambda d: node(d, "worker"), "sourceMatch"),
            "node 'worker': sourceRef 'src/soop/worker.py:39' pins a line, so the node needs a "
            "sourceMatch",
        ),
        (
            set_key(lambda d: node(d, "worker"), "sourceMatch", "x" * 81),
            "node 'worker': sourceMatch is 81 characters (max 80)",
        ),
        (
            set_key(lambda d: node(d, "worker"), "sourceMatch", "scenario"),
            "node 'worker': sourceRef 'src/soop/worker.py:39' no longer holds 'scenario' "
            "(it is on lines 18, ",
        ),
        (
            set_key(lambda d: node(d, "settings"), "sourceRef", "src/soop/config.py"),
            "node 'settings': sourceMatch 'def load_settings(' needs a sourceRef with a line",
        ),
        (
            drop_key(lambda d: node(d, "judge"), "sourceRef"),
            "node 'judge': sourceMatch needs a sourceRef with a line (path:line)",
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
        # A header entry lights its nodes, else the node its id names, else its domain's nodes.
        (
            drop_key(anthropic, "nodes"),
            "topIntegrations[2]: lights nothing on the map (its id names no node and no node has "
            "the domain 'anthropic.com'; add \"nodes\")",
        ),
        (  # in every list, not only topIntegrations
            lambda d: d["topTools"][1].update(id="sox", domain="sox.sourceforge.net"),
            "topTools[1]: lights nothing on the map (its id names no node and no node has "
            "the domain 'sox.sourceforge.net'; add \"nodes\")",
        ),
        (
            drop_key(lambda d: d["topIntegrations"][4], "domain"),
            "topIntegrations[4]: lights nothing on the map (its id names no node and it has no "
            'domain; add "nodes")',
        ),
        (set_key(anthropic, "nodes", "haiku"), "topIntegrations[2]: nodes must be a list"),
        (set_key(anthropic, "nodes", []), "topIntegrations[2]: nodes must name at least one node"),
        (
            set_key(anthropic, "nodes", ["haiku", 3]),
            "topIntegrations[2]: nodes[1] must be a node id",
        ),
        (
            set_key(anthropic, "nodes", ["haiku", "haiku"]),
            "topIntegrations[2]: nodes lists 'haiku' 2 times",
        ),
        (
            set_key(anthropic, "nodes", ["haiku", "claude"]),
            "topIntegrations[2]: nodes names 'claude', which is no node",
        ),
        # Ids are plain words
        (
            set_key(lambda d: node(d, "dialer"), "id", "g:dialer"),
            "node 'g:dialer': id 'g:dialer' must be lowercase letters and digits joined by _ or -",
        ),
        (
            set_key(lambda d: node(d, "dialer"), "id", "Dialer"),
            "node 'Dialer': id 'Dialer' must be lowercase letters and digits",
        ),
        (
            set_key(lambda d: node(d, "dialer"), "id", "dialer_"),
            "node 'dialer_': id 'dialer_' must be lowercase letters and digits",
        ),
        (
            set_key(lambda d: d["topIntegrations"][0], "id", "live kit"),
            "topIntegrations[0]: id 'live kit' must be lowercase letters and digits",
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


def test_a_header_entry_lights_the_node_its_id_names_whatever_its_domain(doc):
    doc["topTools"][1]["domain"] = "sox.sourceforge.net"
    assert check(doc).errors == []
    assert validate_map.lights(doc["topTools"][1], doc["graph"]["nodes"]) == ["ffmpeg"]


@pytest.mark.parametrize(
    ("target", "key"),
    [
        (lambda d: d["project"], "name"),
        (lambda d: d["project"], "tagline"),
        (patient, "label"),
        (patient, "sub"),
        (patient, "group"),
        (patient, "detail"),
        (patient, "sourceMatch"),
        (lambda d: node(d, "haiku"), "domain"),
        (lambda d: edge(d, "session", "patient"), "label"),
        (lambda d: d["topTools"][1], "label"),
    ],
    ids=[
        "project.name",
        "project.tagline",
        "node.label",
        "node.sub",
        "node.group",
        "node.detail",
        "node.sourceMatch",
        "node.domain",
        "edge.label",
        "header.label",
    ],
)
@pytest.mark.parametrize("char", ["\n", "\t", "\x00"], ids=["newline", "tab", "nul"])
def test_text_with_a_control_character_is_an_error(doc, target, key, char):
    value = target(doc)[key]
    target(doc)[key] = value[:3] + char + value[3:]
    problem = f"{key} contains a control character (U+{ord(char):04X})"
    errors = check(doc).errors
    assert any(error.endswith(problem) for error in errors), errors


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
        # A path is written plainly, so that the browser and this check resolve it alike.
        ("src/./soop/patient.py:109", "is not a plain path"),
        ("src/soop/../soop/patient.py:109", "is not a plain path"),
        ("./src/soop/patient.py:109", "is not a plain path"),
        ("src//soop/patient.py:109", "is not a plain path"),
        ("scenarios//", "is not a plain path"),
        ("scenarios/./", "is not a plain path"),
        ("/etc/hostname", "not an absolute one"),
        (PATIENT_PY + "/", "ends in / but names a file"),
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


def tiny(source_ref=None, source_match=None):
    """A small valid map, for checks that need their own files."""
    first = {"id": "a", "label": "A", "kind": "service", "group": "Pair"}
    if source_ref:
        first["sourceRef"] = source_ref
    if source_match:
        first["sourceMatch"] = source_match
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


def test_a_symlink_out_of_the_repository_is_refused(tmp_path):
    repo, outside = tmp_path / "repo", tmp_path / "outside.py"
    repo.mkdir()
    outside.write_text("def f():\n", encoding="utf-8")
    (repo / "link.py").symlink_to(outside)
    report = check(tiny("link.py:1", "def f("), repo=repo, icons=repo)
    assert report.errors == ["node 'a': sourceRef 'link.py:1' leaves the repository"]


# --- Line pins ---


CODE = "import os\n\n\ndef f():\n    return os.sep\n"  # def f( is on line 4


def pinned(tmp_path, code, ref, match):
    (tmp_path / "code.py").write_text(code, encoding="utf-8")
    return check(tiny(ref, match), repo=tmp_path, icons=tmp_path).errors


def test_a_pin_on_its_source_match_is_clean(tmp_path):
    assert pinned(tmp_path, CODE, "code.py:4", "def f(") == []


def test_a_pin_the_code_moved_away_from_names_the_line_to_move_it_to(tmp_path):
    assert pinned(tmp_path, "# new\n" + CODE, "code.py:4", "def f(") == [
        "node 'a': sourceRef 'code.py:4' no longer holds 'def f(' "
        "(it is on line 5; run validate_map.py --emit-pins)"
    ]


def test_a_pin_past_the_end_names_the_line_to_move_it_to(tmp_path):
    assert pinned(tmp_path, CODE, "code.py:9", "def f(") == [
        "node 'a': sourceRef 'code.py:9' is past the end of the file (5 lines), so it no longer "
        "holds 'def f(' (it is on line 4; run validate_map.py --emit-pins)"
    ]


def test_a_source_match_on_several_lines_is_ambiguous(tmp_path):
    code = CODE + "\n\ndef f(x):\n    return x\n"  # def f( is on lines 4 and 8
    assert pinned(tmp_path, code, "code.py:4", "def f(") == [
        "node 'a': sourceMatch 'def f(' is on 2 lines of code.py (4, 8); "
        "pick text that is on one line"
    ]
    assert pinned(tmp_path, code, "code.py:5", "def f(") == [
        "node 'a': sourceRef 'code.py:5' no longer holds 'def f(' "
        "(it is on lines 4, 8; pick a sourceMatch that is on one line)"
    ]


def test_a_source_match_on_no_line_is_an_error(tmp_path):
    assert pinned(tmp_path, CODE, "code.py:4", "def g(") == [
        "node 'a': sourceRef 'code.py:4' no longer holds 'def g(' (it is on no line of the file)"
    ]


def test_a_line_pin_needs_a_source_match_and_a_source_match_needs_a_line(tmp_path):
    assert pinned(tmp_path, CODE, "code.py:4", None) == [
        "node 'a': sourceRef 'code.py:4' pins a line, so the node needs a sourceMatch"
    ]
    assert pinned(tmp_path, CODE, "code.py", "def f(") == [
        "node 'a': sourceMatch 'def f(' needs a sourceRef with a line (path:line)"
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
    assert f"{MAP}: ok: 44 nodes, 65 edges" in capsys.readouterr().out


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


# --- Moving line pins ---


def hand_map(*pins):
    """A map's text laid out by hand, as soop-map.json is, with one node per (ref, match)."""
    cards = "".join(
        f'      {{ "id": "n{i}", "label": "N{i}", "kind": "service",\n'
        f'        "sourceRef": {json.dumps(ref)}, "sourceMatch": {json.dumps(match)} }},\n'
        for i, (ref, match) in enumerate(pins)
    )
    return (
        '{\n  "version": 1,\n'
        '  "project": { "name": "tiny", "slug": "tiny", "date": "2026-11-05" },\n'
        '  "stats": { "agents": 0, "models": 0, "tools": 0, "integrations": 0 },\n'
        '  "topModels": [], "topTools": [], "topIntegrations": [],\n'
        '  "graph": {\n    "nodes": [\n'
        f"{cards}"
        '      { "id": "store", "label": "Store", "kind": "store" }\n'
        '    ],\n    "edges": [ { "from": "n0", "to": "store", "kind": "writes" } ]\n  }\n}\n'
    )


def copy_patient(tmp_path, doc, lines_above=0):
    """src/soop/patient.py copied under tmp_path, with lines added at the top; the patient
    node's pin and the line its sourceMatch is on in the copy."""
    ref, match = patient(doc)["sourceRef"], patient(doc)["sourceMatch"]
    target = tmp_path / PATIENT_PY
    target.parent.mkdir(parents=True)
    target.write_text(
        "# new\n" * lines_above + Path(PATIENT_PY).read_text(encoding="utf-8"), encoding="utf-8"
    )
    (line,) = [
        i
        for i, text in enumerate(target.read_text(encoding="utf-8").splitlines(), 1)
        if match in text
    ]
    return ref, match, line


def test_emit_pins_moves_a_drifted_pin_and_keeps_the_formatting(tmp_path, doc, capsys):
    ref, match, line = copy_patient(tmp_path, doc, lines_above=1)
    path = tmp_path / "map.json"
    path.write_text(hand_map((ref, match)), encoding="utf-8")
    command = [str(path), "--repo", str(tmp_path)]

    assert validate_map.main(command) == 1
    assert (
        f"sourceRef {ref!r} no longer holds {match!r} "
        f"(it is on line {line}; run validate_map.py --emit-pins)"
    ) in capsys.readouterr().err

    assert validate_map.main([*command, "--emit-pins"]) == 0
    moved = f"{PATIENT_PY}:{line}"
    assert path.read_text(encoding="utf-8") == hand_map((moved, match))
    out = capsys.readouterr().out
    assert f"node 'n0': moved {ref!r} to line {line}" in out
    assert f"{path}: ok: 2 nodes" in out

    assert validate_map.main([*command, "--emit-pins"]) == 0
    assert "every pin is on its sourceMatch" in capsys.readouterr().out


def test_emit_pins_moves_each_pin_from_where_it_was(tmp_path):
    # Line 4 moves to 5 and line 5 to 6: rewriting one at a time would find two "code.py:5".
    (tmp_path / "code.py").write_text("# new\n\n\n\ndef f():\ndef g():\n", encoding="utf-8")
    text = hand_map(("code.py:4", "def f("), ("code.py:5", "def g("))
    result = validate_map.repin(text, json.loads(text), tmp_path)
    assert result.refused == []
    assert result.text == hand_map(("code.py:5", "def f("), ("code.py:6", "def g("))
    assert result.moved == [
        "node 'n0': moved 'code.py:4' to line 5",
        "node 'n1': moved 'code.py:5' to line 6",
    ]


def test_emit_pins_leaves_an_ambiguous_pin_for_the_check(tmp_path, capsys):
    (tmp_path / "code.py").write_text("# new\ndef f():\ndef f(x):\n", encoding="utf-8")
    path = tmp_path / "map.json"
    path.write_text(hand_map(("code.py:1", "def f(")), encoding="utf-8")
    assert validate_map.main([str(path), "--repo", str(tmp_path), "--emit-pins"]) == 1
    assert path.read_text(encoding="utf-8") == hand_map(("code.py:1", "def f("))
    assert "(it is on lines 2, 3; pick a sourceMatch" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("text", "count"),
    [
        (hand_map(("code.py:1", "def f("), ("code.py:1", "def f(")), "2 times"),
        (hand_map(("code.py:1", "def f(")).replace('"sourceRef": ', '"sourceRef":'), "0 times"),
    ],
    ids=["twice", "spaced-otherwise"],
)
def test_emit_pins_refuses_a_pin_it_cannot_find_once(tmp_path, capsys, text, count):
    (tmp_path / "code.py").write_text("# new\ndef f():\n", encoding="utf-8")
    path = tmp_path / "map.json"
    path.write_text(text, encoding="utf-8")
    assert validate_map.main([str(path), "--repo", str(tmp_path), "--emit-pins"]) == 1
    assert path.read_text(encoding="utf-8") == text
    err = capsys.readouterr().err
    moving = 'cannot move \'code.py:1\' to line 2: the text "sourceRef": "code.py:1"'
    assert f"{moving} is in the map {count}" in err
    assert "edit it by hand" in err


def test_emit_pins_runs_before_the_list_is_written(tmp_path, doc):
    ref, match, line = copy_patient(tmp_path, doc, lines_above=3)
    path = tmp_path / "map.json"
    path.write_text(hand_map((ref, match)), encoding="utf-8")
    page = tmp_path / "index.md"
    page.write_text(
        f'<div data-repo="{REPO_URL}">\n<!-- map-fallback:start -->\n<!-- map-fallback:end -->\n',
        encoding="utf-8",
    )
    command = [str(path), "--repo", str(tmp_path), "--emit-pins", "--emit-fallback"]
    assert validate_map.main(command) == 0
    assert f'"sourceRef": "{PATIENT_PY}:{line}"' in path.read_text(encoding="utf-8")
    assert f'href="{REPO_URL}{PATIENT_PY}#L{line}"' in page.read_text(encoding="utf-8")


@pytest.mark.parametrize("other", ["--emit-pins", "--emit-fallback"])
def test_emit_icons_is_a_step_of_its_own(tmp_path, other):
    with pytest.raises(SystemExit) as stopped:
        validate_map.main([str(tmp_path / "map.json"), "--emit-icons", other])
    assert stopped.value.code == 2
