"""T-167 (D53, ADR 0014 §5): property sets of design objects.

A value is stored as canonical JSON (sorted keys, no NaN). Each limit and each type rule has a test that
names the key and the rule, and a refusal leaves the file as it was. `entity.props_schema` reports the
declaration and its limits (acceptance 6)."""

from __future__ import annotations

import json
import math

import pytest

from coypu_document import props
from coypu_document.props import KindProps, PropSet, PropsRefusal
from test_variants import (  # noqa: F401 (the fixtures are the shared ones of the variant tests)
    WALL,
    design_rows,
    dump,
    opened,
    project_file,
    server,
    server_url,
    variant_ids,
    wall_kind,
)

pytestmark = pytest.mark.usefixtures("wall_kind")


def test_the_common_sets_are_the_ones_d53_names():
    names = [item.name for item in props.COMMON_SETS]
    assert names == ["classification", "material", "manufacturer", "product_type", "user"]
    assert props.TEXT_MAX == 500
    assert props.USER_MAX == 200


def test_validate_returns_canonical_json_with_sorted_keys_and_no_spaces():
    text = props.validate(
        WALL,
        {"user": {"zeta": 1, "alpha": "a"}, "classification": {"system": "S", "code": "C"}},
    )
    assert text == '{"classification":{"code":"C","system":"S"},"user":{"alpha":"a","zeta":1}}'
    assert json.loads(text)["user"] == {"alpha": "a", "zeta": 1}


def test_validate_accepts_a_boolean_an_integer_a_float_and_text_of_500_characters():
    text = props.validate(
        WALL,
        {
            "user": {
                "flag": True,
                "count": 3,
                "ratio": 0.25,
                "label": "x" * 500,
            },
            "dimensions": {"width_m": 2.5},
        },
    )
    data = json.loads(text)
    assert data["user"]["flag"] is True
    assert data["user"]["label"] == "x" * 500
    assert data["dimensions"] == {"width_m": 2.5}


def test_validate_refuses_text_longer_than_500_characters_and_names_the_key():
    with pytest.raises(PropsRefusal, match=r"'user\.label' is longer than 500 characters"):
        props.validate(WALL, {"user": {"label": "x" * 501}})


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_validate_refuses_a_non_finite_number_and_names_the_key(value):
    with pytest.raises(PropsRefusal, match=r"'user\.ratio' is not a finite number"):
        props.validate(WALL, {"user": {"ratio": value}})


@pytest.mark.parametrize("value", [None, ["a"], {"nested": 1}])
def test_validate_refuses_a_value_that_is_not_text_a_number_or_a_boolean(value):
    with pytest.raises(PropsRefusal, match=r"'user\.thing' must be text, a finite number or a boolean"):
        props.validate(WALL, {"user": {"thing": value}})


@pytest.mark.parametrize("key", ["1abc", "has space", "x" * 65, "", "naïve"])
def test_validate_refuses_a_user_key_that_breaks_the_key_rule(key):
    with pytest.raises(PropsRefusal, match="is not a valid key"):
        props.validate(WALL, {"user": {key: 1}})


def test_validate_accepts_a_user_key_of_64_characters_and_refuses_201_user_properties():
    props.validate(WALL, {"user": {"k" + "a" * 63: 1}})
    too_many = {f"key{index}": index for index in range(props.USER_MAX + 1)}
    with pytest.raises(PropsRefusal, match="holds more than 200 user properties"):
        props.validate(WALL, {"user": too_many})
    props.validate(WALL, {"user": {f"key{index}": index for index in range(props.USER_MAX)}})


def test_validate_refuses_a_set_or_a_field_the_kind_does_not_declare():
    with pytest.raises(PropsRefusal, match="'unknown' is not a property set of this kind"):
        props.validate(WALL, {"unknown": {"a": 1}})
    with pytest.raises(PropsRefusal, match=r"'dimensions\.depth_m' is not a declared property of this kind"):
        props.validate(WALL, {"dimensions": {"depth_m": 1}})
    with pytest.raises(PropsRefusal, match="must be an object of properties"):
        props.validate(WALL, {"dimensions": 3})
    with pytest.raises(PropsRefusal, match="props must be an object of property sets"):
        props.validate(WALL, [1, 2])


