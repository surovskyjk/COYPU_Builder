"""Regenerate the schema-1 fixture of the migration tests (T-166 B1):
`backend/tests/fixtures/schema1/phase1_kralupy.coypub`.

The file is written by the Phase 1 code, so this script runs against a checkout of commit 4f3a077 (the last
Phase 1 commit), not against this tree. Its content is the Kralupy alignment, one run, one trainset, stops,
and a source with its file and blobs. The checkout is only read; the file is written to `--out`:

    python tools/make_schema1_fixture.py --checkout <checkout of 4f3a077> \
        --out backend/tests/fixtures/schema1/phase1_kralupy.coypub

Run it in an environment with the backend's dependencies, for example `uv run --no-sync python tools/...` from
`backend/` of this tree. The script never imports this tree's packages.
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import tempfile
from pathlib import Path


def _use_checkout(checkout: Path) -> None:
    """Put the Phase 1 packages of `checkout` first on the import path."""
    for src in reversed(sorted((checkout / "backend" / "packages").glob("*/src"))):
        sys.path.insert(0, str(src))
    sys.path.insert(
        0, str(checkout / "backend" / "tests")
    )  # the synthetic fixtures the sources are built from


def build(checkout: Path, out: Path) -> None:
    _use_checkout(checkout)
    import numpy as np  # noqa: F401  (the terrain helpers need it)

    from coypu_document import coypub
    from coypu_document.coypub import ProjectDocument, StoredAlignment, StoredRun, StoredSource
    from coypu_document.store import StoredFile
    from coypu_io_coypu.catalogue.vehicles import load_catalogue, resolve
    from coypu_io_landxml.reader import read_landxml, to_alignment
    from coypu_kernel.crs import BasePoint, ProjectCRS
    from coypu_kinematics.run import Stop
    from coypu_kinematics.trainset_def import Trainset
    from coypu_model.sources import FileOrigin
    from fixtures.synthetic.kinematics import dwell_run
    from fixtures.synthetic.project_wire import _source_dataset, _write_las
    from fixtures.synthetic.terrain import sample_irregular

    if not Path(coypub.__file__).resolve().is_relative_to(checkout):  # an editable install must not shadow it
        raise SystemExit(f"coypu_document was imported from {coypub.__file__}, not from the checkout")
    crs = ProjectCRS("EPSG:5514")
    xml = checkout / "backend" / "tests" / "fixtures" / "kralupy" / "kralupy_neratovice_092.xml"
    (raw,) = read_landxml(xml)
    alignment = to_alignment(raw, crs).alignment
    trainset = Trainset.from_spec(resolve(load_catalogue(), "dmu_br650_cd840"))
    with tempfile.TemporaryDirectory(prefix="schema1-") as folder:
        # A 40 m mean spacing keeps the LAS near 36 KB (about 1 200 points): the fixture stays under 200 KB.
        las = _write_las(
            Path(folder) / "terrain.las",
            sample_irregular((-747000.0, -1026000.0, -745800.0, -1024400.0), 40.0, seed=3),
        )
        digest = hashlib.sha256(las.read_bytes()).hexdigest()
        source = StoredSource(
            dataset=_source_dataset(FileOrigin(("terrain.las",), (digest,))),
            files=(StoredFile(name="terrain.las", sha256=digest, size=las.stat().st_size, path=las),),
        )
        document = ProjectDocument(
            project_id="phase1-kralupy",
            name="phase1_kralupy",
            created_at="2026-11-01T00:00:00+00:00",
            saved_at=None,
            crs=crs,
            base_point=BasePoint(-733000.0, -1024800.0, 200.0),
            alignments={"a1": StoredAlignment(alignment, ("a warning",), True)},
            runs={"r1": StoredRun(run=dwell_run(), source="s1", alignment_id="a1", trainset_id="t1")},
            trainsets={"t1": trainset},
            stops=(Stop(station_m=1200.0, dwell_s=20.0, name="Halt", stop_id="h1", patterns=("p1",)),),
            sources={"s1": source},
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            out.unlink()
        coypub.write_document(out, document)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--checkout", required=True, type=Path, help="a checkout of commit 4f3a077")
    parser.add_argument("--out", required=True, type=Path, help="where the fixture is written")
    args = parser.parse_args()
    build(args.checkout.resolve(), args.out.resolve())
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
