"""A read checks its token inside its loop, not only at its ends (T-163, item 9): a LandXML alignment every
`_ELEMENTS_PER_DEADLINE_CHECK` elements, a shapefile every `_RECORDS_PER_DEADLINE_CHECK` records. A refusal
placed at a known check shows how far the read went, so the stride is measured, not assumed."""

from __future__ import annotations

from pathlib import Path

import pytest
import shapefile as pyshp

from coypu_io_gis.vector import shapefile as shp_reader
from coypu_io_landxml import reader as landxml_reader
from coypu_kernel.cancel import Cancelled, CancelToken, DeadlineExceeded


class _RefusesFromCheck(CancelToken):
    """A token that refuses from its `refuse_at`-th check on. `calls` counts the checks the read made."""

    def __init__(self, refuse_at: int, label: str) -> None:
        super().__init__(None, label)
        self.refuse_at = refuse_at
        self.calls = 0
        self.shown = label

    def check(self) -> None:
        self.calls += 1
        if self.calls >= self.refuse_at:
            raise DeadlineExceeded(f"'{self.shown}' took longer than its limit")


def _one_alignment_of_lines(count: int) -> bytes:
    lines = "".join(
        f'<Line length="1.0" staStart="{index}.0"><Start>0 {index}</Start><End>1 {index}</End></Line>'
        for index in range(count)
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<LandXML version="1.2">\n'
        f'<Alignments><Alignment name="a" length="{count}" staStart="0"><CoordGeom>{lines}</CoordGeom>'
        "</Alignment></Alignments>\n</LandXML>\n"
    ).encode()


def test_a_landxml_alignment_with_many_elements_is_checked_every_stride():
    # the checks: the start, the end of the parse, the alignment, then one per 256 elements. 1000 elements
    # give three more after the first three, so a refusal at the fifth check stops the read inside the
    # alignment
    token = _RefusesFromCheck(refuse_at=5, label="many.xml")
    with pytest.raises(ValueError, match="'many.xml' took longer than its limit"):
        landxml_reader.read_landxml(_one_alignment_of_lines(1000), token=token)
    assert token.calls == 5


def test_a_landxml_read_with_a_live_token_reads_every_alignment_element():
    alignments = landxml_reader.read_landxml(_one_alignment_of_lines(1000), token=CancelToken(60.0, "live"))
    assert len(alignments) == 1
    assert len(alignments[0].elements) == 1000


def _points_shapefile(folder: Path, count: int) -> Path:
    base = folder / "many"
    writer = pyshp.Writer(str(base), shapeType=pyshp.POINT)
    writer.field("name", "C", size=20)
    for index in range(count):
        writer.point(14.0 + index * 1e-5, 50.0)
        writer.record(f"p{index}")
    writer.close()
    return base.with_suffix(".shp")


def test_a_shapefile_read_checks_its_token_once_per_record_batch(tmp_path):
    path = _points_shapefile(tmp_path, 600)
    token = _RefusesFromCheck(refuse_at=2, label="many.shp")
    with pytest.raises(ValueError, match="'many.shp' took longer than its limit"):
        shp_reader._parse_file(path, token)
    assert token.calls == 2  # record 0, then record 256


def test_a_cancel_during_a_shapefile_read_stays_a_cancel(tmp_path):
    path = _points_shapefile(tmp_path, 600)
    token = CancelToken(label="many.shp")
    token.cancel()
    with pytest.raises(Cancelled):
        shp_reader._parse_file(path, token)