def test_a_declared_kind_gets_its_own_sets_after_the_common_ones():
    assert [item.name for item in props.sets_of(WALL)][-1] == "dimensions"
    assert [item.name for item in props.sets_of("unregistered_kind")] == [
        item.name for item in props.COMMON_SETS
    ]
    props.declare(KindProps("other_kind", (PropSet("extra", ("a",)),)))
    try:
        assert props.sets_of("other_kind")[-1].fields == ("a",)
    finally:
        props.undeclare("other_kind")


async def test_a_valid_value_is_stored_canonical_and_survives_save_and_reopen(server_url, tmp_path):  # noqa: F811
    path, _ = await project_file(server_url, tmp_path, walls=2)
    base = variant_ids(path)["Base"]
    target = design_rows(path, base)[0]["id"]
    async with opened(server_url, path) as client:
        result = await client.ok(
            "p",
            "entity.set_props",
            {
                "id": target,
                "props": {
                    "user": {"supplier": "ACME", "rating": 4},
                    "classification": {"system": "S", "code": "C-1"},
                    "dimensions": {"width_m": 1.5, "height_m": 2},
                },
            },
        )
        assert result["id"] == target
        assert result["props"]["user"] == {"supplier": "ACME", "rating": 4}
        await client.ok("s", "project.save")
    stored = design_rows(path, base)[0]["props"]
    assert stored == (
        '{"classification":{"code":"C-1","system":"S"},"dimensions":{"height_m":2,"width_m":1.5},'
        '"user":{"rating":4,"supplier":"ACME"}}'
    )
    async with opened(server_url, path) as client:
        await client.ok("s2", "project.save")
    assert design_rows(path, base)[0]["props"] == stored
    assert json.loads(stored)["user"]["supplier"] == "ACME"


async def test_a_refused_value_names_the_key_and_leaves_the_file_as_it_was(server_url, tmp_path):  # noqa: F811
    path, _ = await project_file(server_url, tmp_path, walls=1)
    base = variant_ids(path)["Base"]
    target = design_rows(path, base)[0]["id"]
    async with opened(server_url, path) as client:
        await client.ok("s", "project.save")
        before = dump(path)
        cases = [
            ({"user": {"label": "x" * 501}}, "user.label"),
            ({"user": {"1bad": 1}}, "1bad"),
            ({"dimensions": {"depth_m": 1}}, "dimensions.depth_m"),
            ({"user": {"list": [1]}}, "user.list"),
            ({"nope": {}}, "nope"),
        ]
        for index, (value, key) in enumerate(cases):
            refused, _ = await client.call(f"bad{index}", "entity.set_props", {"id": target, "props": value})
            assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS"), key
            assert key in refused.error.message, refused.error.message
        await client.ok("s2", "project.save")
        assert dump(path) == before


async def test_set_props_refuses_a_context_object_and_an_unknown_one(server_url, tmp_path):  # noqa: F811
    path, context = await project_file(server_url, tmp_path, walls=1)
    async with opened(server_url, path) as client:
        refused, _ = await client.call(
            "c", "entity.set_props", {"id": context["alignment"], "props": {"user": {"a": 1}}}
        )
        assert (refused.type, refused.error.code) == ("err", "E_BAD_PARAMS")
        missing, _ = await client.call("m", "entity.set_props", {"id": "no-such-object", "props": {}})
        assert (missing.type, missing.error.code) == ("err", "E_NOT_FOUND")


async def test_props_schema_reports_the_sets_and_the_limits(server_url, tmp_path):  # noqa: F811
    path, context = await project_file(server_url, tmp_path, walls=0)
    async with opened(server_url, path) as client:
        schema = await client.ok("sc", "entity.props_schema", {"kind": WALL})
        assert schema["kind"] == WALL
        assert schema["text_max"] == 500
        assert schema["user_max"] == 200
        assert schema["key_pattern"] == props.KEY_PATTERN.pattern
        names = [item["name"] for item in schema["sets"]]
        assert names == ["classification", "material", "manufacturer", "product_type", "user", "dimensions"]
        dimensions = next(item for item in schema["sets"] if item["name"] == "dimensions")
        assert dimensions["fields"] == ["width_m", "height_m"]
        assert dimensions["free"] is False
        user = next(item for item in schema["sets"] if item["name"] == "user")
        assert user["free"] is True
        missing, _ = await client.call("m", "entity.props_schema", {"kind": "alignment"})
        assert (missing.type, missing.error.code) == ("err", "E_NOT_FOUND")
