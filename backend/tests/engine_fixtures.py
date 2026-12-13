"""Synthetic corridors for the shared-engine tests, built in code so no data file enters the repository.

Each corridor is a horizontal alignment of lines and arcs joined by one transition family (clothoid, Bloss or
cubic parabola), with a cant table and a vertical profile. `as_landxml` writes it with Builder's own writer,
which is the text COYPU's parser reads in the equivalence gate.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import numpy as np

from coypu_design.alignment.alignment_design import evaluate
from coypu_design.alignment.derive import derive
from coypu_design.alignment.edits import set_radius
from coypu_io_coypu.archive import read_coypu
from coypu_io_landxml.reader import read_landxml, to_alignment
from coypu_io_landxml.writer import write_landxml
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.bloss import BlossCurve
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.geometry.clothoid import Clothoid
from coypu_kernel.geometry.cubic_parabola import CubicParabola
from coypu_kernel.geometry.horizontal import HorizontalAlignment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment, VerticalCurve
from coypu_kinematics.vehicle import CoypuVehicleRows

KROVAK = ProjectCRS("EPSG:5514")
KRALUPY_DIR = Path(__file__).parent / "fixtures" / "kralupy"
ORIGIN = (-732000.0, -1024000.0, 0.3)
CANT_ON_CURVE_MM = 120.0

Maker = Callable[[float, float, float], object]


def _chain(makers: list[Maker]) -> tuple[object, ...]:
    """Join the makers end to start from the corridor origin, each taking the previous end and heading."""
    x, y, heading = ORIGIN
    segments: list[object] = []
    for make in makers:
        segment = make(x, y, heading)
        segments.append(segment)
        x, y = float(segment.end[0]), float(segment.end[1])
        heading = float(segment.heading_end)
    return tuple(segments)


def _alignment(segments: tuple[object, ...], name: str) -> Alignment:
    horizontal = HorizontalAlignment(segments)
    total = float(horizontal.station_end)
    stations = [0.0]
    for segment in segments[:-1]:
        stations.append(stations[-1] + float(segment.length))
    cant_mm = [0.0 if segment.kind == "line" else CANT_ON_CURVE_MM for segment in segments]
    stations.append(total)
    cant_mm.append(0.0)
    cant = CantProfile(np.array(stations, dtype=float), np.array(cant_mm, dtype=float))
    vertical = VerticalAlignment(
        np.array([0.0, total / 2.0, total]),
        np.array([200.0, 203.0, 201.0]),
        curves=(VerticalCurve(total / 2.0, 120.0, "parabolic"),),
    )
    return Alignment(horizontal, vertical, cant, name=name)


def clothoid_corridor(radius: float = 300.0) -> Alignment:
    """Lines, clothoid transitions into a right and a left arc, with a curvature sign change on the way."""
    return _alignment(
        _chain(
            [
                lambda x, y, h: Line(x, y, h, 300.0),
                lambda x, y, h: Clothoid(x, y, h, 80.0, 0.0, 1.0 / radius),
                lambda x, y, h: CircularArc(x, y, h, 250.0, 1.0 / radius),
                lambda x, y, h: Clothoid(x, y, h, 80.0, 1.0 / radius, 0.0),
                lambda x, y, h: Line(x, y, h, 200.0),
                lambda x, y, h: Clothoid(x, y, h, 90.0, 0.0, -1.0 / 400.0),
                lambda x, y, h: CircularArc(x, y, h, 300.0, -1.0 / 400.0),
                lambda x, y, h: Clothoid(x, y, h, 90.0, -1.0 / 400.0, 0.0),
                lambda x, y, h: Line(x, y, h, 250.0),
            ]
        ),
        f"synthetic_clothoid_r{radius:g}",
    )


def bloss_corridor() -> Alignment:
    """Lines, Bloss transitions into a right and a left arc. Bloss cannot change sign inside one spiral."""
    return _alignment(
        _chain(
            [
                lambda x, y, h: Line(x, y, h, 300.0),
                lambda x, y, h: BlossCurve(x, y, h, 120.0, 0.0, 1.0 / 300.0),
                lambda x, y, h: CircularArc(x, y, h, 240.0, 1.0 / 300.0),
                lambda x, y, h: BlossCurve(x, y, h, 120.0, 1.0 / 300.0, 0.0),
                lambda x, y, h: Line(x, y, h, 200.0),
                lambda x, y, h: BlossCurve(x, y, h, 100.0, 0.0, -1.0 / 350.0),
                lambda x, y, h: CircularArc(x, y, h, 280.0, -1.0 / 350.0),
                lambda x, y, h: BlossCurve(x, y, h, 100.0, -1.0 / 350.0, 0.0),
                lambda x, y, h: Line(x, y, h, 250.0),
            ]
        ),
        "synthetic_bloss",
    )


def cubic_corridor() -> Alignment:
    """Lines, cubic parabola entry and exit spirals into a right and a left arc."""
    return _alignment(
        _chain(
            [
                lambda x, y, h: Line(x, y, h, 300.0),
                lambda x, y, h: CubicParabola(x, y, h, 60.0, 300.0, 1.0, False),
                lambda x, y, h: CircularArc(x, y, h, 240.0, 1.0 / 300.0),
                lambda x, y, h: CubicParabola(x, y, h, 60.0, 300.0, 1.0, True),
                lambda x, y, h: Line(x, y, h, 200.0),
                lambda x, y, h: CubicParabola(x, y, h, 70.0, 250.0, -1.0, False),
                lambda x, y, h: CircularArc(x, y, h, 260.0, -1.0 / 250.0),
                lambda x, y, h: CubicParabola(x, y, h, 70.0, 250.0, -1.0, True),
                lambda x, y, h: Line(x, y, h, 250.0),
            ]
        ),
        "synthetic_cubic",
    )


def as_landxml(alignment: Alignment) -> bytes:
    return write_landxml([alignment], KROVAK)


def without_station_start(text: bytes) -> bytes:
    """The same LandXML with the staStart of its second horizontal element removed."""
    matches = list(re.finditer(rb'<(Spiral|Curve|Line)\b[^>]*\bstaStart="[^"]*"', text))
    element = matches[1]
    snippet = element.group(0)
    cut = re.sub(rb'\s+staStart="[^"]*"', b"", snippet)
    return text[: element.start()] + cut + text[element.end() :]


def uppercase_rot(text: bytes) -> bytes:
    """The same LandXML with the first `rot="ccw"` written as `rot="CCW"`, which COYPU reads as clockwise."""
    if b'rot="ccw"' not in text:
        raise ValueError("the corridor has no ccw element to make uppercase")
    return text.replace(b'rot="ccw"', b'rot="CCW"', 1)


def edited_landxml(new_radius: float = 280.0) -> bytes:
    """A T-172 design edit of the clothoid corridor, written as LandXML.

    The corridor is written, read back and derived into a design, the first curve's PI radius is changed
    through `set_radius` (which runs `apply_horizontal`), and the evaluated alignment is written by Builder's
    writer. The text is what an edit leaves in a file, and COYPU reads it like any other LandXML.
    """
    imported = to_alignment(read_landxml(as_landxml(ramped_clothoid_corridor()))[0], KROVAK).alignment
    derivation = derive(imported)
    if derivation.design is None:
        raise ValueError(f"the corridor does not derive into a design: {derivation.unrepresented}")
    index = next(i for i, pi in enumerate(derivation.design.pis) if pi.radius is not None)
    edited = set_radius(derivation.design, index, new_radius).design
    return write_landxml([evaluate(edited)], KROVAK)


def _ramped_cant(segments: tuple[object, ...]) -> tuple[list[float], list[float]]:
    """Cant stations and values, with a linear ramp along each clothoid and a plateau on each arc."""
    stations: list[float] = []
    values: list[float] = []
    start = 0.0
    for segment in segments:
        length = float(segment.length)
        if segment.kind == "line":
            ends = (0.0, 0.0)
        elif segment.kind == "arc":
            ends = (CANT_ON_CURVE_MM, CANT_ON_CURVE_MM)
        elif segment.kind == "clothoid":
            ends = (
                (0.0, CANT_ON_CURVE_MM)
                if abs(segment.curvature_start) < abs(segment.curvature_end)
                else (
                    CANT_ON_CURVE_MM,
                    0.0,
                )
            )
        else:
            raise ValueError(f"no cant ramp for a {segment.kind} segment")
        for station, value in ((start, ends[0]), (start + length, ends[1])):
            if stations and station == stations[-1] and value == values[-1]:
                continue
            stations.append(station)
            values.append(value)
        start += length
    return stations, values


def ramped_clothoid_corridor() -> Alignment:
    """The clothoid corridor of `clothoid_corridor`, with its cant ramped through each transition.

    The design import (`derive`) takes only a cant that follows a ramp and a plateau. The cant steps of
    `clothoid_corridor` do not, and the horizontal geometry is the same.
    """
    base = clothoid_corridor()
    segments = base.horizontal.segments
    stations, values = _ramped_cant(segments)
    stations[-1] = float(base.horizontal.station_end)
    cant = CantProfile(np.array(stations, dtype=float), np.array(values, dtype=float))
    return Alignment(base.horizontal, base.vertical, cant, name="synthetic_ramped_clothoid")


def straight_corridor() -> Alignment:
    """Two lines and no curve: no cant is designed and every element is a straight."""
    return _alignment(
        _chain(
            [
                lambda x, y, h: Line(x, y, h, 300.0),
                lambda x, y, h: Line(x, y, h, 400.0),
            ]
        ),
        "synthetic_straight",
    )


def mixed_vertical_corridor() -> Alignment:
    """The clothoid corridor with a parabolic vertical curve and a circular one, so both kinds are written."""
    base = clothoid_corridor()
    total = float(base.horizontal.station_end)
    vertical = VerticalAlignment(
        np.array([0.0, total / 3.0, 2.0 * total / 3.0, total]),
        np.array([200.0, 203.0, 198.0, 201.0]),
        curves=(
            VerticalCurve(total / 3.0, 120.0, "parabolic"),
            VerticalCurve(2.0 * total / 3.0, 100.0, "circular"),
        ),
    )
    return Alignment(base.horizontal, vertical, base.cant, name="synthetic_mixed_vertical")


def without_cant_stations(text: bytes) -> bytes:
    """The same LandXML with every CantStation taken out, so the cant is synthesised by the reader."""
    stripped = re.sub(rb"<CantStation\b[^>]*/>", b"", text)
    if b"<CantStation" in stripped:
        raise ValueError("a CantStation is written in a form this helper does not take out")
    return stripped


def unsorted_duplicated_cant(text: bytes) -> bytes:
    """The corridor's cant table with three rows added after the others: out of order, one an exact repeat."""
    if text.count(b"</Cant>") != 1:
        raise ValueError("the corridor's cant is not written as one Cant element")
    extra = (
        b'<CantStation station="150" appliedCant="40"/>'
        b'<CantStation station="20" appliedCant="110"/>'
        b'<CantStation station="150" appliedCant="40"/>'
    )
    return text.replace(b"</Cant>", extra + b"</Cant>")


