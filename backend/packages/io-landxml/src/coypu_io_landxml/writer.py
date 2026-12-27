"""LandXML 1.2 writer: the inverse of `reader.py` for every element type the domain has (T-169).

`write_landxml` writes what `read_landxml` and `to_alignment` read back: `Line`, `Curve` (arc), `Spiral`
(clothoid, Bloss or cubic parabola), the profile (`PVI`, `ParaCurve`, `CircCurve`) and the cant (`Cant`,
`CantStation`, with a Bloss ramp as `transitionType`). Every float is written as `repr`, the shortest text
that reads back to the same float. The reader rebuilds a curvature as sign / radius and a span as end minus
start; the writer writes the plain values and does not search for a neighbouring float, since no such search
ever changed an output (see `docs/data-contracts/landxml-dialects.md` for the measured round-trip figures).

Coordinates: LandXML order is northing then easting. A Křovák CRS is written as the positive engineering
values (X, Y) = (−N, −E) by default, or as the true EPSG:5514 values (N, E) with `krovak_tokens="negative"`.
The reader takes the positive form back only when every token of an element is positive, so an element the
reader would misread raises `ValueError` instead of being written.

A LandXML `Spiral` carries one `rot`, so a clothoid that changes curvature sign is written as two clothoids
split at its zero-curvature point (the element count then grows by one). A Bloss or a spiral whose PI the
reader cannot place ahead of its Start raises `ValueError` naming the element.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from coypu_io_landxml.dialects import GENERIC, detect_dialect
from coypu_io_landxml.reader import StationEquation
from coypu_kernel import __version__
from coypu_kernel.crs import ProjectCRS
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.bloss import BlossCurve
from coypu_kernel.geometry.cant import CantProfile, RampShape, RotationPivot
from coypu_kernel.geometry.clothoid import Clothoid
from coypu_kernel.geometry.cubic_parabola import CubicParabola
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment

LANDXML_NAMESPACE = "http://www.landxml.org/schema/LandXML-1.2"
APPLICATION_NAME = "COYPU Builder"
KROVAK_TOKEN_MODES = ("positive", "negative")
ROTATION_POINT_LOW_RAIL = "insideRail"
ROTATION_POINT_CENTRELINE = "centerline"
DEFAULT_GAUGE_MM = 1435.0
DEFAULT_SUPERELEVATION_BASE_MM = 1500.0
"""The values the reader assumes when a file has no `Cant` element."""
PARALLEL_TANGENTS = 1e-12
"""|sin| of the angle between two tangents below which the PI is taken as the midpoint of the chord."""
Segment = BlossCurve | CircularArc | Clothoid | CubicParabola | Line


class _Node:
    """A minimal XML element, rendered by `_render` with two-space indentation."""

    __slots__ = ("attrs", "children", "tag", "text")

    def __init__(self, tag: str, attrs: dict[str, str] | None = None, text: str | None = None) -> None:
        self.tag = tag
        self.attrs = attrs or {}
        self.text = text
        self.children: list[_Node] = []

    def add(self, tag: str, attrs: dict[str, str] | None = None, text: str | None = None) -> _Node:
        node = _Node(tag, attrs, text)
        self.children.append(node)
        return node


def _render(node: _Node, depth: int, lines: list[str]) -> None:
    from xml.sax.saxutils import escape  # deferred: this stdlib module imports urllib.request (start-up cost)

    pad = "  " * depth
    attrs = "".join(f' {key}="{escape(value, {chr(34): "&quot;"})}"' for key, value in node.attrs.items())
    if not node.children and node.text is None:
        lines.append(f"{pad}<{node.tag}{attrs}/>")
    elif not node.children:
        lines.append(f"{pad}<{node.tag}{attrs}>{escape(node.text or '')}</{node.tag}>")
    else:
        lines.append(f"{pad}<{node.tag}{attrs}>")
        for child in node.children:
            _render(child, depth + 1, lines)
        lines.append(f"{pad}</{node.tag}>")


def _finite(value: float, where: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{where} is not finite ({number}); LandXML cannot carry it")
    return number


def _num(value: float, where: str) -> str:
    return repr(_finite(value, where))


_ILLEGAL_NAME_CHARACTER = re.compile("[\x00-\x1f\ud800-\udfff￾￿]")


def _name_text(name: str, where: str) -> str:
    """A name as written. XML 1.0 cannot carry a control character, and a tab or newline in an attribute
    reads back as a space, so any such character is refused rather than changed."""
    if _ILLEGAL_NAME_CHARACTER.search(name):
        raise ValueError(
            f"{where} has a control character (tab, newline or another code below 0x20), which LandXML "
            "cannot carry unchanged; rename it"
        )
    return name


def _check_application(name: str) -> None:
    """The reader keys its dialect on the application name, so a name it would read as COYPU, COYPU Feeder or
    rail CAD would change how the file is read back."""
    if detect_dialect(name) is not GENERIC:
        raise ValueError(
            f"application name {name!r} is one the reader reads as a known dialect; use the name of your tool"
        )


@dataclass(frozen=True)
class _Convention:
    krovak: bool
    positive: bool

    def tokens(self, east: float, north: float) -> tuple[float, float]:
        """(t1, t2): the northing and easting values, in LandXML order."""
        if self.krovak and self.positive:
            return -north, -east
        return north, east


def landxml_warnings(alignments: Sequence[Alignment], *, krovak_tokens: str = "positive") -> tuple[str, ...]:
    """What COYPU will not read as written, one line per reason (T-169, F99 and F100). COYPU reads every
    `Spiral` as a clothoid, so each Bloss and cubic-parabola transition of the file is one of them; the reason
    is given once per file. COYPU reads only the positive Křovák tokens, so a file that asks for negative ones
    is warned once as well."""
    if krovak_tokens not in KROVAK_TOKEN_MODES:
        raise ValueError(f"krovak_tokens must be 'positive' or 'negative', not {krovak_tokens!r}")
    warnings: list[str] = []
    non_clothoid = sum(
        1
        for alignment in alignments
        for segment in alignment.horizontal.segments
        if isinstance(segment, BlossCurve | CubicParabola)
    )
    if non_clothoid:
        warnings.append(
            f"COYPU reads the {non_clothoid} Bloss and cubic-parabola transitions in this file as clothoids, "
            "up to about 2 m off"
        )
    if krovak_tokens == "negative":
        warnings.append(
            "COYPU reads only positive Křovák tokens; this file writes negative ones, which COYPU does "
            "not read"
        )
    return tuple(warnings)


def write_landxml(
    alignments: Sequence[Alignment],
    crs: ProjectCRS,
    *,
    krovak_tokens: str = "positive",
    application: tuple[str, str] = (APPLICATION_NAME, __version__),
    station_equations: Sequence[Sequence[StationEquation]] = (),
    height_system: str | None = None,
) -> bytes:
    """LandXML 1.2 for the alignments, as UTF-8 with LF line endings. See the module docstring.

    `station_equations`, when given, holds the chainage breaks of each alignment, in the same order; each is
    written as a `StaEquation` after the alignment's `CoordGeom`. `height_system` names the system the heights
    are in, as the `verticalDatum` of the coordinate system (T-309)."""
    if krovak_tokens not in KROVAK_TOKEN_MODES:
        raise ValueError(f"krovak_tokens must be 'positive' or 'negative', not {krovak_tokens!r}")
    if station_equations and len(station_equations) != len(alignments):
        raise ValueError("station_equations must hold one list per alignment")
    _check_application(application[0])
    convention = _Convention(krovak=crs.is_krovak, positive=krovak_tokens == "positive")
    root = _Node("LandXML", {"xmlns": LANDXML_NAMESPACE, "version": "1.2"})
    root.add("Application", {"name": application[0], "version": application[1]})
    root.add("Units").add(
        "Metric", {"linearUnit": "meter", "areaUnit": "squareMeter", "volumeUnit": "cubicMeter"}
    )
    epsg = crs.epsg
    if epsg is not None:
        system = {"epsgCode": str(epsg), "desc": f"EPSG:{epsg}"}
    else:
        system = {"name": _name_text(crs.name, f"CRS {crs.name!r}")}
    if height_system is not None:
        system["verticalDatum"] = _name_text(height_system, "the height system")
    root.add("CoordinateSystem", system)
    alignments_node = root.add("Alignments", {"name": "alignments"})
    equations = station_equations or [()] * len(alignments)
    for alignment, breaks in zip(alignments, equations, strict=True):
        alignments_node.children.append(_alignment_node(alignment, convention, breaks))
    lines = ['<?xml version="1.0" encoding="UTF-8"?>']
    _render(root, 0, lines)
    return ("\n".join(lines) + "\n").encode("utf-8")


def _alignment_node(
    alignment: Alignment, convention: _Convention, breaks: Sequence[StationEquation] = ()
) -> _Node:
    name = _name_text(alignment.name, f"alignment {alignment.name!r}")
    s0, s1 = alignment.station_start, alignment.station_end
    node = _Node(
        "Alignment",
        {
            "name": name,
            "length": _num(s1 - s0, f"alignment {name!r} length"),
            "staStart": _num(s0, f"alignment {name!r} staStart"),
        },
    )
    coord_geom = node.add("CoordGeom")
    horizontal = alignment.horizontal
    for index, segment in enumerate(horizontal.segments):
        where = f"alignment {name!r} element {index}"
        station = float(horizontal.stations[index])
        coord_geom.children.extend(_segment_nodes(segment, station, where, convention))
    for equation in breaks:
        where = f"alignment {name!r} chainage break at {equation.station}"
        node.add(
            "StaEquation",
            {
                "staInternal": _num(equation.station, where),
                "staBack": _num(equation.back, where),
                "staAhead": _num(equation.ahead, where),
            },
        )
    profile = _profile_node(alignment)
    if profile is not None:
        node.children.append(profile)
    cant = _cant_node(alignment)
    if cant is not None:
        node.children.append(cant)
    return node


def _segment_nodes(segment: Segment, station: float, where: str, convention: _Convention) -> list[_Node]:
    """The LandXML elements of one domain segment. A clothoid whose curvature changes sign becomes two
    clothoids split at the zero-curvature point, because a LandXML `Spiral` carries one `rot`."""
    if segment.kind == "clothoid" and segment.curvature_start * segment.curvature_end < 0.0:
        first, second = _split_clothoid(segment)
        return [
            _spiral_node(first, _num(station, f"{where} staStart"), f"{where} (first part)", convention),
            _spiral_node(
                second,
                _num(station + first.length, f"{where} (second part) staStart"),
                f"{where} (second part)",
                convention,
            ),
        ]
    return [_segment_node(segment, _num(station, f"{where} staStart"), where, convention)]


def _split_clothoid(segment: Clothoid) -> tuple[Clothoid, Clothoid]:
    """The clothoid from curvature k0 to k1 (opposite signs) cut where its curvature is zero, as two clothoids
    that trace the same curve: k0 to 0, then 0 to k1."""
    k0, k1 = segment.curvature_start, segment.curvature_end
    s_zero = segment.length * k0 / (k0 - k1)
    mid = segment.point(s_zero)[0]
    heading = float(segment.heading(s_zero)[0])
    first = Clothoid(segment.start_x, segment.start_y, segment.heading_start, s_zero, k0, 0.0)
    second = Clothoid(float(mid[0]), float(mid[1]), heading, segment.length - s_zero, 0.0, k1)
    return first, second


def _segment_node(segment: Segment, station: str, where: str, convention: _Convention) -> _Node:
    if segment.kind == "line":
        where = f"{where} (Line)"
        node = _Node("Line", {"staStart": station, "length": _num(segment.length, f"{where} length")})
        _add_points(node, {"Start": segment.start, "End": segment.end}, convention, where)
        return node
    if segment.kind == "arc":
        where = f"{where} (Curve)"
        node = _Node(
            "Curve",
            {
                "rot": _rotation(segment.curvature),
                "radius": _num(segment.radius, f"{where} radius"),
                "length": _num(segment.length, f"{where} length"),
                "staStart": station,
                "crvType": "arc",
            },
        )
        pi, _ = _tangent_intersection(segment.start, segment.heading_start, segment.end, segment.heading_end)
        _add_points(
            node,
            {"Start": segment.start, "Center": segment.center, "End": segment.end, "PI": pi},
            convention,
            where,
        )
        return node
    if segment.kind in ("clothoid", "bloss", "cubic_parabola"):
        return _spiral_node(segment, station, where, convention)
    raise ValueError(f"{where} has a segment kind LandXML cannot carry: {segment.kind!r}")


def _spiral_node(segment: Segment, station: str, where: str, convention: _Convention) -> _Node:
    if segment.kind == "cubic_parabola":
        where = f"{where} (Spiral cubicParabola)"
        sign = float(segment.curvature_sign)
        finite = _num(segment.radius, f"{where} radius")
        radius_start, radius_end = (finite, "INF") if segment.is_exit else ("INF", finite)
        spi_type = "cubicParabola"
    else:
        spi_type = "clothoid" if segment.kind == "clothoid" else "bloss"
        where = f"{where} (Spiral {spi_type})"
        k_start, k_end = segment.curvature_start, segment.curvature_end
        if spi_type == "bloss" and k_start * k_end < 0.0:
            raise ValueError(
                f"{where} changes curvature sign, and a LandXML Spiral has one rot; a Bloss spiral cannot be "
                "split by this writer, so write the alignment with clothoid spirals or split it first"
            )
        sign = _rotation_sign(k_start, k_end, where)
        radius_start = _radius_text(k_start, sign, f"{where} start")
        radius_end = _radius_text(k_end, sign, f"{where} end")
    node = _Node(
        "Spiral",
        {
            "staStart": station,
            "rot": "ccw" if sign > 0 else "cw",
            "length": _num(segment.length, f"{where} length"),
            "radiusStart": radius_start,
            "radiusEnd": radius_end,
            "spiType": spi_type,
        },
    )
    pi = _spiral_pi(segment, where)
    _add_points(node, {"Start": segment.start, "PI": pi, "End": segment.end}, convention, where)
    return node


def _spiral_pi(segment: Segment, where: str) -> np.ndarray:
    """The PI of a spiral. The reader takes the spiral's heading from Start to PI, so the PI must lie ahead of
    Start on the start tangent; a turn of pi or more (parallel or reversed tangents) has no such PI."""
    pi, t = _tangent_intersection(segment.start, segment.heading_start, segment.end, segment.heading_end)
    if t is None or t <= 0.0:
        turn = segment.heading_end - segment.heading_start
        raise ValueError(
            f"{where} turns {turn:.3f} rad, so its PI does not lie ahead of its Start; the reader would read "
            "its heading backwards, so the element cannot be written"
        )
    return pi


def _rotation(curvature: float) -> str:
    return "ccw" if curvature > 0.0 else "cw"


def _rotation_sign(k_start: float, k_end: float, where: str) -> float:
    """The `rot` sign of a spiral: the sign of its end curvature, else of its start curvature. Each radius
    is written as sign / curvature, which the reader inverts; a curvature of the other sign gets a negative
    radius."""
    _finite(k_start, f"{where} start curvature")
    _finite(k_end, f"{where} end curvature")
    for curvature in (k_end, k_start):
        if curvature != 0.0:
            return math.copysign(1.0, curvature)
    return 1.0


def _radius_text(curvature: float, sign: float, where: str) -> str:
    """The radius the reader inverts to this curvature: sign / curvature, INF for a zero curvature."""
    k = _finite(curvature, where)
    if k == 0.0:
        return "INF"
    return _num(sign / k, f"{where} radius")


def _tangent_intersection(
    start: np.ndarray, heading_start: float, end: np.ndarray, heading_end: float
) -> tuple[np.ndarray, float | None]:
    """The point where the start tangent and the end tangent meet (the PI), and its distance t along the start
    tangent (None when the tangents are parallel). Parallel tangents, a straight or a full circle, have none:
    the PI is then placed on the start tangent at half the chord, and t is None."""
    start = np.asarray(start, dtype=np.float64)
    end = np.asarray(end, dtype=np.float64)
    d0 = np.array([math.cos(heading_start), math.sin(heading_start)])
    d1 = np.array([math.cos(heading_end), math.sin(heading_end)])
    cross = d0[0] * d1[1] - d0[1] * d1[0]
    chord = end - start
    if abs(cross) < PARALLEL_TANGENTS:
        return start + 0.5 * float(np.hypot(*chord)) * d0, None
    t = (chord[0] * d1[1] - chord[1] * d1[0]) / cross
    return start + t * d0, float(t)


def _add_points(node: _Node, points: dict[str, np.ndarray], convention: _Convention, where: str) -> None:
    """The point children of an element, as `Start`, `PI`, `Center`, `End` text. The Křovák sign rule of the
    reader applies to all points of one element together, so it is checked over all of them here."""
    tokens: dict[str, tuple[float, float]] = {}
    for name, point in points.items():
        t1, t2 = convention.tokens(float(point[0]), float(point[1]))
        tokens[name] = (_finite(t1, f"{where} {name}"), _finite(t2, f"{where} {name}"))
    if convention.krovak:
        all_positive = all(t > 0.0 for pair in tokens.values() for t in pair)
        if convention.positive and not all_positive:
            raise ValueError(
                f"{where} has a Krovak point with a non-positive token, which the reader would not negate; "
                "write krovak_tokens='negative'"
            )
        if not convention.positive and all_positive:
            raise ValueError(
                f"{where} has only positive Krovak tokens, which the reader would negate; "
                "the element cannot be written in the true EPSG:5514 values"
            )
    for name, (t1, t2) in tokens.items():
        node.add(name, text=f"{t1!r} {t2!r}")


def _profile_node(alignment: Alignment) -> _Node | None:
    """`Profile` with one `PVI` per VPI, and the vertical curve at a PVI as `ParaCurve` or `CircCurve`. None
    for the default profile (constant zero), which the reader rebuilds without any `Profile`."""
    vertical = alignment.vertical
    if _is_default_profile(alignment):
        return None
    name = alignment.name
    node = _Node("Profile")
    prof_align = node.add("ProfAlign", {"name": name})
    curves = _curves_by_pvi(vertical)
    pairs = zip(vertical.pvi_stations, vertical.pvi_elevations, strict=True)
    for index, (station, elevation) in enumerate(pairs):
        where = f"alignment {name!r} PVI {index}"
        text = f"{_num(station, f'{where} station')} {_num(elevation, f'{where} elevation')}"
        prof_align.add("PVI", text=text)
        curve = curves.get(index)
        if curve is None:
            continue
        if curve.kind == "parabolic":
            prof_align.add("ParaCurve", {"length": _num(curve.length, f"{where} curve length")}, text=text)
        elif curve.kind == "circular":
            attrs = {"length": _num(curve.length, f"{where} curve length")}
            if curve.radius is not None:
                attrs["radius"] = _num(curve.radius, f"{where} curve radius")
            prof_align.add("CircCurve", attrs, text=text)
        else:
            raise ValueError(f"alignment {name!r} PVI {index} has a vertical curve kind LandXML cannot carry")
    return node


def _curves_by_pvi(vertical: VerticalAlignment) -> dict[int, object]:
    """Each vertical curve keyed by the index of the PVI it sits on, matched as the domain matches them."""
    st = vertical.pvi_stations
    out: dict[int, object] = {}
    for curve in vertical.curves:
        index = int(np.argmin(np.abs(st - curve.station)))
        if abs(st[index] - curve.station) <= 1e-6:
            out.setdefault(index, curve)
    return out


def _is_default_profile(alignment: Alignment) -> bool:
    vertical = alignment.vertical
    return (
        len(vertical.pvi_stations) == 2
        and float(vertical.pvi_stations[0]) == alignment.station_start
        and float(vertical.pvi_stations[1]) == alignment.station_end
        and not np.any(vertical.pvi_elevations != 0.0)
        and not vertical.curves
    )


def _cant_node(alignment: Alignment) -> _Node | None:
    """`Cant` with one `CantStation` per cant station. None when the cant is zero with the reader's default
    gauge, base and pivot, because the reader rebuilds exactly that when no `Cant` is present."""
    cant = alignment.cant
    if _is_default_cant(cant):
        return None
    name = alignment.name
    where = f"alignment {name!r} cant"
    node = _Node(
        "Cant",
        {
            "name": name,
            "gauge": _metres_text(cant.gauge_mm, f"{where} gauge"),
            "superelevationBase": _metres_text(cant.superelevation_base_mm, f"{where} superelevationBase"),
            "rotationPoint": ROTATION_POINT_LOW_RAIL
            if cant.pivot is RotationPivot.LOW_RAIL
            else ROTATION_POINT_CENTRELINE,
        },
    )
    shapes = cant.ramp_shapes or ()
    last = len(cant.stations) - 1
    for index, (station, value) in enumerate(zip(cant.stations, cant.cant_mm, strict=True)):
        at = f"{where} station {index}"
        curvature = float(alignment.horizontal.curvature(np.array([_finite(station, at)]))[0])
        attrs = {
            "station": _num(station, at),
            "appliedCant": _num(value, at),
            "curvature": "ccw" if curvature >= 0.0 else "cw",
        }
        if index < last and index < len(shapes) and shapes[index] is RampShape.BLOSS:
            attrs["transitionType"] = "bloss"
        node.add("CantStation", attrs)
    return node


def _is_default_cant(cant: CantProfile) -> bool:
    return (
        not np.any(cant.cant_mm != 0.0)
        and cant.gauge_mm == DEFAULT_GAUGE_MM
        and cant.superelevation_base_mm == DEFAULT_SUPERELEVATION_BASE_MM
        and cant.pivot is RotationPivot.LOW_RAIL
    )


def _metres_text(mm: float, where: str) -> str:
    """A gauge or base in metres (the reader's unit for `gauge` and `superelevationBase` when below 10)."""
    return _num(_finite(mm, where) / 1000.0, where)
