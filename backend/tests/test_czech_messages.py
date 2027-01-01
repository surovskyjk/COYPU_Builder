"""client/locale/cs_messages.po has the Czech of every message key the backend can send (ADR 0019, T-315),
and de_messages.po the German without a fault (T-358)."""

from __future__ import annotations

import ast
import re
import sys
from collections import defaultdict
from pathlib import Path
from unittest.mock import MagicMock

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))

import message_catalogue as catalogue  # noqa: E402
from coypu_server import commands, design_commands, features, history_steps  # noqa: E402
from coypu_server.raised_messages import PASSED_ON  # noqa: E402

SOURCE = {
    "demo.count": "{count} things over {limit:.1f} m",
    "demo.gone": "'{name}' is gone",
    "demo.either": "line {line:.3f} of {name} || no line",
}
CZECH = """
#. {count} things over {limit:.1f} m
msgid "demo.count"
msgstr "{count} {count|věc|věci|věcí} nad {limit:.1f} m"

#. line {line:.3f} of {name} || no line
msgid "demo.either"
msgstr "Řádek {line:km} v {name} || Žádný řádek"

#. '{name}' is gone
msgid "demo.gone"
msgstr "„{name}“ už není"

msgctxt "word"
msgid "bridge"
msgstr "most"
"""


def problems(text: str, source: dict[str, str] = SOURCE) -> list[str]:
    return catalogue.problems_of(source, catalogue.read(text))


def test_every_message_key_has_its_czech() -> None:
    source = catalogue.tables()
    assert len(source) > 1200
    assert catalogue.problems_of(source, catalogue.load()) == []


def test_the_catalogue_is_as_the_update_writes_it() -> None:
    text = catalogue.CZECH_MESSAGES.read_bytes().decode("utf-8")
    assert catalogue.render(catalogue.tables(), catalogue.read(text)) == text


def test_the_german_messages_have_no_fault_and_are_as_the_update_writes_them() -> None:
    source, held = catalogue.tables(), catalogue.load(catalogue.GERMAN)
    assert catalogue.problems_of(source, held, catalogue.GERMAN) == []
    assert set(held.words) <= set(catalogue.load().words)
    text = catalogue.GERMAN.path.read_bytes().decode("utf-8")
    assert catalogue.render(source, held, catalogue.GERMAN) == text


def test_german_may_miss_a_message_but_not_hold_a_wrong_one() -> None:
    german = CZECH.replace("„{name}“ už není", "„{name}“ gibt es nicht mehr")
    untranslated = german.replace('"„{name}“ gibt es nicht mehr"', '""')
    held = catalogue.read(untranslated)
    assert catalogue.problems_of(SOURCE, held, catalogue.GERMAN) == []
    assert catalogue.missing(SOURCE, held) == ["demo.gone"]
    assert 'msgid "demo.gone"' not in catalogue.render(SOURCE, held, catalogue.GERMAN)
    wrong = catalogue.read(german.replace("„{name}“ gibt", "„{wer}“ gibt"))
    assert catalogue.problems_of(SOURCE, wrong, catalogue.GERMAN) != []


def test_an_update_keeps_the_marks_of_the_terms_to_confirm() -> None:
    marked = CZECH.replace("#. '{name}' is gone", "# check: the term\n#. '{name}' is gone")
    marked = marked.replace('msgctxt "word"', '# check: the bridge\nmsgctxt "word"')
    written = catalogue.render(SOURCE, catalogue.read(marked), catalogue.GERMAN)
    assert "# check: the term\n#. '{name}' is gone\n" in written
    assert '# check: the bridge\nmsgctxt "word"\n' in written


def test_a_german_message_whose_english_changed_counts_as_missing_after_an_update() -> None:
    source = {**SOURCE, "demo.gone": "'{name}' left"}
    stale = catalogue.read(CZECH)
    assert catalogue.problems_of(source, stale, catalogue.GERMAN) != []
    updated = catalogue.read(catalogue.render(source, stale, catalogue.GERMAN))
    assert catalogue.problems_of(source, updated, catalogue.GERMAN) == []
    assert catalogue.missing(source, updated) == ["demo.gone"]


def test_a_complete_catalogue_has_no_problem() -> None:
    assert problems(CZECH) == []


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        (
            '"„{name}“ už není"',
            '""',
            "message key without Czech: demo.gone = \"'{name}' is gone\". Run tools",
        ),
        ("#. '{name}' is gone", "#. '{name}' went", "the English of the message key demo.gone changed to"),
        (
            'msgid "demo.gone"',
            '#, fuzzy\nmsgid "demo.gone"',
            "the English of the message key demo.gone changed",
        ),
        (
            "„{name}“ už není",
            "„{jméno}“ už není",
            "the Czech of the message key demo.gone: the field {name} is",
        ),
        (
            "„{name}“ už",
            "„{name}“ {who} už",
            "the Czech of the message key demo.gone: the field {who} is not in",
        ),
        (
            "{limit:.1f}",
            "{limit}",
            "the Czech of the message key demo.count: the field {limit} needs its format",
        ),
        (" || Žádný řádek", "", "the Czech of the message key demo.either: 1 variants for 2"),
        ("„{name}“", "{name}“", "the Czech of the message key demo.gone: Czech writes"),
        ('msgid "demo.gone"', 'msgid "demo.old"', "a message key that no table has: demo.old"),
        ('"most"', '""', "a word without Czech: bridge"),
    ],
)
def test_each_fault_is_named(old: str, new: str, problem: str) -> None:
    assert old in CZECH
    assert any(found.startswith(problem) for found in problems(CZECH.replace(old, new)))