def two_alignments_landxml() -> bytes:
    """One LandXML file with two alignments: the clothoid corridor first, the Bloss corridor second."""
    first = as_landxml(clothoid_corridor())
    second_alignment = re.search(rb"<Alignment\b.*</Alignment>", as_landxml(bloss_corridor()), re.DOTALL)
    if second_alignment is None:
        raise ValueError("the Bloss corridor has no Alignment element")
    if first.count(b"</Alignments>") != 1:
        raise ValueError("the clothoid corridor is not written as one Alignments element")
    return first.replace(b"</Alignments>", second_alignment.group(0) + b"</Alignments>", 1)


VEHICLE_A = {
    "name": "Gate Vehicle A",
    "rotMassFactor": 1.08,
    "massTonnes": 180.0,
    "lengthM": 120.0,
    "maxSpeedKmh": 160.0,
    "brakeDecelMs2": 0.9,
    "maxCantDeficiencyMm": 150.0,
    "resCoefficients": [1.8, 0.01, 0.0005],
    "tracBands": [
        [0.0, 60.0, 120.0, 0.0, 0.0],
        [60.0, 120.0, 95.0, 0.2, -0.001],
        [120.0, 160.0, 70.0, 0.0, 0.0],
    ],
}
"""A COYPU-style vehicle certified for the 150 mm ceiling: it runs the I100, I130 and I150 tiers."""

