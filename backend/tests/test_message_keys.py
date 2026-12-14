"""The keyed-message wire shape (ADR 0019, T-168 Part B).

Every warning list in the protocol has a parallel list of keyed references. The keyed fields default to empty,
so an older client still reads the English. The keyed templates of io-gis and the server are checked
by the tests below; the other packages' sentences are not keyed yet (see `PENDING_MODULES`).
"""

from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path

import msgspec
import pytest

from coypu_design.alignment import vertical_design
from coypu_design.alignment.alignment_design import Infeasible, Issue
from coypu_design.message_keys import MESSAGES as DESIGN_MESSAGES
from coypu_io_gis import envelope
from coypu_io_gis.message_keys import MESSAGES as GIS_MESSAGES
from coypu_io_gis.providers import fetch
from coypu_io_gis.sources import runner
from coypu_io_gis.sources.registry import InspectReport
from coypu_kernel.messages import KEY_PATTERN, MessageError, argument_names, keyed, render
from coypu_model.sources import ImportSettings, SourceKind
from coypu_protocol import messages
from coypu_protocol.messages import MessageRef
from coypu_server import design_commands, handlers
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES as SERVER_MESSAGES


def _protocol_structs() -> list[type[msgspec.Struct]]:
    return [
        cls
        for _, cls in inspect.getmembers(messages, inspect.isclass)
        if issubclass(cls, msgspec.Struct) and cls.__module__ == messages.__name__
    ]


def _with_warnings() -> list[type[msgspec.Struct]]:
    return [cls for cls in _protocol_structs() if "warnings" in cls.__struct_fields__]


def test_error_info_keeps_its_english_and_defaults_the_key_and_args() -> None:
    info = messages.ErrorInfo(code="E_BAD_PARAMS", message="a sentence")
    assert info.key == ""
    assert info.args == {}
    encoded = msgspec.json.decode(msgspec.json.encode(info))
    assert encoded == {"code": "E_BAD_PARAMS", "message": "a sentence", "key": "", "args": {}}


def test_error_info_carries_a_key_and_named_args() -> None:
    info = messages.ErrorInfo(code="E_X", message="m", key="import.no_crs", args={"count": 3, "scale": 2.5})
    assert (info.key, info.args) == ("import.no_crs", {"count": 3, "scale": 2.5})


def test_message_ref_holds_a_key_raw_args_and_the_english() -> None:
    ref = messages.MessageRef(key="import.no_crs", args={"count": 3}, message="a sentence")
    assert (ref.key, ref.args, ref.message) == ("import.no_crs", {"count": 3}, "a sentence")


def test_every_warning_list_has_a_parallel_list_of_keyed_references() -> None:
    with_warnings = _with_warnings()
    assert len(with_warnings) >= 10
    for cls in with_warnings:
        names = cls.__struct_fields__
        assert "warning_refs" in names, cls.__name__
        assert names.index("warning_refs") == names.index("warnings") + 1, cls.__name__


def test_warning_refs_default_to_empty_so_existing_results_still_decode() -> None:
    for cls in _with_warnings():
        fields = {field.name: field for field in msgspec.structs.fields(cls)}
        assert fields["warning_refs"].default == (), cls.__name__


# --- keyed templates (ADR 0019, T-184) ----------------------------------------------------------
#
# The swept sites are the modules whose user-facing sentences are all keyed. The walk below reads each one,
# and `SWEPT_MODULES` names the functions it covers (None: the whole module). `ALLOW_LIST` gives a reason for
# any module that still builds a sentence outside a template; it is empty. `PENDING_MODULES` lists what is
# not keyed yet, so a gap is written down rather than silent.
REPO = Path(__file__).resolve().parents[2]
SWEPT_MODULES: dict[str, tuple[str, ...] | None] = {
    "backend/packages/io-gis/src/coypu_io_gis/envelope.py": None,
    "backend/packages/server/src/coypu_server/handlers.py": (
        "_checked_output_path",
        "handle_alignment_envelope",
    ),
    "backend/packages/design/src/coypu_design/alignment/vertical_design.py": None,
}
ALLOW_LIST: dict[str, str] = {}
PENDING_MODULES = (
    "io-gis (except envelope.py and the keyed warnings of sources/runner.py), io-landxml, io-coypu, "
    "io-model, "
    "io-mesh, design (except vertical_design.py), document, kernel, model, params, kinematics, cli, mcp, "
    "and server "
    "(except the envelope handler, _checked_output_path and the keyed import and design refusals)"
)
_WORDS = re.compile(r"[A-Za-z]{2,}\s+[A-Za-z]")
_RAISES = {"ValueError", "FileExistsError", "RuntimeError", "TypeError", "OSError"}


