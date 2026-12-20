"""T-251 contract 5: the synthetic placement runner (`fixtures/synthetic/placement.py`) dispatches a method
as the server does, from `DISPATCH` and then from the feature map, so a feature handler's method runs through
it (F212)."""

from __future__ import annotations

import pytest

from coypu_server import features, handlers
from fixtures.synthetic.placement import bend_session, call, ok


async def test_a_synthetic_fixture_creates_a_sheet_set_through_the_runner():
    assert "sheet_set.create" in features.FEATURE_HANDLERS
    assert "sheet_set.create" not in handlers.DISPATCH
    session, _design_id = await bend_session()
    created = await ok(session, "sheet_set.create", {"name": "Set A"})
    listed = await ok(session, "sheet_set.list", {})
    assert [item["id"] for item in listed["sets"]] == [created["sheet_set_id"]]


async def test_a_method_no_table_names_raises_key_error():
    session, _design_id = await bend_session()
    with pytest.raises(KeyError):
        await call(session, "sheet_set.no_such_method", {})