VEHICLE_B = {
    "name": "Gate Vehicle B",
    "rotMassFactor": 1.05,
    "massTonnes": 60.0,
    "lengthM": 50.0,
    "maxSpeedKmh": 120.0,
    "brakeDecelMs2": 0.6,
    "maxCantDeficiencyMm": 130.0,
    "resCoefficients": [1.2, 0.005, 0.0004],
    "tracBands": [[0.0, 40.0, 60.0, 0.0, 0.0], [40.0, 120.0, 50.0, 0.0, 0.0]],
}
"""A COYPU-style vehicle certified for the 130 mm ceiling: it runs the I100 and I130 tiers only."""

COYPU_STYLE_VEHICLES = (VEHICLE_A, VEHICLE_B)
SYNTHETIC_STOPS = [[0.5, 30.0, "Stop A"], [1.1, 45.0, "Stop B"]]

VEHICLE_C = {
    "name": "Gate Vehicle C",
    "rotMassFactor": 1.08,
    "massTonnes": 200.0,
    "lengthM": 110.0,
    "maxSpeedKmh": 160.0,
    "brakeDecelMs2": 0.8,
    "maxCantDeficiencyMm": 240.0,
    "resCoefficients": [2.0, 0.012, 0.0006],
    "tracBands": [
        [0.0, 60.0, 140.0, 0.0, 0.0],
        [60.0, 120.0, 100.0, 0.1, -0.0005],
        [120.0, 160.0, 80.0, 0.0, 0.0],
    ],
    "initialSpeedKmh": 50.0,
    "finalSpeedKmh": 30.0,
}
"""A vehicle certified for the 240 mm ceiling, so it runs the K tier too, with a non-zero start and end."""