def _inline_english(node: ast.AST) -> bool:
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant):
        return isinstance(node.left.value, str)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _inline_english(node.left) or _inline_english(node.right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "format":
        return isinstance(node.func.value, ast.Constant)
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return bool(_WORDS.search(node.value))
    if isinstance(node, ast.IfExp):
        return _inline_english(node.body) or _inline_english(node.orelse)
    return False


def _callee(call: ast.Call) -> str:
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    return func.attr if isinstance(func, ast.Attribute) else ""


def _inline_sites(source: str, functions: tuple[str, ...] | None) -> list[tuple[int, str]]:
    tree = ast.parse(source)
    scopes = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)]
    if functions is not None:
        scopes = [node for node in scopes if node.name in functions]
    hits: list[tuple[int, str]] = []
    for scope in [tree] if functions is None else scopes:
        for node in ast.walk(scope):
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                name = _callee(node.exc)
                if (name in _RAISES or name.endswith(("Error", "Refused", "Refusal"))) and node.exc.args:
                    if _inline_english(node.exc.args[0]):
                        hits.append((node.lineno, f"raise {name}"))
            if isinstance(node, ast.Call) and _callee(node) == "ProtocolError" and len(node.args) >= 2:
                if _inline_english(node.args[1]):
                    hits.append((node.lineno, "ProtocolError"))
            if isinstance(node, ast.Call) and _callee(node) == "append" and len(node.args) == 1:
                pair = node.args[0]
                if isinstance(pair, ast.Tuple) and len(pair.elts) == 2 and _inline_english(pair.elts[1]):
                    hits.append((node.lineno, "append"))
    return hits


def test_render_fills_named_arguments_and_keeps_the_english() -> None:
    assert render(GIS_MESSAGES, "envelope.cap", {"cap": "x"}) == "cap must be 'round' or 'flat', got 'x'"
    assert render(GIS_MESSAGES, "envelope.buffer_range", {"max_m": 5000.0, "buffer_m": -2.5}) == (
        "buffer_m must be > 0 and at most 5000 m, got -2.5"
    )
    with pytest.raises(KeyError):
        render(GIS_MESSAGES, "envelope.cap", {})


def test_argument_names_are_named_fields_only() -> None:
    assert argument_names("a {x} b {y:.2f} c {x}") == ("x", "y")
    for table in (GIS_MESSAGES, SERVER_MESSAGES):
        for key, template in table.items():
            assert KEY_PATTERN.match(key), key
            for name in argument_names(template):
                assert name.isidentifier(), (key, name)
            assert "{}" not in template, key


def test_keys_are_declared_once_across_the_tables() -> None:
    assert not set(GIS_MESSAGES) & set(SERVER_MESSAGES)


def test_keyed_error_carries_its_key_values_and_english() -> None:
    error = keyed(GIS_MESSAGES, "envelope.unknown_crs", epsg=99999, reason="bad")
    assert isinstance(error, ValueError)
    assert (error.key, error.message_args, error.message, str(error)) == (
        "envelope.unknown_crs",
        {"epsg": 99999, "reason": "bad"},
        "unknown output CRS EPSG:99999: bad",
        "unknown output CRS EPSG:99999: bad",
    )
    with pytest.raises(MessageError) as raised:
        raise error
    assert raised.value.key == "envelope.unknown_crs"


def test_buffer_refusal_is_keyed_with_raw_values() -> None:
    with pytest.raises(MessageError) as raised:
        envelope.EnvelopeOptions(buffer_m=-1.0)
    assert raised.value.key == "envelope.buffer_range"
    assert raised.value.message_args == {"max_m": envelope.MAX_BUFFER_M, "buffer_m": -1.0}
    assert raised.value.message == "buffer_m must be > 0 and at most 5000 m, got -1.0"


def test_overwrite_refusal_names_its_files(tmp_path: Path) -> None:
    existing = tmp_path / "corridor.geojson"
    existing.write_text("{}", encoding="utf-8")
    with pytest.raises(envelope.OverwriteRefused) as raised:
        envelope.check_overwrite(existing, overwrite=False)
    assert raised.value.names == "corridor.geojson"
    assert isinstance(raised.value, FileExistsError)
    assert str(raised.value) == (
        "refusing to overwrite existing file(s): corridor.geojson; set overwrite (CLI: --force) to replace"
    )


def test_gis_missing_names_its_module_and_key() -> None:
    error = envelope.GisExtraMissing(
        render(GIS_MESSAGES, "gis.extra_missing", {"module": "shapely"}),
        key="gis.extra_missing",
        args={"module": "shapely"},
    )
    assert error.key == "gis.extra_missing"
    assert error.message_args == {"module": "shapely"}
    assert str(error).startswith("the 'shapely' package is not installed")


