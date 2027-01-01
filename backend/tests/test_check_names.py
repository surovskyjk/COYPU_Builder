"""The drainage's checks have one name each, in the app and in the check report, in both languages."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

from coypu_design.checks.drainage import FAMILY
from coypu_design.drainage.checks import KEYS
from coypu_io_reports import check_labels

REPO = Path(__file__).resolve().parents[2]
CHECKS = REPO / "client" / "addons" / "coypu_checks"
sys.path.insert(0, str(REPO / "tools"))

import check_catalogue  # noqa: E402

_NAME = re.compile(r'"([a-z_.]+)":\n\t+return TranslationServer\.translate\("([^"]+)"\)')


def _names(script: str, function: str) -> dict[str, str]:
    """The English names a `match` of a client's script gives, by id."""
    body = (CHECKS / script).read_text(encoding="utf-8").split(f"static func {function}(")[1]
    return dict(_NAME.findall(body.split("\nstatic func ")[0]))


def _in_app(language: str) -> dict[str, str]:
    names = {f"check.{key}": name for key, name in _names("drainage_checks.gd", "title").items()}
    names[f"family.{FAMILY}"] = _names("checks_session.gd", "family_title")[FAMILY]
    if language == "en":
        return names
    czech = {entry.key: entry.forms[0] for entry in check_catalogue.read(check_catalogue.CZECH)}
    return {key: czech["", name] for key, name in names.items()}


@pytest.mark.parametrize("language", ["en", "cs"])
def test_the_app_and_the_report_name_the_drainages_checks_alike(language: str) -> None:
    labels = [f"family.{FAMILY}", *(f"check.{key}" for key in KEYS)]
    assert _in_app(language) == {label: check_labels.TABLES[language][label] for label in labels}