VEHICLE_D = {
    "name": "Gate Vehicle D",
    "rotMassFactor": 1.05,
    "massTonnes": 60.0,
    "lengthM": 50.0,
    "maxSpeedKmh": 120.0,
    "brakeDecelMs2": 0.6,
    "maxCantDeficiencyMm": 80.0,
    "resCoefficients": [1.2, 0.005, 0.0004],
    "tracBands": [[0.0, 40.0, 60.0, 0.0, 0.0], [40.0, 120.0, 50.0, 0.0, 0.0]],
    "speedLimitPlot": ["unlimited"],
}
"""A vehicle certified for 80 mm that keeps its own unlimited profile, so no tier gates it."""


def coypu_style_rows(raw: dict) -> CoypuVehicleRows:
    """A vehicle dict as COYPU's `CatalogVehicle` holds it, as the engine rows Builder hands the adapter."""
    name = raw["name"]
    return CoypuVehicleRows(
        name=name,
        train_param=(name, float(raw["rotMassFactor"]), float(raw["massTonnes"]), float(raw["lengthM"])),
        train_res=(name, *[float(v) for v in raw["resCoefficients"]]),
        train_trac=tuple((name, *[float(v) for v in band]) for band in raw["tracBands"]),
        max_speed_kmh=float(raw["maxSpeedKmh"]),
        brake_decel_ms2=float(raw["brakeDecelMs2"]),
        max_cant_deficiency_mm=float(raw["maxCantDeficiencyMm"]),
        initial_speed_kmh=float(raw.get("initialSpeedKmh", 0.0)),
        final_speed_kmh=float(raw.get("finalSpeedKmh", 0.0)),
        speed_limit_plot=tuple(raw["speedLimitPlot"]) if "speedLimitPlot" in raw else None,
    )


