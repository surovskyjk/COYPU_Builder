"""T-212 Part A (ADR 0027 §5, contract 5): the price lists' methods and `estimate.get`, run in process.

`pricelist.list` answers the embedded lists, the active one and the built-in example. `pricelist.import` reads
a list from text or from an absolute path by ADR 0010's read rules, validates it and embeds it by its hash.
`pricelist.set_active` is one undoable command, and embeds a built-in example as it makes it active.
`project.set_setting` takes `pricelist.active` only for a list the project holds. `estimate.get` refuses a
variant with no quantity result before it looks for a list, refuses a project with no active list, and
passes `stale` through. The lists and the active one survive a save and a reopen.
"""

from __future__ import annotations

import pytest

from coypu_design.cost.pricelist import pricelist_hash
from coypu_params.loader import MAX_BYTES
from coypu_server.inproc import InProcessError, InProcessSession

LIST = """schema: coypu/pricelist/1
name: Small list
currency: CZK
decimals: 0
items:
  - code: TR
    name: Track
    unit: m
    unit_price: "4000"
    match:
      quantity: track.length
adjustments:
  - code: RISK
    name: Risk
    percent: 10
    applies_to: running
"""


@pytest.fixture
def session():
    opened = InProcessSession()
    opened.new_project(crs="EPSG:5514")
    yield opened
    opened.close()


def _refused(session: InProcessSession, method: str, params: dict, code: str, key: str) -> InProcessError:
    with pytest.raises(InProcessError) as refused:
        session.call(method, params)
    assert (refused.value.code, refused.value.key) == (code, key), refused.value
    return refused.value


def _builtin_hash(session: InProcessSession) -> str:
    builtin = session.call("pricelist.list", {})["builtin"]
    assert [entry["source"] for entry in builtin] == ["builtin"]
    return builtin[0]["hash"]


def test_a_new_project_lists_no_list_no_active_one_and_the_built_in_example(session):
    listed = session.call("pricelist.list", {})
    assert listed["lists"] == [] and listed["active"] is None
    (example,) = listed["builtin"]
    assert example["name"] == "Example prices (synthetic, EUR)"
    assert (example["currency"], example["decimals"], example["active"]) == ("EUR", 2, False)
    assert example["items"] > 40 and example["adjustments"] == 2


def test_import_by_text_embeds_the_list_by_its_hash_once(session):
    imported = session.call("pricelist.import", {"text": LIST})
    assert imported == {
        "hash": pricelist_hash(LIST),
        "name": "Small list",
        "currency": "CZK",
        "items": 1,
        "added": True,
    }
    held = session.project.definitions[imported["hash"]]
    assert (held.kind, held.name, held.text) == ("pricelist", "Small list", LIST)
    assert session.call("pricelist.import", {"text": LIST})["added"] is False
    listed = session.call("pricelist.list", {})
    assert [(entry["hash"], entry["source"], entry["active"]) for entry in listed["lists"]] == [
        (imported["hash"], "project", False)
    ]


def test_import_by_an_absolute_path_reads_the_file(session, tmp_path):
    path = tmp_path / "prices.yaml"
    path.write_bytes(LIST.encode("utf-8"))
    imported = session.call("pricelist.import", {"path": str(path)})
    assert imported["hash"] == pricelist_hash(LIST) and imported["added"] is True


def test_import_refuses_both_or_neither_of_path_and_text(session):
    _refused(session, "pricelist.import", {}, "E_BAD_PARAMS", "pricelist.import_one_of")
    _refused(
        session,
        "pricelist.import",
        {"text": LIST, "path": "x.yaml"},
        "E_BAD_PARAMS",
        "pricelist.import_one_of",
    )


def test_import_refuses_a_path_by_the_read_rules(session, tmp_path):
    _refused(
        session, "pricelist.import", {"path": "prices.yaml"}, "E_BAD_PARAMS", "pricelist.path_not_absolute"
    )
    _refused(
        session, "pricelist.import", {"path": str(tmp_path / "none.yaml")}, "E_NOT_FOUND", "pricelist.no_file"
    )
    latin = tmp_path / "latin.yaml"
    latin.write_bytes(LIST.replace("Small", "Mal\xe9").encode("latin-1"))
    _refused(session, "pricelist.import", {"path": str(latin)}, "E_BAD_PARAMS", "pricelist.not_text")
    large = tmp_path / "large.yaml"
    large.write_bytes(LIST.encode("utf-8") + b"#" * MAX_BYTES)
    refused = _refused(
        session, "pricelist.import", {"path": str(large)}, "E_BAD_PARAMS", "pricelist.too_large"
    )
    assert refused.message_args == {"name": "large.yaml", "limit": MAX_BYTES}
    assert session.project.definitions == {}


def test_import_refuses_an_invalid_list_with_its_key_and_line_before_it_changes_anything(session):
    refused = _refused(
        session,
        "pricelist.import",
        {"text": LIST.replace('unit_price: "4000"', "unit_price: 4000")},
        "E_BAD_PARAMS",
        "pricelist.price_not_string",
    )
    assert refused.message_args["line"] == 9 and refused.message_args["code"] == "TR"
    schema = _refused(
        session,
        "pricelist.import",
        {"text": LIST.replace("currency: CZK\n", "")},
        "E_BAD_PARAMS",
        "pricelist.definition",
    )
    assert schema.message_args["line"] >= 1
    assert session.project.definitions == {}


