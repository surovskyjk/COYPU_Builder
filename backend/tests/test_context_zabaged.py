"""T-154 A, acceptance 4 (the table): the `zabaged` scheme of `domain/context.py`. Features are built in code;
the
attribute names are the ones the probe confirmed (upper-cased, as the provider writes them)."""

from __future__ import annotations

import numpy as np
import pytest

from coypu_builder.domain.context import (
    ATTRIBUTE_SCHEMES,
    ZABAGED_RULES,
    ZABAGED_SCHEME,
    ContextFeature,
    GeometryType,
    classify,
    zabaged_attributes,
)
from coypu_builder.domain.sources import SourceKind

VEG, WATER = SourceKind.VEGETATION, SourceKind.WATER
WOOD_CATEGORISED = "Lesní_půda_se_stromy_kategorizovaná__plocha_"


def _feature(zabaged_type: str, geometry=GeometryType.POLYGON, **attributes) -> ContextFeature:
    coords = np.array([[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]])
    polygons = np.array([0]) if geometry is GeometryType.POLYGON else np.array([], dtype=np.int32)
    return ContextFeature(
        key=f"zabaged:{zabaged_type}:1",
        geometry=geometry,
        coords=coords,
        parts=np.array([0]),
        polygons=polygons,
        attributes={"zabaged_type": zabaged_type, **attributes},
        anchor=(0.0, 0.0),
    )


def test_the_zabaged_scheme_is_named_and_listed():
    assert ZABAGED_SCHEME == "zabaged"
    assert ZABAGED_SCHEME in ATTRIBUTE_SCHEMES


@pytest.mark.parametrize(
    ("kind", "zabaged_type", "attributes", "subclass"),
    [
        (VEG, "Lesní_půda_se_stromy", {}, "wood"),
        (VEG, WOOD_CATEGORISED, {"VYSKA_K": "3", "DRUH_K": "J"}, "wood"),
        (VEG, "Lesní_půda_s_křovinatým_porostem", {}, "scrub"),
        (VEG, "Významný_nebo_osamělý_strom__lesík", {}, "tree"),
        (VEG, "Liniová_vegetace", {"TYPVEG_K": "S"}, "tree_row"),
        (VEG, "Liniová_vegetace", {"TYPVEG_K": "Z"}, "tree_row"),
        (WATER, "Vodní_tok", {}, "stream"),
        (WATER, "Vodní_plocha", {"TYP_VP_P": "ostatní vodní plocha"}, "water"),
        (WATER, "Vodní_plocha", {"TYP_VP_P": "Jezero Máchovo"}, "lake"),
        (WATER, "Vodní_plocha", {"TYP_VP_P": "rybník"}, "pond"),
        (WATER, "Vodní_plocha", {"TYP_VP_P": "vodní nádrž"}, "reservoir"),
        (WATER, "Vodní_plocha", {}, "water"),
        (WATER, "Vodní_plocha", {"TYP_VP_K": "2"}, "pond"),
        (WATER, "Vodní_plocha", {"TYP_VP_K": "3"}, "lake"),
        (WATER, "Vodní_plocha", {"TYP_VP_K": "3", "TYP_VP_P": "rybník"}, "lake"),  # the code decides first
        (WATER, "Vodní_plocha", {"TYP_VP_P": "sedimentační nádrž"}, "water"),
        (WATER, "Vodní_plocha", {"TYP_VP_P": "přehrada"}, "reservoir"),
    ],
)
def test_each_zabaged_type_classifies_as_its_subclass_of_the_table(kind, zabaged_type, attributes, subclass):
    geometry = (
        GeometryType.LINE if zabaged_type in ("Liniová_vegetace", "Vodní_tok") else GeometryType.POLYGON
    )
    assert classify(kind, _feature(zabaged_type, geometry, **attributes), ZABAGED_SCHEME) == subclass


def test_a_tree_row_is_only_a_tree_row_for_s_or_z():
    feature = _feature("Liniová_vegetace", GeometryType.LINE, TYPVEG_K="X")
    assert classify(VEG, feature, ZABAGED_SCHEME) is None


def test_a_feature_of_the_other_kind_or_of_no_table_row_is_not_kept():
    assert classify(WATER, _feature("Lesní_půda_se_stromy"), ZABAGED_SCHEME) is None
    assert classify(VEG, _feature("Vodní_tok", GeometryType.LINE), ZABAGED_SCHEME) is None
    assert classify(VEG, _feature("Neznámý_typ"), ZABAGED_SCHEME) is None


def test_every_row_reads_its_own_type_and_a_kind_it_belongs_to():
    for rule in ZABAGED_RULES:
        assert "zabaged_type" in rule.reads
        assert rule.kind in (VEG, WATER)


@pytest.mark.parametrize(
    ("code", "height"),
    [("1", 2.0), ("2", 5.0), ("3", 14.0), ("4", 24.0)],
)
def test_vyska_k_gives_the_middle_of_its_class_as_the_height(code, height):
    assert zabaged_attributes(WOOD_CATEGORISED, {"VYSKA_K": code}) == {"height": height}


@pytest.mark.parametrize(
    ("code", "leaf_type"),
    [("L", "broadleaved"), ("J", "needleleaved"), ("S", "mixed")],
)
def test_druh_k_gives_the_leaf_type(code, leaf_type):
    assert zabaged_attributes(WOOD_CATEGORISED, {"DRUH_K": code}) == {"leaf_type": leaf_type}


def test_no_other_type_or_unknown_code_derives_an_attribute():
    assert zabaged_attributes(WOOD_CATEGORISED, {"VYSKA_K": "9", "DRUH_K": "?"}) == {}
    assert zabaged_attributes("Lesní_půda_se_stromy", {"VYSKA_K": "3", "DRUH_K": "J"}) == {}


def test_an_unknown_scheme_is_still_refused_and_the_message_lists_zabaged():
    with pytest.raises(ValueError, match="zabaged"):
        classify(VEG, _feature("Lesní_půda_se_stromy"), "bogus")
