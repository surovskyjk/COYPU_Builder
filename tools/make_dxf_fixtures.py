"""Writes the synthetic DXF fixtures of the DXF reader tests (T-183, ADR 0009).

Every drawing here is invented: its geometry is chosen so that a test can compute the expected result with
arithmetic of its own, and none is a real drawing or survey. The files are written with `ezdxf` into
`backend/tests/fixtures/dxf/`, and each stays well under 200 KB. Run from the repository root:

    uv run --no-sync python ../tools/make_dxf_fixtures.py     (from backend/)

The generator is deterministic: the same ezdxf version writes the same bytes, and a test never reads a file
this script did not write.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import ezdxf

FIXTURES = Path(__file__).resolve().parents[1] / "backend" / "tests" / "fixtures" / "dxf"
NEST_LEVELS = 16


def _doc(units: int = 6, version: str = "R2013"):
    doc = ezdxf.new(version)
    doc.header["$INSUNITS"] = units
    return doc


def _layer(doc, name: str, colour: int) -> None:
    doc.layers.add(name, color=colour)


def write_basic(path: Path) -> None:
    """Lines, a bulge polyline, an arc, a circle, a point, texts on several layers, with a block reference of
    a 2D polyline, true colour and ACI colour. Coordinates are Křovák-like, all positive (the tokens of a
    drawing whose east is -x and north is -y)."""
    doc = _doc()
    _layer(doc, "PARCELS", 1)
    _layer(doc, "UTILITY", 5)
    _layer(doc, "LABELS", 3)
    msp = doc.modelspace()
    msp.add_line((100.0, 200.0), (300.0, 200.0), dxfattribs={"layer": "PARCELS"})
    msp.add_lwpolyline(
        [(400.0, 200.0, 0.0), (500.0, 200.0, 1.0), (600.0, 200.0, 0.0)],
        format="xyb",
        dxfattribs={"layer": "PARCELS"},
    )
    msp.add_arc((800.0, 200.0), 40.0, 0.0, 90.0, dxfattribs={"layer": "UTILITY"})
    msp.add_circle((900.0, 200.0), 30.0, dxfattribs={"layer": "UTILITY", "true_color": 0x00A0FF})
    msp.add_point((1000.0, 200.0), dxfattribs={"layer": "LABELS"})
    msp.add_text(
        "Parcel 12", dxfattribs={"layer": "LABELS", "height": 2.0, "rotation": 30.0, "insert": (100.0, 400.0)}
    )
    msp.add_mtext(
        "Line one\\PLine two", dxfattribs={"layer": "LABELS", "char_height": 1.5, "insert": (120.0, 420.0)}
    )
    polyline = msp.add_polyline2d(
        [(200.0, 600.0, 0.0), (300.0, 600.0, 0.5), (300.0, 700.0, 0.0)], format="xyb"
    )
    polyline.dxf.layer = "PARCELS"
    doc.saveas(path)


def write_nested(path: Path) -> None:
    """A block CELL, a block OUTER that holds a rotated, scaled and mirrored CELL, a top-level OUTER with its
    own rotation, scale and mirror, and a MINSERT array of TILE. Its expected points are computed in the
    test."""
    doc = _doc()
    _layer(doc, "CELLS", 2)
    cell = doc.blocks.new("CELL")
    cell.add_line((0.0, 0.0), (1.0, 0.0), dxfattribs={"layer": "0"})
    cell.add_line((0.0, 0.0), (0.0, 2.0), dxfattribs={"layer": "0"})
    outer = doc.blocks.new("OUTER")
    outer.add_blockref("CELL", (10.0, 0.0), dxfattribs={"rotation": 90.0, "xscale": 2.0, "yscale": 3.0})
    outer.add_blockref("CELL", (-5.0, 4.0), dxfattribs={"xscale": -1.0})
    tile = doc.blocks.new("TILE")
    tile.add_line((0.0, 0.0), (4.0, 0.0), dxfattribs={"layer": "0"})
    tile.add_line((4.0, 0.0), (4.0, 4.0), dxfattribs={"layer": "0"})
    msp = doc.modelspace()
    msp.add_blockref(
        "OUTER",
        (1000.0, 2000.0),
        dxfattribs={"rotation": 30.0, "xscale": 1.5, "yscale": 1.5, "layer": "CELLS"},
    )
    msp.add_blockref(
        "TILE",
        (0.0, 5000.0),
        dxfattribs={
            "row_count": 2,
            "column_count": 3,
            "row_spacing": 10.0,
            "column_spacing": 20.0,
            "layer": "CELLS",
        },
    )
    doc.saveas(path)


def write_mm(path: Path) -> None:
    """A drawing in millimetres: a 1 000 mm line and a 2 000 mm arc of radius 500 mm, to read as metres."""
    doc = _doc(units=4)
    msp = doc.modelspace()
    msp.add_line((1000000.0, 2000000.0), (1001000.0, 2000000.0))
    msp.add_arc((1000000.0, 2100000.0), 500.0, 0.0, 180.0)
    doc.saveas(path)


def write_krovak(path: Path, sign: int) -> None:
    """The same two points in a Křovák drawing: with sign +1 the tokens are positive (east = -x, north = -y),
    with sign -1 they are negative and already east and north. Both give E = -740 000 and N = -1 050 000."""
    doc = _doc()
    msp = doc.modelspace()
    east, north = -740000.0 * sign, -1050000.0 * sign
    msp.add_point((east, north))
    msp.add_line((east, north), (east + 100.0 * sign, north + 50.0 * sign))
    doc.saveas(path)


def write_survey(path: Path) -> None:
    """A synthetic survey on the plane z = 200 + 0.01 x - 0.02 y: points (POINT and blocks with a height
    attribute), and a 3D breakline. A survey of this shape makes an exact plane, so the TIN can be checked."""
    doc = _doc()
    _layer(doc, "SURVEY_PTS", 7)
    _layer(doc, "SURVEY_BREAK", 4)
    doc.blocks.new("SPOT")
    msp = doc.modelspace()
    for i in range(6):
        for j in range(6):
            x, y = 1000.0 + 25.0 * i, 2000.0 + 25.0 * j
            msp.add_point((x, y, 200.0 + 0.01 * x - 0.02 * y), dxfattribs={"layer": "SURVEY_PTS"})
    spot = doc.blocks.get("SPOT")
    spot.add_point((0.0, 0.0, 0.0))
    for i in range(3):
        x, y = 1100.0 + 40.0 * i, 2100.0 + 10.0 * i
        block = msp.add_blockref(
            "SPOT", (x, y, 200.0 + 0.01 * x - 0.02 * y), dxfattribs={"layer": "SURVEY_PTS"}
        )
        block.add_attrib("HEIGHT", f"{200.0 + 0.01 * x - 0.02 * y:.3f}", insert=(0.0, 0.0))
    corners = [(x, 2500.0) for x in (1000.0, 1125.0)]
    msp.add_polyline3d(
        [(x, y, 200.0 + 0.01 * x - 0.02 * y) for x, y in corners], dxfattribs={"layer": "SURVEY_BREAK"}
    )
    doc.saveas(path)


def write_nested_chain(path: Path, levels: int) -> None:
    """A chain of `levels` blocks, each holding the next, the last one a line: the top-level INSERT gives
    `levels` levels of nesting below it. Sixteen are allowed, seventeen are refused."""
    doc = _doc()
    for level in range(levels):
        block = doc.blocks.new(f"LEVEL{level:02d}")
        if level + 1 < levels:
            block.add_blockref(f"LEVEL{level + 1:02d}", (0.0, 0.0))
        else:
            block.add_line((0.0, 0.0), (1.0, 1.0))
    doc.modelspace().add_blockref("LEVEL00", (500.0, 500.0))
    doc.saveas(path)


def write_self_reference(path: Path) -> None:
    """A block that holds an insertion of itself, the refusal the reader must name."""
    doc = _doc()
    loop = doc.blocks.new("LOOP")
    loop.add_line((0.0, 0.0), (1.0, 0.0))
    loop.add_blockref("LOOP", (2.0, 0.0))
    doc.modelspace().add_blockref("LOOP", (0.0, 0.0))
    doc.saveas(path)


def write_cp1250(path: Path) -> None:
    """A text with the Czech letters Ž and ř. ezdxf writes the header's code page from `doc.encoding`, so the
    file names ANSI_1250 and its text is Windows-1250 bytes."""
    doc = _doc(version="R2000")
    doc.encoding = "cp1250"
    doc.modelspace().add_text("Žluťoučký kůň ř", dxfattribs={"height": 2.0, "insert": (10.0, 10.0)})
    doc.saveas(path)


def write_damaged(path: Path) -> None:
    """A small drawing whose entities section was never closed, as a CAD export that stopped half-way leaves
    it: the end-of-file marker is there, the section's end is not. Recovery adds the missing end and reports
    it
    as one repair, which the reader turns into a warning."""
    text = (
        "  0\nSECTION\n  2\nHEADER\n  9\n$INSUNITS\n 70\n6\n  0\nENDSEC\n"
        "  0\nSECTION\n  2\nENTITIES\n"
        "  0\nLINE\n  8\n0\n 10\n100.0\n 20\n200.0\n 11\n300.0\n 21\n200.0\n"
        "  0\nLINE\n  8\n0\n 10\n310.0\n 20\n210.0\n 11\n320.0\n 21\n210.0\n"
        "  0\nEOF\n"
    )
    path.write_bytes(text.encode("ascii"))


def write_all(out: Path) -> None:
    """Every fixture into `out`, with ezdxf's fixed metadata on: its header dates and GUIDs are then the same
    at every save, so the same generator writes the same bytes on any day."""
    out.mkdir(parents=True, exist_ok=True)
    previous = ezdxf.options.write_fixed_meta_data_for_testing
    ezdxf.options.write_fixed_meta_data_for_testing = True
    try:
        write_basic(out / "basic.dxf")
        write_nested(out / "nested_inserts.dxf")
        write_mm(out / "units_mm.dxf")
        write_krovak(out / "krovak_positive.dxf", +1)
        write_krovak(out / "krovak_negative.dxf", -1)
        write_survey(out / "survey.dxf")
        write_nested_chain(out / "nest16.dxf", NEST_LEVELS)
        write_nested_chain(out / "nest17.dxf", NEST_LEVELS + 1)
        write_self_reference(out / "self_reference.dxf")
        write_cp1250(out / "cp1250.dxf")
        write_damaged(out / "damaged.dxf")
    finally:
        ezdxf.options.write_fixed_meta_data_for_testing = previous
    for item in out.glob("*.dxf"):
        item.write_bytes(item.read_bytes().replace(b"\r\n", b"\n"))


def main(out: Path = FIXTURES) -> int:
    write_all(out)
    for item in sorted(out.glob("*.dxf")):
        print(f"{item.name}: {item.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    if os.environ.get("PYTHONHASHSEED") != "0":
        # ezdxf writes some objects (the layout placeholders) in hash order, so the generator runs again under
        # a fixed hash seed; the bytes then do not depend on the process that wrote them
        env = {**os.environ, "PYTHONHASHSEED": "0"}
        done = subprocess.run([sys.executable, "-X", "utf8", __file__, *sys.argv[1:]], env=env, check=False)
        sys.exit(done.returncode)
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else FIXTURES))