def test_set_active_takes_an_embedded_list_and_undo_restores_none(session):
    digest = session.call("pricelist.import", {"text": LIST})["hash"]
    assert session.call("pricelist.set_active", {"hash": digest}) == {"hash": digest, "name": "Small list"}
    assert session.call("pricelist.list", {})["active"] == digest
    assert session.call("pricelist.list", {})["lists"][0]["active"] is True
    session.call("history.undo")
    assert session.call("pricelist.list", {})["active"] is None
    session.call("history.redo")
    assert session.call("pricelist.list", {})["active"] == digest
    assert session.call("pricelist.set_active", {"hash": None}) == {"hash": None, "name": None}
    assert session.call("pricelist.list", {})["active"] is None


def test_set_active_embeds_a_built_in_example_and_one_undo_removes_both(session):
    digest = _builtin_hash(session)
    session.call("pricelist.set_active", {"hash": digest})
    listed = session.call("pricelist.list", {})
    assert listed["active"] == digest
    assert [(entry["hash"], entry["source"]) for entry in listed["lists"]] == [(digest, "project")]
    assert listed["builtin"][0]["active"] is True
    session.call("history.undo")
    listed = session.call("pricelist.list", {})
    assert listed["active"] is None and listed["lists"] == []
    assert digest not in session.project.definitions


def test_set_active_refuses_a_hash_it_does_not_know(session):
    _refused(session, "pricelist.set_active", {"hash": "a" * 64}, "E_NOT_FOUND", "pricelist.unknown")
    assert session.project.settings == {}


def test_project_set_setting_takes_pricelist_active_only_for_a_list_the_project_holds(session):
    _refused(
        session,
        "project.set_setting",
        {"key": "pricelist.active", "value": "b" * 64},
        "E_NOT_FOUND",
        "pricelist.unknown",
    )
    example = _builtin_hash(session)
    _refused(  # a built-in list is embedded by `pricelist.set_active`, not by a setting
        session,
        "project.set_setting",
        {"key": "pricelist.active", "value": example},
        "E_NOT_FOUND",
        "pricelist.unknown",
    )
    digest = session.call("pricelist.import", {"text": LIST})["hash"]
    session.call("project.set_setting", {"key": "pricelist.active", "value": digest})
    assert session.call("pricelist.list", {})["active"] == digest
    session.call("project.set_setting", {"key": "pricelist.active", "value": None})
    assert session.call("pricelist.list", {})["active"] is None


def test_estimate_get_refuses_a_variant_with_no_result_before_it_looks_for_a_list(session):
    refused = _refused(session, "estimate.get", {}, "E_NOT_FOUND", "estimate.no_quantities")
    assert refused.message_args == {"variant": session.project.active_variant_id()}
    _refused(
        session, "estimate.get", {"variant": "no-such-variant"}, "E_NOT_FOUND", "project.unknown_variant"
    )


def test_estimate_get_refuses_a_project_with_no_active_list(session):
    session.call("quantities.compute", {"job_id": "q-empty"})
    _refused(session, "estimate.get", {}, "E_NOT_FOUND", "pricelist.none_active")


def test_estimate_get_passes_stale_through_and_answers_decimal_texts(session):
    session.call("quantities.compute", {"job_id": "q-1"})
    digest = session.call("pricelist.import", {"text": LIST})["hash"]
    session.call("pricelist.set_active", {"hash": digest})  # a history entry: the result is now stale
    got = session.call("estimate.get", {"group_by": ["status"]})
    assert got["stale"] is True
    assert (got["pricelist_hash"], got["pricelist_name"], got["currency"], got["decimals"]) == (
        digest,
        "Small list",
        "CZK",
        0,
    )
    assert (got["priced_total"], got["total"], got["lines"]) == ("0", "0", [])
    assert got["adjustments"] == [
        {"code": "RISK", "name": "Risk", "percent": "10", "applies_to": "running", "base": "0", "amount": "0"}
    ]
    session.call("quantities.compute", {"job_id": "q-2"})
    assert session.call("estimate.get", {})["stale"] is False


def test_estimate_get_refuses_an_unknown_grouping_key(session):
    session.call("quantities.compute", {"job_id": "q-1"})
    session.call("pricelist.set_active", {"hash": _builtin_hash(session)})
    with pytest.raises(InProcessError) as refused:
        session.call("estimate.get", {"group_by": ["colour"]})
    assert refused.value.code == "E_BAD_PARAMS"


def test_the_lists_and_the_active_one_survive_a_save_and_a_reopen(session, tmp_path):
    imported = session.call("pricelist.import", {"text": LIST})["hash"]
    example = _builtin_hash(session)
    session.call("pricelist.set_active", {"hash": example})
    path = tmp_path / "prices.coypub"
    session.call("project.save", {"path": str(path)})
    reopened = InProcessSession()
    try:
        reopened.open_project(str(path))
        listed = reopened.call("pricelist.list", {})
        assert listed["active"] == example
        assert sorted(entry["hash"] for entry in listed["lists"]) == sorted([imported, example])
        assert reopened.project.definitions[imported].text == LIST
    finally:
        reopened.close()
