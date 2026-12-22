"""T-254 contract 5 (F273): every key a drawing issue can carry has a row in the drawing keys' table
(`coypu_drafting.message_keys`), whose named fields are the arguments the issue is made with, so the server
can give each `DrawingIssueDTO` and `DrawingExportIssueDTO` its English `message`.

The walk reads every module of `coypu_drafting` and `coypu_server` and finds each `DrawingIssue(...)`: its key
is a literal, a module constant, or one of the two sites below whose key is not written at the call. The
export's issues are the composed sheets' issues and the missing targets, both made there. The ratchet of
`test_message_keys.py` covers another thing: it finds English built inline, not a key without a row.
"""

from __future__ import annotations

import ast
from pathlib import Path

from coypu_drafting.message_keys import MESSAGES
from coypu_drafting.model import DrawingIssue
from coypu_kernel.messages import argument_names
from coypu_server.drawing_context import issue_message
from fixtures.synthetic.placement import kralupy, ok

REPO = Path(__file__).resolve().parents[2]
ROOTS = (
    REPO / "backend" / "packages" / "drafting" / "src" / "coypu_drafting",
    REPO / "backend" / "packages" / "server" / "src" / "coypu_server",
)
RETURNED_BY = {"annotate/dimensions.py": ("measured", "measure")}
"""A key held in a local: the function whose string returns are its keys."""
COPIED = {"sets.py": "issue.key"}
"""A key copied from another issue, whose own site the walk reads."""


def _callee(call: ast.Call) -> str:
    func = call.func
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""


def _constants(tree: ast.Module) -> dict[str, str]:
    found: dict[str, str] = {}
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
        value = getattr(node, "value", None)
        if isinstance(target, ast.Name) and isinstance(value, ast.Constant) and isinstance(value.value, str):
            found[target.id] = value.value
    return found


def _returned(tree: ast.Module, function: str) -> set[str]:
    (scope,) = [
        node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == function
    ]
    return {
        node.value.value
        for node in ast.walk(scope)
        if isinstance(node, ast.Return)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    }


def _sites() -> list[tuple[str, set[str], set[str] | None]]:
    """Every `DrawingIssue(...)` of the two packages: where, the keys it can carry, and the argument names
    when the call writes them as a literal dict (None otherwise)."""
    sites = []
    for root in ROOTS:
        for path in sorted(root.rglob("*.py")):
            relative = path.relative_to(root).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            constants = _constants(tree)
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and _callee(node) == "DrawingIssue" and node.args):
                    continue
                first = node.args[0]
                where = f"{relative}:{node.lineno}"
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    keys = {first.value}
                elif isinstance(first, ast.Name) and first.id in constants:
                    keys = {constants[first.id]}
                elif isinstance(first, ast.Name) and RETURNED_BY.get(relative, ("",))[0] == first.id:
                    keys = _returned(tree, RETURNED_BY[relative][1])
                elif COPIED.get(relative) == ast.unparse(first):
                    continue
                else:
                    raise AssertionError(
                        f"{where}: the key {ast.unparse(first)} is not one the walk can read"
                    )
                second = node.args[1] if len(node.args) > 1 else None
                names = None
                if isinstance(second, ast.Dict) and all(isinstance(k, ast.Constant) for k in second.keys):
                    names = {k.value for k in second.keys if isinstance(k, ast.Constant)}
                sites.append((where, keys, names))
    return sites


def test_every_key_a_drawing_issue_can_carry_has_a_row_with_its_arguments():
    sites = _sites()
    assert len(sites) >= 40, len(sites)
    keys = {key for _where, found, _names in sites for key in found}
    assert {
        "drawing.sections_unavailable",
        "drawing.target_missing",
        "drawing.dimension_unmeasurable",
    } <= keys
    missing = sorted(
        f"{where}: {key}" for where, found, _names in sites for key in found if key not in MESSAGES
    )
    assert missing == []
    wrong = [
        (where, key, sorted(names), sorted(argument_names(MESSAGES[key])))
        for where, found, names in sites
        if names is not None
        for key in found
        if set(argument_names(MESSAGES[key])) != names
    ]
    assert wrong == []


def test_an_issue_message_is_the_english_of_its_key_with_its_raw_arguments():
    issue = DrawingIssue("drawing.sections_unavailable", {"name": "Track 1"}, None)
    assert issue_message(issue) == "the design Track 1 has no sections to draw: assign its sections first"
    overflow = DrawingIssue("drawing.viewport_overflow", {"fits_to": 812.5}, "v1")
    assert (
        issue_message(overflow) == "the view does not fit its viewport at this scale; it is drawn at 812.5 m"
    )


async def test_a_generated_sets_issue_carries_its_english(tmp_path):
    """The `sheets` capture's case: the built-in set over a design with no sections assigned. The set's issue
    carries the English sentence the generate dialog's strip shows, not its key, and names the design by its
    name (T-263)."""
    session, design_id = await kralupy(tmp_path / "kralupy.coypub")
    generated = await ok(
        session,
        "drawing.generate_set",
        {"drawing_set": "default", "alignment": design_id, "s_from": 0.0, "s_to": 800.0},
    )
    unavailable = [issue for issue in generated["issues"] if issue["key"] == "drawing.sections_unavailable"]
    assert unavailable, generated["issues"]
    name = (await ok(session, "design.get", {"design_id": design_id}))["name"]
    assert (
        unavailable[0]["message"] == f"the design {name} has no sections to draw: assign its sections first"
    )
    assert design_id not in unavailable[0]["message"]  # names the design, not its id (T-263, contract 5)