def kralupy_original_text() -> bytes:
    """The Kralupy alignment as the file COYPU exported it."""
    return (KRALUPY_DIR / "kralupy_neratovice_092.xml").read_bytes()


def kralupy_builder_text() -> bytes:
    """The Kralupy alignment read by Builder and written again by Builder's LandXML writer."""
    raws = read_landxml(KRALUPY_DIR / "kralupy_neratovice_092.xml")
    [alignment] = [to_alignment(raw, KROVAK).alignment for raw in raws]
    return write_landxml([alignment], KROVAK)


def kralupy_stops() -> list[list]:
    """The Kralupy stop rows from the `.coypu` archive, as `[km, dwell_s, name]`."""
    project = read_coypu(KRALUPY_DIR / "kralupy_neratovice_092.coypu")
    return [list(row) for row in project.train_stop_rows()]


_CSV_HEADER = "Section,Col1,Col2,Col3,Col4,Col5,Col6"
_CSV_PARAM = "Param,{name},1.07,62.5,48.5"
_CSV_RES = "Res,{name},1.2,0.005,0.0004"
_CSV_TRAC = ("Trac,{name},0,40,60,0.0,0.0", "Trac,{name},40,130,50,0.0,0.0")
_CSV_META = (
    "Meta,vehicleName,{name}",
    "Meta,maxSpeedKmh,130",
    "Meta,brakeDecelMs2,0.6",
    "Meta,lengthM,48.5",
    "Meta,massTonnes,62.5",
    "Meta,rotMassFactor,1.07",
    "Meta,maxCantDeficiencyMm,130",
)


def vehicle_csv_texts() -> dict[str, bytes]:
    """Synthetic extended vehicle CSVs, by file name, each complete or with one thing left out or spoilt.

    They exercise the reader's fallbacks as COYPU's `parseCatalogFile` takes them. Each file is written as its
    own bytes, so COYPU and Builder read the same file; the cp1250 one is encoded in cp1250, with no
    declaration.
    """

    def document(meta: tuple[str, ...], param: str | None, res: str | None, name: str) -> str:
        lines = [_CSV_HEADER, *[line.format(name=name) for line in meta]]
        if param is not None:
            lines.append(param.format(name=name))
        if res is not None:
            lines.append(res.format(name=name))
        lines.extend(line.format(name=name) for line in _CSV_TRAC)
        return "\n".join(lines) + "\n"

    def without(prefix: str) -> tuple[str, ...]:
        return tuple(line for line in _CSV_META if not line.startswith(prefix))

    texts = {
        "gate_full.csv": document(_CSV_META, _CSV_PARAM, _CSV_RES, "Gate CSV Full"),
        "gate_param_length.csv": document(without("Meta,lengthM"), _CSV_PARAM, _CSV_RES, "Gate Param Length"),
        "gate_no_res.csv": document(_CSV_META, _CSV_PARAM, None, "Gate CSV No Res"),
        "gate_no_max_speed.csv": document(without("Meta,maxSpeedKmh"), _CSV_PARAM, _CSV_RES, "Gate No Speed"),
        "gate_no_brake.csv": document(without("Meta,brakeDecelMs2"), _CSV_PARAM, _CSV_RES, "Gate No Brake"),
        "gate_bad_number.csv": document(
            without("Meta,massTonnes"), "Param,{name},1.07,heavy,48.5", _CSV_RES, "Gate Bad Number"
        ),
        "gate_no_meta_name.csv": document(
            without("Meta,vehicleName"), _CSV_PARAM, _CSV_RES, "Gate Param Name"
        ),
        "gate_stem_name.csv": document(without("Meta,vehicleName"), None, None, "Gate Stem"),
    }
    encoded = {name: text.encode("utf-8") for name, text in texts.items()}
    encoded["gate_cp1250.csv"] = document(_CSV_META, _CSV_PARAM, _CSV_RES, "Žďár Gate").encode("cp1250")
    return encoded