def test_an_update_adds_a_new_key_empty_marks_a_changed_one_and_keeps_the_words() -> None:
    source = {**SOURCE, "demo.gone": "'{name}' left", "demo.new": "a new one"}
    del source["demo.either"]
    text = catalogue.render(source, catalogue.read(CZECH))
    held = catalogue.read(text)
    assert held.messages["demo.new"] == ""
    assert held.fuzzy == {"demo.gone"}
    assert held.messages["demo.gone"] == "„{name}“ už není"
    assert "demo.either" not in held.messages
    assert held.words == {"bridge": "most"}
    # the mark stays through another update, until a person deletes it
    assert catalogue.read(catalogue.render(source, held)).fuzzy == {"demo.gone"}


# --- every key the code sends is in a table ---

KEY = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
SENDERS = frozenset(
    {
        "ProtocolError",
        "MessageRef",
        "MessageError",
        "PlacementError",
        "RuleError",
        "StructureError",
        "MeasureError",
        "ModelError",
        "LayoutWarning",
        "refused",
        "_refused",
        "refuse",
        "_refuse",
        "_missing",
        "_ref",
    }
)
"""The calls that send a key, whose first arguments, or `key`, name it."""


def _constants(trees: dict[Path, ast.Module]) -> dict[str, set[str]]:
    found: dict[str, set[str]] = defaultdict(set)
    for tree in trees.values():
        for node in tree.body:
            target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
            value = getattr(node, "value", None)
            if isinstance(target, ast.Name) and isinstance(value, ast.Constant):
                text = value.value
                if isinstance(text, str) and KEY.match(text):
                    found[target.id].add(text)
    return found


def _sent_keys() -> dict[str, set[str]]:
    trees = {
        path: ast.parse(path.read_text(encoding="utf-8"))
        for path in (REPO / "backend" / "packages").glob("*/src/**/*.py")
    }
    constants = _constants(trees)
    sent: dict[str, set[str]] = defaultdict(set)
    for path, tree in trees.items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name not in SENDERS:
                continue
            for value in (*node.args[:3], *(item.value for item in node.keywords if item.arg == "key")):
                keys: set[str] = set()
                if (
                    isinstance(value, ast.Constant)
                    and isinstance(value.value, str)
                    and KEY.match(value.value)
                ):
                    keys = {value.value}
                elif isinstance(value, ast.Name | ast.Attribute):
                    keys = constants.get(value.attr if isinstance(value, ast.Attribute) else value.id, set())
                for key in keys:
                    sent[key].add(path.name)
    return sent


def test_every_key_the_code_sends_is_in_a_table() -> None:
    sent = _sent_keys()
    assert {"placement.cycle", "rule.limit_missing", "history.blocked", "structure.too_long"} <= set(sent)
    known = set(catalogue.tables()) | PASSED_ON
    missing = [
        f"{key} (sent in {', '.join(sorted(files))})" for key, files in sent.items() if key not in known
    ]
    assert sorted(missing) == [], "add each key to its package's message_keys table (docs/tasks/README.md)"


# --- the steps of the history ---


def _labels() -> list[tuple[str, str]]:
    """Each command with a label it makes: every branch of a label is not reached, so the others are pinned
    by `test_a_label_with_branches_names_each_step`."""
    for handler in features.FEATURE_HANDLERS.values():
        if handler.command:
            __import__(handler.module)
    found = []
    for name, command in sorted(commands.COMMANDS.items()):
        request = MagicMock()
        request.name = "Main line"
        found.append((name, command.label(request)))
    return found + sorted(commands.UNTRACKED_LABELS.items())


def test_every_command_names_its_step_by_key() -> None:
    labels = _labels()
    assert len(labels) > 100
    unnamed = [f"{name}: {label!r}" for name, label in labels if not history_steps.step_of(name, label)[0]]
    assert unnamed == [], "add the label to coypu_server/history_steps.py (docs/tasks/README.md)"


def test_a_label_with_branches_names_each_step() -> None:
    edits = [f"Edit design: {name}" for name in design_commands.EDIT_LABELS.values()]
    assert len(edits) >= 10
    for label in edits:
        key, args = history_steps.step_of("design.edit", label)
        assert key.startswith("step.design.edit."), label
        assert args == {}


@pytest.mark.parametrize(
    ("command", "label", "key", "args"),
    [
        ("object.move", "Move 3 object(s)", "step.object.move", {"count": 3}),
        ("generator.create", "Create rule rule/masts", "step.generator.create.rule", {"rule": "rule/masts"}),
        (
            "generator.create",
            "Create array of item/bench",
            "step.generator.create",
            {"kind": "array", "ref": "item/bench"},
        ),
        ("cable.add", "Add the cable K 1", "step.cable.add", {"name": "K 1"}),
        ("cable.add", "Add the cable", "step.cable.add.unnamed", {}),
        ("import.landxml,import.coypu", "Import COYPU project", "step.import.coypu", {}),
        ("design.create", "An older label", "", {}),
        ("a.command", "Create design A", "", {}),
    ],
)
def test_a_stored_label_gives_its_key_and_fields(
    command: str, label: str, key: str, args: dict[str, str | int | float]
) -> None:
    assert history_steps.step_of(command, label) == (key, args)
