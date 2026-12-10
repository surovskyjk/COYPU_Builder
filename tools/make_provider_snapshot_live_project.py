"""Writes the project file the live provider-snapshot test opens (T-156 B2, fix round 1, item 13).

The file holds one online source saved before the provider cache existed: an origin, no body rows and
no cache copy, so it opens unavailable. The file is written by the backend's own writer, `write_document`,
and the path is given by the test, which keeps it under its temporary folder outside the repository.

Run it with the backend's venv, from the backend folder:
    uv run --no-sync python -X utf8 ../tools/make_provider_snapshot_live_project.py <absolute .coypub path>
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

from coypu_builder.domain.crs import BasePoint, ProjectCRS
from coypu_builder.domain.sources import CorridorClip, ImportSettings, ProviderOrigin, SourceDataset
from coypu_builder.io.project.coypub import ProjectDocument, StoredSource, now_iso, write_document

PROVIDER_ID = "cuzk-buildings"
QUERY = '{"clip": {"type": "corridor", "buffer_m": 300.0}}'
SOURCE_NAME = "Live test buildings"
CRS = "EPSG:5514"


def build_document() -> ProjectDocument:
    created = now_iso()
    dataset = SourceDataset(
        id="b-live-cuzk",
        kind="buildings",
        name=SOURCE_NAME,
        format_id="gml",
        origin=ProviderOrigin(provider_id=PROVIDER_ID, query=QUERY),
        settings=ImportSettings(horizontal_crs=CRS, clip=CorridorClip(buffer_m=300.0)),
        declared_crs=CRS,
        effective_crs=CRS,
        transformation="none",
        transformation_accuracy_m=None,
        licence="",
        attribution="",
        imported_at=created,
        tool_version="live-test",
        objects=(),
    )
    return ProjectDocument(
        project_id=str(uuid.uuid4()),
        name="Live provider snapshot test",
        created_at=created,
        saved_at=None,
        crs=ProjectCRS(CRS),
        base_point=BasePoint(easting=-739000.0, northing=-1045000.0, height=0.0),
        alignments={},
        runs={},
        trainsets={},
        stops=(),
        sources={dataset.id: StoredSource(dataset=dataset)},
    )


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(
            "usage: make_provider_snapshot_live_project.py <absolute path of the .coypub to write>",
            file=sys.stderr,
        )
        return 2
    path = Path(argv[1])
    if not path.is_absolute() or not path.parent.is_dir():
        print("the path must be absolute and its folder must exist", file=sys.stderr)
        return 2
    write_document(path, build_document())
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