def test_output_path_refusal_is_a_keyed_protocol_error() -> None:
    with pytest.raises(ProtocolError) as raised:
        handlers._checked_output_path("relative/corridor.geojson")
    assert raised.value.key == "output.path_not_absolute"
    assert raised.value.message_args == {"path": "relative/corridor.geojson"}
    assert raised.value.message == "path must be absolute, got 'relative/corridor.geojson'"


def test_the_envelope_sites_build_no_inline_english() -> None:
    for relative, functions in SWEPT_MODULES.items():
        if relative in ALLOW_LIST:
            continue
        source = (REPO / relative).read_text(encoding="utf-8")
        assert _inline_sites(source, functions) == [], relative


def test_the_walk_finds_inline_english_in_a_site_that_is_not_keyed() -> None:
    bad = 'def f(x):\n    raise ValueError(f"unknown {x}")\n'
    assert _inline_sites(bad, None) == [(2, "raise ValueError")]
    bad = "def g(c):\n    raise ProtocolError(c, 'the file is not there')\n"
    assert _inline_sites(bad, None) == [(2, "ProtocolError")]
    good = "def h(x):\n    raise keyed(TABLE, 'a.b', x=x)\n"
    assert _inline_sites(good, None) == []


def test_envelope_dialog_compares_keys_not_english() -> None:
    dialog = (REPO / "client/addons/coypu_shell/ui/dialogs/envelope_export_dialog.gd").read_text(
        encoding="utf-8"
    )
    start = dialog.index("static func is_overwrite_refusal")
    end = dialog.index("## The status-bar line")
    region = dialog[start:end]
    assert not re.search(r"\.(contains|begins_with|find|match)\(", region), (
        "English matched in the envelope dialog"
    )
    assert "to_lower()" not in region


# --- T-184 Part B: the design's vertical sentences, the import warnings, the keyed refusals ----------------
#
# The expected sentences are the base commit's output (recorded from the code before this task changed it), so
# a
# template that drifts from its sentence fails here.

BASE_VERTICAL = {
    "not_finite": [(1, "VPI 1 has a non-finite station or height")],
    "too_few": [(0, "a design needs a start VPI and an end VPI")],
    "not_after": [(2, "VPI 2 at station 900.000 m is not after VPI 1")],
    "outside": [(1, "VPI 1 at station 1000.000 m lies outside the alignment")],
    "curve_ends": [(0, "the first and last VPI cannot carry a curve")],
    "radius": [(1, "VPI 1 has radius -3 m, which is not a positive radius")],
    "overlap_between": [
        (
            1,
            "the vertical curves at VPI 1 and VPI 2 overlap by 425.0 m "
            "(their half lengths total 525.0 m across a 100.0 m gap); "
            "reduce a radius or move the VPIs 425.0 m apart",
        ),
    ],
}


def _issues_text(issues):
    return [(index, str(error)) for index, error in issues]


def test_the_vertical_sentences_are_byte_identical_to_the_base_commit() -> None:
    cases = {
        "not_finite": ([0.0, float("nan")], [0.0, 1.0], [None, None], 0.0, None),
        "too_few": ([0.0], [0.0], [None], 0.0, None),
        "not_after": ([0.0, 1000.0, 900.0], [0.0, 1.0, 2.0], [None, None, None], 0.0, None),
        "outside": ([0.0, 1000.0], [0.0, 1.0], [None, None], 0.0, 500.0),
        "curve_ends": ([0.0, 1000.0, 2000.0], [0.0, 1.0, 0.0], [5000.0, None, None], 0.0, None),
        "radius": ([0.0, 1000.0, 2000.0], [0.0, 1.0, 0.0], [None, -3.0, None], 0.0, None),
        "overlap_between": (
            [0.0, 1000.0, 1100.0, 2000.0],
            [0.0, 10.0, 0.0, 0.0],
            [None, 5000.0, 5000.0, None],
            0.0,
            2000.0,
        ),
    }
    for name, args in cases.items():
        _profile, issues = vertical_design.build_vertical(*args)
        assert _issues_text(issues) == BASE_VERTICAL[name], name


def test_each_vertical_issue_carries_its_key_and_raw_values() -> None:
    _profile, issues = vertical_design.build_vertical(
        [0.0, 1000.0, 900.0], [0.0, 1.0, 2.0], [None, None, None], 0.0, None
    )
    ((index, error),) = issues
    assert index == 2
    assert error.key == "design.vpi_not_after"
    assert error.message_args == {"index": 2, "station": 900.0, "previous": 1}
    assert error.message == "VPI 2 at station 900.000 m is not after VPI 1"


