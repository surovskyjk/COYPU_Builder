"""`landxml` command: write the alignments of a LandXML file or a COYPU archive as LandXML 1.2 (T-169)."""

from __future__ import annotations

import argparse
import os
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pyproj.exceptions import ProjError

from coypu_io_landxml.reader import LandXmlAlignment, StationEquation, read_landxml, to_alignment
from coypu_io_landxml.writer import write_landxml
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment

COYPU_SUFFIX = ".coypu"
ELEMENT_TAGS = ("Line", "Curve", "Spiral")
PROFILE_TAGS = ("PVI", "ParaCurve", "CircCurve")


@dataclass(frozen=True)
class SourceAlignments:
    """The alignments of a source file, as the importer reads them, with the CRS and the notes to show."""

    crs: ProjectCRS
    alignments: list[Alignment]
    notes: list[str] = field(default_factory=list)
    equations: list[tuple[StationEquation, ...]] = field(default_factory=list)  # of each alignment (T-309)


def _coypu_raws(path: Path) -> tuple[list[LandXmlAlignment], int | None, list[str]]:
    """The embedded LandXML of a COYPU archive, with the optimised alignment in place of the original when
    COYPU's optimisation passes its gates: the same choice `import.coypu` makes for a single alignment."""
    from coypu_io_coypu.archive import read_coypu
    from coypu_io_coypu.geometry import optimised_alignment

    project = read_coypu(path)
    texts = [text for name, text in project.raw_assets.items() if name.endswith(".xml")]
    if not texts:
        raise ValueError(f"{path.name} carries no embedded LandXML alignment")
    raws = [raw for text in texts for raw in read_landxml(text.encode("utf-8"))]
    notes: list[str] = []
    if project.chainage_map is not None and len(raws) == 1:
        optimised, geometry_notes = optimised_alignment(project, raws[0])
        notes.extend(geometry_notes)
        if optimised is not None:
            raws = [optimised]
    return raws, project.epsg, notes


def read_source(path: Path, crs_definition: str | None = None) -> SourceAlignments:
    """Every alignment of a LandXML file or a COYPU archive, in the CRS given or the one the source names.
    Raises ValueError with one sentence when the source is unusable."""
    if not path.is_file():
        raise ValueError(f"no such file: {path}")
    try:
        if path.suffix.lower() == COYPU_SUFFIX:
            raws, epsg, notes = _coypu_raws(path)
        else:
            raws = read_landxml(path)
            epsg, notes = (raws[0].epsg if raws else None), []
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001 - any parse failure is reported as one sentence
        raise ValueError(f"cannot read {path.name}: {exc}") from exc
    if not raws:
        raise ValueError(f"{path.name} contains no <Alignment> element")
    crs_def = crs_definition or (f"EPSG:{epsg}" if epsg is not None else None)
    if crs_def is None:
        raise ValueError(f"{path.name} names no coordinate system; pass --crs")
    try:
        crs = ProjectCRS(crs_def)
    except ProjError as exc:
        raise ValueError(f"unknown CRS '{crs_def}': {exc}") from exc
    alignments, equations = [], []
    for raw in raws:
        conversion = to_alignment(raw, crs)
        notes.extend(conversion.report.warnings)
        alignments.append(conversion.alignment)
        equations.append(conversion.station_equations)
    return SourceAlignments(crs, alignments, notes, equations)


def summary_lines(data: bytes) -> list[str]:
    """One line per alignment of a written file: its name, its length, and the count of each element type."""
    root = ET.fromstring(data)
    lines = []
    for aln in root.iter():
        if aln.tag.rsplit("}", 1)[-1] != "Alignment":
            continue
        kinds: Counter[str] = Counter()
        spi_types: Counter[str] = Counter()
        for geom in aln.iter():
            local = geom.tag.rsplit("}", 1)[-1]
            if local in ELEMENT_TAGS:
                kinds[local] += 1
                if local == "Spiral":
                    spi_types[geom.get("spiType", "")] += 1
        profile = {tag: 0 for tag in PROFILE_TAGS}
        for el in aln.iter():
            local = el.tag.rsplit("}", 1)[-1]
            if local in profile:
                profile[local] += 1
        cant = sum(1 for el in aln.iter() if el.tag.rsplit("}", 1)[-1] == "CantStation")
        elements = ", ".join(f"{tag} {kinds[tag]}" for tag in ELEMENT_TAGS)
        spirals = ", ".join(f"{name} {count}" for name, count in sorted(spi_types.items()))
        profile_text = ", ".join(f"{tag} {profile[tag]}" for tag in PROFILE_TAGS)
        lines.append(
            f"alignment '{aln.get('name', '')}': length {float(aln.get('length', 'nan')):.3f} m; "
            f"{elements} ({spirals or 'no spirals'}); {profile_text}; CantStation {cant}"
        )
    return lines


def _fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 1


def _is_same_file(source: Path, output: Path) -> bool:
    if source.exists() and output.exists():
        return os.path.samefile(source, output)
    return source.resolve() == output.resolve()


def run_landxml_export(args: argparse.Namespace) -> int:
    from coypu_io_gis.envelope import check_overwrite

    source = Path(args.source)
    output = Path(args.output)
    try:
        read = read_source(source, args.crs)
    except ValueError as exc:
        return _fail(str(exc))
    if read.crs.crs.is_geographic:
        return _fail(
            f"CRS {read.crs.name} is geographic (degrees); LandXML export needs a projected CRS in metres"
        )
    if _is_same_file(source, output):
        return _fail(f"the output would overwrite the source file {source.name}; choose another -o")
    try:
        check_overwrite(output, args.force)
    except FileExistsError as exc:
        return _fail(str(exc))
    try:
        data = write_landxml(
            read.alignments,
            read.crs,
            krovak_tokens=args.krovak_tokens,
            station_equations=read.equations,
        )
    except ValueError as exc:
        return _fail(f"cannot write {source.name}: {exc}")
    if not output.parent.is_dir():
        return _fail(f"output folder does not exist: {output.parent}")
    try:
        output.write_bytes(data)
    except OSError as exc:
        return _fail(f"cannot write {output.name}: {exc}")
    for note in read.notes:
        print(f"note: {note}", file=sys.stderr)
    print(f"file:        {source}")
    print(f"crs:         {read.crs}")
    for line in summary_lines(data):
        print(line)
    print(f"wrote:       {output}")
    return 0


def add_landxml_parser(sub: Any) -> None:
    landxml = sub.add_parser("landxml", help="write alignments as LandXML 1.2")
    actions = landxml.add_subparsers(dest="landxml_command", required=True)
    export = actions.add_parser("export", help="write every alignment of a LandXML file or COYPU archive")
    export.add_argument("source", help="LandXML file or COYPU archive (.coypu)")
    export.add_argument("-o", "--output", required=True, help="output LandXML file")
    export.add_argument(
        "--crs", default=None, help="project CRS (EPSG code, WKT or PROJ string); default: from the source"
    )
    export.add_argument(
        "--krovak-tokens",
        choices=("positive", "negative"),
        default="positive",
        help="Krovak point values: positive engineering values (default) or true EPSG:5514 values",
    )
    export.add_argument("--force", action="store_true", help="overwrite an existing output file")
