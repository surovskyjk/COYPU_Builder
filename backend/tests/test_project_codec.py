"""T-145, Part A1: the `.coypub` codec. Every project type round-trips bit for bit, the registry covers
the project model, and a type tag outside the closed registry is refused. The codec is pure, so these
tests need no server.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import numpy as np
import pytest

from coypu_document import codec
from coypu_io_coypu.catalogue.vehicles import load_catalogue, resolve
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.line import Line
from coypu_kinematics.run import Stop
from coypu_kinematics.trainset_def import Trainset
from coypu_model.sources import ImportSettings, SourceDataset
from fixtures.synthetic.kinematics import dwell_run, single_row_run
from fixtures.synthetic.project_samples import assert_same, clothoid_alignment


def _round_trip(value, cls, *, split=False):
    encoded, blobs = codec.encode(value, split=split)  # arrays are named by content since T-166 B2
    wire = json.loads(json.dumps(encoded))  # the file stores text, so the round trip goes through JSON
    return codec.decode(cls, wire, blobs)


def test_codec_round_trips_every_project_type(kralupy, tram_alignments):
    cases: list[tuple[object, object]] = [
        (kralupy.alignment, Alignment),
        (clothoid_alignment(), Alignment),
        *((aln, Alignment) for aln in tram_alignments.values()),
        (dwell_run(), codec.REGISTRY["KinematicsRun"]),
        (single_row_run(), codec.REGISTRY["KinematicsRun"]),
        (Trainset.from_spec(resolve(load_catalogue(), "dmu_br650_cd840"), units=2), Trainset),
        ((Stop(station_m=1500.0, dwell_s=30.0, name="A", stop_id="s1", patterns=("p",)),), tuple[Stop, ...]),
    ]
    for value, cls in cases:
        assert_same(_round_trip(value, cls), value, where=type(value).__name__)
        # nested objects stored as blobs of their own (T-166 B2) decode to the same value
        assert_same(_round_trip(value, cls, split=True), value, where=f"{type(value).__name__} split")


def test_the_clothoid_alignment_really_carries_every_element_kind():
    kinds = {segment.kind for segment in clothoid_alignment().horizontal.segments}
    assert kinds == {"line", "clothoid", "arc"}


def test_floats_round_trip_exactly():
    values = (0.1 + 0.2, 1.0 / 3.0, 1e-300, 5e-324, 18184.971666, -733000.0000000001)
    decoded = _round_trip(values, tuple[float, ...])
    assert tuple(v.hex() for v in decoded) == tuple(v.hex() for v in values)


def test_registry_covers_the_project_model():
    from coypu_kinematics.run import KinematicsRun

    assert codec.unregistered_types([Alignment, KinematicsRun, Trainset, Stop, SourceDataset]) == []


def test_the_registry_check_fails_on_a_type_it_does_not_cover():
    @dataclass(frozen=True)
    class Unregistered:
        values: set[int]

    assert "Unregistered" in codec.unregistered_types([Unregistered])


def test_unknown_type_tag_is_refused():
    obj = {"$type": "os.system", "start_x": 0.0, "start_y": 0.0, "heading_start": 0.0, "length": 1.0}
    with pytest.raises(codec.CodecError, match=r"unknown object type 'os\.system' in the project file"):
        codec.decode(Line, obj)


def test_unknown_type_tag_deep_in_an_alignment_is_refused(kralupy):
    encoded, blobs = codec.encode(kralupy.alignment)
    encoded["horizontal"]["segments"][0][codec.TYPE_KEY] = "Evil"
    with pytest.raises(codec.CodecError, match="unknown object type 'Evil' in the project file"):
        codec.decode(Alignment, encoded, blobs)


def test_a_tag_of_the_wrong_class_is_refused():
    obj = {"$type": "Line", "start_x": 0.0, "start_y": 0.0, "heading_start": 0.0, "length": 1.0}
    with pytest.raises(codec.CodecError, match="not allowed here"):
        codec.decode(Trainset, obj)


def test_an_object_without_a_tag_is_refused_where_a_union_needs_one():
    encoded = {"coordinate_order": "auto", "clip": {"min_e": 0.0, "min_n": 0.0, "max_e": 1.0, "max_n": 1.0}}
    with pytest.raises(codec.CodecError, match="without a type tag"):
        codec.decode(ImportSettings, encoded)


def test_a_constructor_refusal_becomes_a_codec_error():
    # CircularArc refuses a zero curvature; the codec reports it as a CodecError, never lets it escape.
    arc = {"$type": "CircularArc", "start_x": 0.0, "start_y": 0.0, "heading_start": 0.0, "length": 5.0}
    arc["curvature"] = 0.0
    with pytest.raises(codec.CodecError, match="not valid"):
        codec.decode(CircularArc, arc)


def test_a_wrong_scalar_type_is_refused():
    with pytest.raises(codec.CodecError, match="a number is needed"):
        codec.decode(
            Line, {"$type": "Line", "start_x": "zero", "start_y": 0.0, "heading_start": 0.0, "length": 1.0}
        )


def test_an_array_reference_without_a_blob_is_refused():
    with pytest.raises(codec.CodecError, match="names no blob"):
        codec.decode(np.ndarray, {"$blob": "b"}, {})
