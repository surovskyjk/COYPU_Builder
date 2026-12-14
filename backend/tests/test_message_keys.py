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

from coypu_io_gis import envelope
from coypu_io_gis.message_keys import MESSAGES as GIS_MESSAGES
from coypu_kernel.messages import KEY_PATTERN, MessageError, argument_names, keyed, render
from coypu_protocol import messages
from coypu_server import handlers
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
}
ALLOW_LIST: dict[str, str] = {}
PENDING_MODULES = (
    "io-gis (except envelope.py), io-landxml, io-coypu, io-model, io-mesh, design, document, kernel, model, "
    "params, kinematics, cli, mcp, and server (except the envelope handler and _checked_output_path)"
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
