"""T-208, Part D: a protocol feature module is self-contained, and its methods reach the method table.

A feature module (`coypu_protocol/messages_<feature>.py`) imports `spec.py`, never `messages.py`. Its tuple of
`MethodSpec`s is listed in `messages.FEATURE_METHODS`, and `messages.METHODS` holds every one of them.
"""

from __future__ import annotations

import importlib
import json
import pkgutil
import subprocess
import sys

import msgspec

import coypu_protocol
from coypu_protocol import messages
from coypu_protocol.messages import EVENTS, FEATURE_METHODS, METHODS, MethodSpec

FEATURE_PREFIX = "messages_"
VARIANT_MODULE = "coypu_protocol.messages_variants"

_PROBE = """
import json, sys
import coypu_protocol.messages_variants as feature
names = [spec.name for spec in feature.VARIANT_METHODS]
loaded_messages = "coypu_protocol.messages" in sys.modules
import coypu_protocol.messages as table
print(json.dumps({
    "loaded_messages_first": loaded_messages,
    "names": names,
    "in_table": [spec.name for spec in table.METHODS if spec.name in names],
}))
"""


def _feature_modules() -> dict[str, tuple[MethodSpec, ...]]:
    """Every feature module's method tuples, found by name: `messages_<feature>.py` with `*_METHODS`."""
    found: dict[str, tuple[MethodSpec, ...]] = {}
    for info in pkgutil.iter_modules(coypu_protocol.__path__):
        if not info.name.startswith(FEATURE_PREFIX):
            continue
        module = importlib.import_module(f"coypu_protocol.{info.name}")
        for attribute, value in vars(module).items():
            if attribute.endswith("_METHODS") and isinstance(value, tuple):
                found[f"{info.name}.{attribute}"] = value
    return found


def test_a_feature_module_imports_alone_and_its_methods_join_the_table():
    result = subprocess.run(
        [sys.executable, "-c", _PROBE],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    probe = json.loads(result.stdout.strip().splitlines()[-1])
    assert probe["loaded_messages_first"] is False, "importing a feature module loaded messages.py"
    assert probe["names"], "the variant feature module declares no methods"
    assert probe["in_table"] == probe["names"], "its methods are not all in METHODS after messages.py loads"


def test_every_feature_module_tuple_is_listed_in_feature_methods():
    modules = _feature_modules()
    assert modules, "no feature module was found: check the messages_<feature>.py naming"
    listed = {id(group) for group in FEATURE_METHODS}
    dropped = [name for name, group in modules.items() if id(group) not in listed]
    assert dropped == [], f"these feature tuples are not in messages.FEATURE_METHODS: {dropped}"


def test_every_method_of_a_feature_module_is_in_the_method_table():
    table = {spec.name for spec in METHODS}
    missing = [spec.name for group in _feature_modules().values() for spec in group if spec.name not in table]
    assert missing == [], f"these methods are declared in a feature module but not in METHODS: {missing}"


def test_feature_methods_keep_their_place_in_the_table():
    # The protocol docs list METHODS in order, so the feature slot holds the blocks of FEATURE_METHODS, in
    # their order, from where the variant block began; the core methods follow the last block.
    names = [spec.name for spec in METHODS]
    at = names.index("variant.create")
    assert messages.FEATURE_METHODS[0] == messages.VARIANT_METHODS
    for block in messages.FEATURE_METHODS:
        block_names = [spec.name for spec in block]
        assert names[at : at + len(block_names)] == block_names
        at += len(block_names)
    assert names[at] == "entity.set_status"


def test_the_moved_names_are_still_importable_from_messages():
    for name in ("ErrorCode", "MethodSpec", "Stability", "EventSpec", "ErrorInfo", "MessageRef", "IssueDTO"):
        assert hasattr(messages, name), name
    assert issubclass(messages.SpanDTO, msgspec.Struct)
    assert any(event.name == "session.variant_changed" for event in EVENTS)
