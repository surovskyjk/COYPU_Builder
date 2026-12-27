"""T-232 criteria 2, 3 and 5 and contracts 1, 2 and 6: the MCP tool table generated from the method registry.

The schemas validate recorded example calls taken from the backend tests' own requests; the tools of the old
hand-written table keep their names, write flags and curated texts; and the write, scope and destructive rules
are checked against the server's own read-scope predicate, never against the formula they are built from.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

pytest.importorskip("mcp")
jsonschema = pytest.importorskip("jsonschema")

from coypu_mcp import server, tools  # noqa: E402
from coypu_mcp.exclusions import EXCLUDED  # noqa: E402
from coypu_protocol.messages import METHODS, MethodSpec, Stability  # noqa: E402
from coypu_server.app import _refused_to_read  # noqa: E402

BY_METHOD: dict[str, MethodSpec] = {spec.name: spec for spec in METHODS}

# The hand-written table this one replaces (T-146): each tool with its write flag and its curated text.
OLD_TABLE: dict[str, tuple[bool, str]] = {
    "project_get": (
        False,
        "Return the open project: its CRS, base point, alignments, name, path and whether it has unsaved "
        "changes. Fails with E_NO_PROJECT until a project is opened or created.",
    ),
    "source_list": (
        False,
        "List the data sources of the open project with their kind, name, format, object count and licence.",
    ),
    "source_get": (False, "Return one data source's dataset record by its source_id."),
    "run_list": (
        False,
        "List the kinematic runs of the open project with their stations, durations, stops and warnings.",
    ),
    "run_get": (
        False,
        "Return one kinematic run's summary and stops by its run_id. Its sampled columns are binary and are "
        "listed by name and size, not sent.",
    ),
    "alignment_ground_profile": (
        False,
        "Sample the ground line and the cut and fill volumes under one alignment. Returns the scalars and "
        "flags; the sampled arrays are listed by name and size, not sent.",
    ),
    "catalogue_vehicles": (
        False,
        "List the vehicle specifications of the built-in catalogue, with their keys and dynamics.",
    ),
    "crs_search": (False, "Search the coordinate reference systems by an EPSG code or words of a name."),
    "import_formats": (
        False,
        "List the file formats the importer reads, with their readers and online providers.",
    ),
    "import_inspect": (
        False,
        "Read a file's metadata (format, extent, object counts, CRS hints) without importing it. An online "
        "provider (`provider`, with `query`) needs --allow-writes: it reaches the network and writes the "
        "provider cache.",
    ),
    "plugins_list": (
        False,
        "List the backend's reader and provider plugins with their version and load state.",
    ),
    "view_screenshot": (
        False,
        "Capture the 3D view of the app the user has open, as a PNG image you can look at. Without "
        "include_ui it is the 3D view only; with it, the whole app window. It needs the app running: in a "
        "private session, with no app attached, it fails. It never changes the view.",
    ),
    "project_open": (
        False,
        "Open a saved .coypub project file for reading, as the assistant's private project, replacing that "
        "private project. It takes no lock, so it never blocks the app, and its changes are refused. It "
        "never changes the project open in the app or a file of yours. It may fetch the project's online "
        "sources again, and it keeps its working copies in a private store.",
    ),
    "project_new": (
        False,
        "Replace the assistant's private working project with an empty one. It never changes the project "
        "open in the app or a file of yours.",
    ),
    "project_save": (
        True,
        "Save the open project to a .coypub file: its own file, or a new path given as absolute. A file that "
        "another program replaced meanwhile is not overwritten: ask the user before you pass `overwrite`.",
    ),
    "import_run": (
        True,
        "Import terrain, imagery or other data files, or an online provider's data, as a project source.",
    ),
    "import_landxml": (True, "Import the alignments of a LandXML file into the project."),
    "import_coypu": (True, "Import a COYPU .coypu bundle: its alignments, runs, stops and trainsets."),
    "source_update": (
        True,
        "Rename a data source or change its attribution, licence, surface-model flag or visibility.",
    ),
    "source_remove": (
        True,
        "Remove a data source from the open project. Its file on disk is untouched until the next save.",
    ),
    "alignment_update": (True, "Rename an alignment or change its profile-idealised flag."),
    "alignment_envelope": (
        True,
        "Write the corridor envelope of the project's alignments to an absolute file outside the "
        "repository, as GeoJSON or Shapefile.",
    ),
    "trainset_create": (True, "Create a trainset from a catalogue specification key and a number of units."),
}

# The methods that write a file or run a program, named here rather than derived from their effects: a read
# tool among them would let a read-only session write.
FILE_WRITING = {
    "project.save",
    "alignment.envelope",
    "ifc.export",
    "gltf.export",
    "report.export",
    "checks.export_report",  # T-293
    "timetable.export",  # T-311
    "design.export_setting_out",  # T-309
    "drawing.export",
    "export.model_dxf",
    "design.export_landxml",
    "design.export_csv",
    "review.export_bcf",
    "history.export_recipe",
    "render.offline",
    "render.encode",
    "project.pack",  # T-312
    "reference.set_root",
}
RUNS_A_PROGRAM = {"render.status", "render.offline", "render.encode"}

_ID = "0f8b2c64-7e41-4a6b-9d0e-1c2a3b4c5d6e"
_OTHER = "6a1d9e33-2b7c-4f80-8e15-0a9b8c7d6e5f"
_REF = "eeb894b6238564db36b42fcca7f9ae562b2a0750d80485907889f7755bbc0992"

# Twenty recorded calls, each from a backend test's own request (the file named beside it), with its ids
# replaced by fixed ones.
RECORDED_CALLS: list[tuple[str, dict[str, Any]]] = [
    ("project.new", {"crs": "EPSG:5514"}),  # test_mcp_server.py
    (
        "design.edit",
        {"design_id": _ID, "edit": {"kind": "delete_vpi", "index": 1}},
    ),  # test_alignment_bands.py
    (
        "structure.place",
        {"alignment_id": _ID, "s_from": 16640.0, "s_to": 16760.0, "family": "bridge_beam_spans_max30"},
    ),  # drawing_set_support.py, with scenario 1's range
    ("variant.create", {"name": "Variant B"}),  # e2e/test_exit_phase2.py
    (
        "stage.create",
        {"name": "Stage 1", "planned_start": "2027-04-01", "planned_end": "2027-10-31"},
    ),  # ifc_fixture
    ("entity.set_stage", {"ids": [_ID], "stage_id": _OTHER}),  # drawing_set_support.py
    ("wbs.apply_template", {"builtin": "example"}),  # test_wbs_commands.py
    ("review.create", {"title": "Copy", "description": "imported"}),  # test_review_commands.py
    (
        "measure.points",
        {"points": [{"e": -733000.0, "n": -1024800.0, "h": 200.0, "snap": False}], "design_id": _ID},
    ),  # test_measure.py
    ("alignment.envelope", {"path": "/projects/corridor.shp", "cap": "flat"}),  # test_corridor_envelope.py
    ("history.goto", {"seq": 3}),  # e2e/test_exit_phase2.py
    ("corridor.build", {"design_id": _ID, "spacing_m": 5.0}),  # drawing_set_support.py
    ("ifc.export", {"path": "/projects/model.ifc", "overwrite": True, "options": {}}),  # ifc_b_support.py
    ("quantities.get", {"group_by": ["code"]}),  # test_estimate.py
    ("checks.note", {"issue_id": "d0ef6efb3f1241b4", "text": "fine", "accepted": True}),  # test_bcf_issues.py
    ("design.add_parallel", {"reference_id": _ID, "side": 1, "rule": {"d": 4.0}}),  # test_checks_live.py
    (
        "report.export",
        {"path": "/projects/quantities.csv", "format": "csv", "group_by": ["code"], "overwrite": False},
    ),  # test_report_export.py
    (
        "section.assign",
        {
            "design_id": _ID,
            "regions": [
                {
                    "station_from": 13000.0,
                    "station_to": 13200.0,
                    "section_ref": _REF,
                    "bindings": {},
                    "parameter_overrides": {},
                }
            ],
        },
    ),  # fixtures/scenarios/scenario_1/recipe.yaml
    (
        "junction.place",
        {
            "family": "heavy_rail_crossover_r300_1in9",
            "placement": {"main": _ID, "station": 13300.0, "hand": "left", "direction": 1, "second": _OTHER},
        },
    ),  # fixtures/scenarios/scenario_1/recipe.yaml
    (
        "generator.create",
        {
            "kind": "rule",
            "ref": "",
            "spec": {
                "kind": "rule",
                "rule": "example_catenary",
                "inputs": {"tracks": [{"design": _ID, "s_from": 13000.0, "s_to": 17600.0}], "side": -1},
            },
            "parameters": {"mast_offset": 7.0},
            "name": "Catenary 1",
        },
    ),  # fixtures/scenarios/scenario_1/recipe.yaml
]


def _tool_of(method: str) -> tools.ToolSpec:
    spec = tools.tool_named(tools.tool_name(method))
    assert spec is not None, method
    return spec


# --- contract 1: the generated table ----------------------------------------------------------------------


def test_the_table_is_every_method_not_excluded_and_not_internal_in_registry_order():
    expected = [
        spec.name
        for spec in METHODS
        if spec.name not in EXCLUDED and spec.stability is not Stability.INTERNAL
    ]
    assert sorted(spec.method for spec in tools.ALL_TOOLS) == sorted(expected)
    assert [spec.method for spec in tools.READ_TOOLS] == [
        name for name in expected if not _tool_of(name).writes
    ]
    assert tools.ALL_TOOLS == tools.READ_TOOLS + tools.WRITE_TOOLS
    assert len({spec.tool for spec in tools.ALL_TOOLS}) == len(tools.ALL_TOOLS)


def test_a_tool_is_named_after_its_method_except_the_screenshot():
    for spec in tools.ALL_TOOLS:
        if spec.method == "view.capture":
            assert spec.tool == "view_screenshot"
        else:
            assert spec.tool == spec.method.replace(".", "_"), spec.tool


def test_an_internal_method_of_a_fake_registry_is_never_a_tool_even_when_not_excluded():
    internal = MethodSpec(
        name="x.app_only",
        summary="Only the app.",
        stability=Stability.INTERNAL,
        mutates=False,
        params=None,
        result=None,
    )
    public = MethodSpec(
        name="x.read",
        summary="Read it.",
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=None,
    )
    table = tools.build_tools([internal, public], excluded={})
    assert [spec.method for spec in table] == ["x.read"]
    assert table[0].summary == "Read it." + tools.EXPERIMENTAL_SUFFIX
    assert not any(BY_METHOD[spec.method].stability is Stability.INTERNAL for spec in tools.ALL_TOOLS)


def test_a_generated_summary_is_the_methods_own_with_the_suffix():
    for spec in tools.ALL_TOOLS:
        if spec.method not in tools.SUMMARY_OVERRIDES:
            assert spec.summary == BY_METHOD[spec.method].summary + tools.EXPERIMENTAL_SUFFIX, spec.tool


# --- writes: the server's own read-scope rule (ADR 0010, decision 3) --------------------------------------


def test_every_read_tool_is_a_method_a_read_connection_may_call():
    for spec in tools.visible_tools(allow_writes=False, joined=True):
        assert _refused_to_read(BY_METHOD[spec.method], None) is None, spec.tool


def test_every_write_tool_is_refused_to_a_read_connection():
    for spec in tools.WRITE_TOOLS:
        assert _refused_to_read(BY_METHOD[spec.method], None) is not None, spec.tool


def test_the_methods_that_write_files_or_run_programs_are_write_tools_and_say_so():
    for method in FILE_WRITING | RUNS_A_PROGRAM:
        spec = _tool_of(method)
        assert spec.writes, method
        description = tools.describe(spec).description
        if method in FILE_WRITING:
            assert "writes files" in description, method
        if method in RUNS_A_PROGRAM:
            assert "runs a program" in description, method
    effects = {spec.name for spec in METHODS if {"file_write", "process_run"} & set(spec.effects)}
    assert effects - set(EXCLUDED) == FILE_WRITING | RUNS_A_PROGRAM


def test_render_status_runs_a_program_so_it_is_a_write_tool():
    assert BY_METHOD["render.status"].mutates is False
    assert _tool_of("render.status").writes is True


def test_project_open_and_new_are_the_named_override_read_privately_and_written_when_joined():
    assert tools.PRIVATE_SESSION_READS == {"project.open", "project.new"}
    for method in tools.PRIVATE_SESSION_READS:
        assert BY_METHOD[method].mutates is True
        spec = _tool_of(method)
        assert spec.writes is False
        assert spec in tools.visible_tools(False, joined=False)
        assert spec not in tools.visible_tools(False, joined=True)
        assert spec in tools.visible_tools(True, joined=True)
        assert tools.needs_writes(spec, joined=True) and not tools.needs_writes(spec, joined=False)
        assert tools.describe(spec, joined=True).annotations.destructive_hint is True
    other = [spec for spec in METHODS if spec.mutates and spec.name not in tools.PRIVATE_SESSION_READS]
    assert all(_tool_of(spec.name).writes for spec in other if spec.name not in EXCLUDED)


# --- criterion 2: schemas ---------------------------------------------------------------------------------


def test_every_schema_is_valid_draft_2020_12_with_no_reference():
    for spec in tools.ALL_TOOLS:
        schema = tools.params_schema(spec.method)
        jsonschema.Draft202012Validator.check_schema(schema)
        text = json.dumps(schema)
        assert "$ref" not in text and "$defs" not in text, spec.tool


def test_twenty_recorded_calls_validate_against_their_tools_schemas():
    assert len(RECORDED_CALLS) == 20
    assert len({method for method, _ in RECORDED_CALLS}) == 20
    for method, arguments in RECORDED_CALLS:
        spec = _tool_of(method)
        assert tools.argument_problem(tools.params_schema(spec.method), arguments) is None, method


def test_a_recorded_call_with_a_wrong_field_is_refused_by_its_schema():
    problem = tools.argument_problem(tools.params_schema("junction.place"), {"family": 3, "placement": {}})
    assert problem is not None and "family" in problem


# --- criterion 3: compatibility with the old table, and contract 2's overrides ---------------------------


def test_every_tool_of_the_old_table_keeps_its_name_write_flag_and_curated_text():
    for name, (writes, text) in OLD_TABLE.items():
        spec = tools.tool_named(name)
        assert spec is not None, name
        assert spec.writes is writes, name
        assert spec.summary == text + tools.EXPERIMENTAL_SUFFIX, name
        assert tools.describe(spec).description.startswith(spec.summary + "\n"), name


def test_every_override_names_an_exposed_method():
    exposed = {spec.method for spec in tools.ALL_TOOLS}
    assert set(tools.SUMMARY_OVERRIDES) <= exposed
    assert {tools.tool_name(method) for method in tools.SUMMARY_OVERRIDES} >= set(OLD_TABLE)


def test_job_cancel_says_it_cannot_stop_the_assistants_own_job():
    description = tools.describe(_tool_of("job.cancel")).description
    assert "one request at a time" in description
    assert "cannot stop the assistant's own job" in description


# --- descriptions: the summary once, at most 1 000 characters, cut at a sentence ----------------------


def test_every_description_is_within_the_limit_and_names_its_method_and_stability():
    for joined in (False, True):
        for spec in tools.visible_tools(True, joined):
            description = tools.describe(spec, joined).description
            assert len(description) <= tools.DESCRIPTION_LIMIT, spec.tool
            assert f"Backend method {spec.method} (experimental)" in description, spec.tool


def test_a_generated_description_holds_the_summary_once():
    for spec in tools.ALL_TOOLS:
        if spec.method in tools.SUMMARY_OVERRIDES:
            continue
        summary = BY_METHOD[spec.method].summary
        description = tools.describe(spec).description
        first = summary.split(". ")[0]
        assert description.count(first) == 1, spec.tool
        if len(summary) < 700:
            assert tools.CUT_POINTER not in description, spec.tool
            assert description.startswith(summary), spec.tool


def test_a_long_summary_is_cut_at_a_sentence_end_with_the_pointer():
    cut = [spec for spec in tools.ALL_TOOLS if tools.CUT_POINTER in tools.describe(spec).description]
    assert "context_mesh" not in {spec.tool for spec in cut}  # excluded, the longest of all
    assert {"import_run", "kinematics_compute", "report_export"} <= {spec.tool for spec in cut}
    for spec in cut:
        description = tools.describe(spec).description
        kept = description.partition(tools.CUT_POINTER)[0]
        method_line = f"Backend method {spec.method} (experimental): "
        body = kept.partition(method_line)[2] if spec.method in tools.SUMMARY_OVERRIDES else kept
        assert body.endswith((".", ")", "`")), spec.tool
        assert BY_METHOD[spec.method].summary.startswith(body), spec.tool


def test_cut_at_sentence_keeps_whole_sentences_and_skips_an_abbreviation():
    text = "One two. Three, e.g. four. Five six."
    assert tools.cut_at_sentence(text, 100) == text
    assert tools.cut_at_sentence(text, 25) == "One two."
    assert tools.cut_at_sentence(text, 26) == "One two. Three, e.g. four."
    assert tools.cut_at_sentence(text, 5) == ""


# --- contract 6 and criterion 5: destructive hints and scopes -----------------------------------------


def test_the_destructive_set_is_every_delete_and_remove_write_tool_with_its_hint():
    expected = {spec.tool for spec in tools.WRITE_TOOLS if spec.method.endswith((".delete", ".remove"))}
    assert tools.DESTRUCTIVE_WRITES == expected
    assert {"variant_delete", "wbs_delete", "review_delete", "source_remove"} <= expected
    for spec in tools.WRITE_TOOLS:
        hint = tools.describe(spec).annotations.destructive_hint
        assert (hint is True) is (spec.tool in expected), spec.tool


def test_without_the_flag_no_write_tool_is_listed():
    listed = {spec.tool for spec in tools.visible_tools(False)} | {
        spec.tool for spec in tools.visible_tools(False, joined=True)
    }
    assert not listed & {spec.tool for spec in tools.WRITE_TOOLS}
    assert not any(tools.needs_writes(spec, joined=True) for spec in tools.visible_tools(False, joined=True))


class _Untouched:
    """A backend session that fails the test when the server uses it."""

    joined = False

    async def request(self, method, params=None):
        raise AssertionError(f"the backend was asked for {method}")

    async def link(self):
        raise AssertionError("the server connected")

    def take_notices(self):
        return ()


@pytest.mark.parametrize("spec", tools.WRITE_TOOLS, ids=lambda spec: spec.tool)
async def test_a_write_tool_called_by_name_without_the_flag_is_refused_before_the_backend(spec):
    result = await server.call_tool(_Untouched(), False, spec.tool, {})
    assert result.is_error
    assert "--allow-writes" in result.content[0].text