def test_the_design_templates_are_named_and_keyed() -> None:
    for key, template in DESIGN_MESSAGES.items():
        assert KEY_PATTERN.match(key), key
        for name in argument_names(template):
            assert name.isidentifier(), (key, name)
        assert "{}" not in template, key
    assert not set(DESIGN_MESSAGES) & set(GIS_MESSAGES)


def test_a_single_keyed_design_refusal_keeps_its_key_and_values() -> None:
    issue = Issue(
        "VPI",
        2,
        "VPI 2 at station 900.000 m is not after VPI 1",
        key="design.vpi_not_after",
        args={"index": 2, "station": 900.0, "previous": 1},
    )
    refusal = design_commands.refusal_of(Infeasible([issue]))
    assert isinstance(refusal, ProtocolError)
    assert refusal.key == "design.vpi_not_after"
    assert refusal.message_args == {"index": 2, "station": 900.0, "previous": 1}
    assert refusal.message == "VPI 2 at station 900.000 m is not after VPI 1"


def test_several_design_errors_in_one_refusal_have_no_single_key() -> None:
    first = Issue("VPI", 1, "first", key="design.vpi_outside", args={"index": 1, "station": 1.0})
    second = Issue("VPI", 2, "second")
    refusal = design_commands.refusal_of(Infeasible([first, second]))
    assert refusal.key == ""
    assert refusal.message == "first; second"


def test_the_osm_bad_gateway_is_keyed_and_keeps_its_english() -> None:
    error = fetch.HttpError(
        render(GIS_MESSAGES, "osm.bad_gateway", {"status": 502}),
        502,
        key="osm.bad_gateway",
        message_args={"status": 502},
    )
    assert str(error) == "HTTP 502 from the Overpass server: try later, or choose another server in Settings."
    assert error.key == "osm.bad_gateway"
    assert error.message_args == {"status": 502}
    assert handlers._keyed_fields(error) == {"key": "osm.bad_gateway", "args": {"status": 502}}
    assert handlers._keyed_fields(OSError("plain")) == {}


def _report(declared, warnings, refs):
    return InspectReport(
        format_id="x",
        kind=SourceKind.BUILDINGS,
        declared_crs=declared,
        extent=None,
        counts={},
        suggested=ImportSettings(),
        licence_hint=None,
        warnings=tuple(warnings),
        warning_refs=tuple(refs),
    )


NO_CRS_SENTENCE = (
    "the source declares no coordinate reference system; choose one in the import settings, "
    "it will not be guessed"
)


def test_a_merged_warning_names_its_files_and_keeps_refs_parallel() -> None:
    first = _report(None, [NO_CRS_SENTENCE], [MessageRef(key="import.no_crs", message=NO_CRS_SENTENCE)])
    second = _report(None, [], [])
    merged = runner._merge_reports([Path("a.las"), Path("b.las")], [first, second])
    assert merged.warnings == (NO_CRS_SENTENCE + " [a.las]",)
    assert merged.warning_refs == (
        MessageRef(key="import.no_crs_files", args={"files": "a.las"}, message=NO_CRS_SENTENCE + " [a.las]"),
    )
    assert len(merged.warning_refs) == len(merged.warnings)


def test_files_with_different_crs_are_keyed_with_their_listing() -> None:
    first = _report("EPSG:5514", [], [])
    second = _report(None, [], [])
    merged = runner._merge_reports([Path("a.shp"), Path("b.shp")], [first, second])
    assert merged.warnings == (
        "the files declare different coordinate reference systems (EPSG:5514, none); none is assumed",
    )
    assert merged.warning_refs == (
        MessageRef(
            key="import.crs_differs",
            args={"listing": "EPSG:5514, none"},
            message=(
                "the files declare different coordinate reference systems (EPSG:5514, none); none is assumed"
            ),
        ),
    )


def test_an_unkeyed_warning_gets_an_unkeyed_reference_so_the_lists_stay_parallel() -> None:
    report = _report(None, ["a reader warning"], [])
    refs = runner.warning_refs_of(report)
    assert refs == (MessageRef(key="", message="a reader warning"),)
    assert len(refs) == len(report.warnings)


def test_the_import_dialog_compares_keys_not_english() -> None:
    dialog = (REPO / "client/addons/coypu_shell/ui/dialogs/import_dialog.gd").read_text(encoding="utf-8")
    assert 'contains("Settings")' not in dialog, "the server hint matches the English of a message"
    assert "NO_CRS_WARNING_PREFIX" not in dialog, "the no-CRS warning is matched by its English prefix"
    assert "NO_CRS_KEYS" in dialog and "SETTINGS_POINTING_KEYS" in dialog
