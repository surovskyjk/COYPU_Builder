"""The IFC export job on a fixed view (ADR 0024 §1 and §10, T-222 acceptance 4 and 6): byte-identical
exports, a cancel that leaves no file, the three path refusals with their keys, and a kind without a row
counted as unmapped.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from coypu_io_ifc.export import ExportOptions, export
from coypu_io_ifc.view import EntityInfo, ProjectInfo, VariantInfo
from coypu_kernel.cancel import Cancelled, CancelToken
from coypu_kernel.messages import MessageError

pytest.importorskip("ifcopenshell")

PROJECT_ID = "0a1b2c3d-0000-4000-8000-000000000001"
TRACK = "0a1b2c3d-0000-4000-8000-0000000000a1"
ROAD = "0a1b2c3d-0000-4000-8000-0000000000a2"
RUN = "0a1b2c3d-0000-4000-8000-0000000000a3"
TIME = "2026-12-15T10:00:00"


class FixedView:
    """An `IfcExportView` of fixed values.

    One heavy-rail track, one road, and one run, which has no table row.
    """

    def __init__(self, revision: int = 7, entities: tuple[EntityInfo, ...] | None = None) -> None:
        self._revision = revision
        self._entities = entities if entities is not None else _entities()

    def project(self) -> ProjectInfo:
        return ProjectInfo(PROJECT_ID, "Fixture", "EPSG:5514", "Bpv", (-745000.0, -1036000.0, 180.0))

    def variant(self) -> VariantInfo:
        return VariantInfo("v-base", "Base")

    def cursor_revision(self) -> int:
        return self._revision

    def entities(self) -> tuple[EntityInfo, ...]:
        return self._entities

    def stages(self) -> tuple[()]:
        return ()

    def terrain_tiles(self, buffer_m: float) -> None:
        return None


def _entities() -> tuple[EntityInfo, ...]:
    return (
        EntityInfo(
            TRACK,
            "alignment_design",
            "track",
            "Main line",
            mode="heavy_rail",
            status="existing",
            provenance="authored",
            lineage=TRACK,
            props={"classification": {"code": "B2", "system": "Fixture classes"}},
        ),
        EntityInfo(
            ROAD,
            "alignment_design",
            "carriageway",
            "Access road",
            mode="road_service",
            status="new",
            provenance="derived",
            lineage=ROAD,
        ),
        EntityInfo(RUN, "run", "shuttle", "Shuttle run"),
    )


def _options(**kwargs) -> ExportOptions:
    return ExportOptions(time=TIME, **kwargs)


def test_two_exports_of_an_unchanged_view_are_byte_identical(tmp_path):
    # The header names the file, so both exports write `out.ifc`, each in its own folder.
    first = tmp_path / "first" / "out.ifc"
    second = tmp_path / "second" / "out.ifc"
    first.parent.mkdir()
    second.parent.mkdir()
    export(FixedView(), first, _options())
    export(FixedView(), second, _options())
    assert first.read_bytes() == second.read_bytes()


def test_the_cursor_revision_is_stamped_into_coypu_design(tmp_path):
    import ifcopenshell
    import ifcopenshell.util.element as element

    target = tmp_path / "stamped.ifc"
    export(FixedView(revision=42), target, _options())
    file = ifcopenshell.open(str(target))
    track = next(p for p in file.by_type("IfcRailwayPart") if p.Name == "Main line")
    assert element.get_pset(track, "COYPU_Design")["Revision"] == 42


def test_the_summary_counts_products_and_names_the_unmapped_kind(tmp_path):
    summary = export(FixedView(), tmp_path / "out.ifc", _options())
    # The site, the railway, the road, and one part for each of the two designs.
    assert summary.products == 5
    assert [(c.kind, c.count) for c in summary.unmapped] == [("run", 1)]
    assert summary.deferred == ()
    assert summary.cursor_revision == 7
    (warning,) = [w for w in summary.warnings if w.key == "ifc.unmapped"]
    assert warning.args["count"] == 1
    # T-291: the warning names the entity, and the report of the child process keeps it
    run = next(item.id for item in FixedView().entities() if item.kind == "run")
    assert warning.ids == summary.unmapped[0].ids == (run,)


def test_a_cancelled_export_leaves_no_file(tmp_path):
    target = tmp_path / "cancelled.ifc"
    token = CancelToken()
    token.cancel()
    with pytest.raises(Cancelled):
        export(FixedView(), target, _options(), token)
    assert not target.exists()
    assert list(tmp_path.glob("*.tmp")) == []


def test_an_existing_file_is_refused_without_overwrite(tmp_path):
    target = tmp_path / "exists.ifc"
    target.write_bytes(b"old")
    with pytest.raises(MessageError) as refused:
        export(FixedView(), target, _options())
    assert refused.value.key == "ifc.overwrite_refused"
    assert target.read_bytes() == b"old"


def test_an_existing_file_is_replaced_with_overwrite(tmp_path):
    target = tmp_path / "exists.ifc"
    target.write_bytes(b"old")
    export(FixedView(), target, _options(overwrite=True))
    assert target.read_bytes() != b"old"


def test_a_relative_path_is_refused(tmp_path):
    with pytest.raises(MessageError) as refused:
        export(FixedView(), Path("relative.ifc"), _options())
    assert refused.value.key == "ifc.path_not_absolute"


def test_a_path_without_the_ifc_suffix_is_refused(tmp_path):
    with pytest.raises(MessageError) as refused:
        export(FixedView(), tmp_path / "out.txt", _options())
    assert refused.value.key == "ifc.path_suffix"


def test_an_unknown_sleeper_option_is_refused_with_its_key():
    with pytest.raises(MessageError) as refused:
        ExportOptions(sleepers="all")
    assert refused.value.key == "ifc.bad_option"


def test_a_view_without_a_crs_is_refused(tmp_path):
    class NoCrs(FixedView):
        def project(self) -> ProjectInfo:
            base = super().project()
            return ProjectInfo(base.id, base.name, None, None, base.base_point)

    with pytest.raises(MessageError) as refused:
        export(NoCrs(), tmp_path / "nocrs.ifc", _options())
    assert refused.value.key == "ifc.no_crs"
