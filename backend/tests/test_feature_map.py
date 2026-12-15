"""T-208, Part C: the lazy feature map. A method's handler may live in a feature module that is imported on
its first call. `app._handler_of` resolves it, `commands.is_command` answers a map command from its flag
before the import, and a method is in `DISPATCH` or in the map, never both. The module here is
`probe_feature`, which only these tests put in the map."""

from __future__ import annotations

import subprocess
import sys

import pytest

from coypu_server import app, commands, features
from coypu_server.features import FeatureHandler
from coypu_server.handlers import DISPATCH

PROBE = "probe_feature"


@pytest.fixture
def probe(monkeypatch):
    monkeypatch.delitem(sys.modules, PROBE, raising=False)
    monkeypatch.setattr(commands, "COMMANDS", {})
    monkeypatch.setattr(
        features,
        "FEATURE_HANDLERS",
        {
            "probe.read": FeatureHandler(PROBE, "handle_probe_read"),
            "probe.write": FeatureHandler(PROBE, "handle_probe_write", command=True),
        },
    )
    monkeypatch.setattr(app, "_FEATURE_FUNCTIONS", {})


def test_a_method_is_in_dispatch_or_the_map_never_both():
    features.check_disjoint(DISPATCH, features.FEATURE_HANDLERS)
    with pytest.raises(ValueError, match="design.get"):
        features.check_disjoint(["design.get"], {"design.get": FeatureHandler("some_module", "handle")})


def test_the_resolver_imports_a_mapped_method_on_its_first_call(probe):
    assert PROBE not in sys.modules
    handler = app._handler_of("probe.read")
    assert PROBE in sys.modules
    assert handler.__name__ == "handle_probe_read"
    result, blobs = handler(None, None)
    assert result == {"probe": "read"}
    assert blobs == {}
    assert app._handler_of("probe.read") is handler


def test_a_dispatch_method_wins_and_an_unknown_one_has_no_handler(probe):
    assert app._handler_of("design.get") is DISPATCH["design.get"]
    assert app._handler_of("probe.none") is None


def test_is_command_answers_a_mapped_command_before_its_module_is_imported(probe):
    assert PROBE not in sys.modules
    assert commands.is_command("probe.write")
    assert not commands.is_command("probe.read")
    assert PROBE not in sys.modules


def test_the_mapped_command_module_registers_its_executor_on_import(probe):
    app._handler_of("probe.write")
    assert "probe.write" in commands.COMMANDS


def test_importing_the_app_imports_no_mapped_module():
    script = (
        "import sys\n"
        "from coypu_server import features\n"
        "features.FEATURE_HANDLERS['probe.read'] = features.FeatureHandler("
        "'probe_feature', 'handle_probe_read')\n"
        "import coypu_server.app\n"
        "print('probe_feature' in sys.modules)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, timeout=300, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "False"
