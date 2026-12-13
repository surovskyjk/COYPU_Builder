"""The engine inputs of an alignment, read from LandXML the way COYPU's `ParseLandXML` reads it.

This is a port of the part of COYPU v0.4.0's `readfile.ReadFile.Read` and `ParseLandXML` (`readfile.py`) that
the shared engines read: the stations, the element kinds, the curvature and its sign, the cant and the
vertical. The port keeps COYPU's order of steps and its quirks, and the comment at each step names the COYPU
lines it follows. It drops the coordinates and the map sampling, which no engine reads.

Quirks kept on purpose, because the engines are discontinuous and a last-bit difference can move a speed by a
step:
- the bytes decode as UTF-8 with a byte order mark allowed, falling back to cp1250, and the text is parsed as
  text, so an XML declaration's encoding is ignored, as COYPU's `Read` does;
- a missing `staStart` takes the previous element's start (the running station);
- an element ends at the next element's start, or at its own length when that does not advance;
- the sign is -1 only for an exact `rot == "ccw"`, so `CCW` is +1;
- the curvature of an arc is 1/`radius` (and of a spiral 1/`radiusStart` and 1/`radiusEnd`), with `INF` or any
  value that cannot be inverted giving 0;
- the cant gets an end point at the alignment's end, appended with the last cant value;
- the cant table is stable-sorted by station, and an exact repeat of the previous sample is dropped;
- the cant takes the sign of the element it lies on, and the vertical takes only `PVI` and `CircCurve` texts.

Where COYPU raises, the port raises `EngineInputError` with a sentence saying what is wrong: a value that is
not a number, a missing alignment, a coordinate text that is absent, a spiral without a `PI`, a curve without
a `Center`, an alignment without any horizontal element.

Undefined inputs are a deliberate departure, and the rule is: COYPU accepts this, its result is undefined, the
port refuses. The inputs are a station, length, cant or radius that is not a finite number (`INF` is accepted
as the straight radius it means in LandXML); the element start stations, when one falls below the start before
it (equal starts, which the running-station quirk produces, stay accepted); and a horizontal span over 1,000
km. This is the architect's decision, a deliberate departure from COYPU, which accepts these inputs.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from typing import Any

import numpy as np

ENGINE_INPUT_KEYS = (
    "stationHorizontal",
    "geometryType",
    "curvature",
    "curvatureSign",
    "cant",
    "stationCant",
    "stationVertical",
    "slope",
)
"""The `dataStorage["LandXML"]` keys the shared engines read, as COYPU's `parsedXML` names them."""

MAX_SPAN_M = 1_000_000.0
"""The longest horizontal span the port accepts, in metres: 1,000 km."""

_ELEMENT_KINDS = ("Line", "Spiral", "Curve")
_INFINITE_RADIUS = "INF"
_LANDXML_ENCODING_FALLBACK = "cp1250"


class EngineInputError(ValueError):
    """The LandXML cannot supply the engine inputs. The message says what is wrong."""


def decode_coypu_text(data: bytes) -> str:
    """The text of a file's bytes, decoded as COYPU's `ReadFile.Read` decodes it: UTF-8 with a byte order mark
    allowed, falling back to cp1250. A declared encoding is not consulted, as COYPU does not consult it."""
    # readfile.py lines 41-57
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return data.decode(_LANDXML_ENCODING_FALLBACK)
        except UnicodeDecodeError as exc:
            raise EngineInputError(
                f"the LandXML bytes are neither UTF-8 nor cp1250, so COYPU cannot read them: {exc}"
            ) from exc


def _floats(values: Sequence[Any], what: str) -> np.ndarray:
    try:
        return np.array(values, dtype=float)
    except (TypeError, ValueError) as exc:
        raise EngineInputError(f"{what} is not a number: {exc}") from exc


def _require_finite(values: np.ndarray, what: str) -> None:
    bad = np.flatnonzero(~np.isfinite(values))
    if bad.size:
        raise EngineInputError(
            f"{what} is {values[bad[0]]!r}, not a finite number, so the engines have no defined result"
        )


def _check_radius(value: str | None, what: str, station_m: float) -> None:
    if value is None:
        raise EngineInputError(f"{what} at station {station_m:g} m is missing, so the element has no radius")
    if value == _INFINITE_RADIUS:
        return
    try:
        number = float(value)
    except ValueError as exc:
        raise EngineInputError(f"{what} {value!r} at station {station_m:g} m is not a number") from exc
    if not math.isfinite(number):
        raise EngineInputError(
            f"{what} {value!r} at station {station_m:g} m is not finite; write INF for a straight radius"
        )


def _inverse_radius(value: Any) -> Any:
    # COYPU wraps `1/float(radius)` in a bare except, so any failure, a zero radius included, gives 0
    try:
        return 1 / float(value)
    except Exception:
        return 0


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def _check_coordinate(child: ET.Element) -> None:
    # COYPU reads `child.text.strip().split()` for every Start, End, PI and Center it visits, and converts the
    # first two tokens to float later. A missing text fails at the strip; a non-number fails at the
    # conversion.
    if child.text is None:
        raise EngineInputError(
            f"the <{_local(child.tag)}> element of an alignment element has no coordinates"
        )
    tokens = child.text.strip().split()
    if len(tokens) >= 2:
        _floats(tokens[:2], f"the coordinates of <{_local(child.tag)}>")


def _check_coordinates(target: ET.Element) -> None:
    # The three coordinate loops of ParseLandXML (readfile.py lines 170-182, 191-208 and 217-235). They are
    # read for the map only, but COYPU converts their values to float arrays, so a bad value stops COYPU and
    # stops the port.
    for parent in target.iter():
        if parent.tag.endswith("Line"):
            for child in parent:
                if child.tag.endswith("Start") or child.tag.endswith("End"):
                    _check_coordinate(child)
        if parent.tag.endswith("Spiral"):
            for child in parent:
                if child.tag.endswith(("Start", "End", "PI")):
                    _check_coordinate(child)
        if _local(parent.tag) == "Curve":
            for child in parent:
                if child.tag.endswith(("Start", "End", "Center")):
                    _check_coordinate(child)


def _infer_elem_length(element: ET.Element) -> Any:
    # ParseLandXML._infer_elem_length (readfile.py lines 242-259): the `length` attribute, else the Start to
    # End chord
    try:
        return float(element.get("length"))
    except (TypeError, ValueError):
        pass
    sx = sy = ex = ey = None
    for child in element:
        text = (child.text or "").strip().split()
        if child.tag.endswith("Start") and len(text) >= 2:
            try:
                sx, sy = float(text[0]), float(text[1])
            except ValueError:
                pass
        elif child.tag.endswith("End") and len(text) >= 2:
            try:
                ex, ey = float(text[0]), float(text[1])
            except ValueError:
                pass
    if None not in (sx, sy, ex, ey):
        return np.sqrt((ex - sx) ** 2 + (ey - sy) ** 2)
    return 0.0


def _select_alignment(root: ET.Element, alignment_index: int) -> ET.Element:
    # readfile.py lines 98-106
    alignments = [element for element in root.iter() if element.tag.endswith("Alignment")]
    if not alignments:
        raise EngineInputError("the LandXML has no Alignment element, so there is no alignment to read")
    index = alignment_index if alignment_index < len(alignments) else 0
    try:
        return alignments[index]
    except IndexError as exc:
        raise EngineInputError(f"alignment index {alignment_index} is out of range") from exc


def _check_element_parts(element: ET.Element, station_m: float) -> None:
    # COYPU indexes the PI of a spiral and the Center of a curve; a missing one stops its parser with an
    # IndexError
    if element.tag.endswith("Spiral") and not any(child.tag.endswith("PI") for child in element):
        raise EngineInputError(
            f"the <Spiral> at station {station_m:g} m has no <PI>, so COYPU's parser stops on it"
        )
    if _local(element.tag) == "Curve" and not any(child.tag.endswith("Center") for child in element):
        raise EngineInputError(
            f"the <Curve> at station {station_m:g} m has no <Center>, so COYPU's parser stops on it"
        )


def parse(text: str | bytes, alignment_index: int = 0) -> dict[str, np.ndarray]:
    """The engine inputs of one alignment, as the keys COYPU's `ParseLandXML` gives `dataStorage["LandXML"]`.

    `text` is the LandXML document, as bytes (decoded the way COYPU's `Read` decodes a file) or as text. The
    arrays are bit-identical to COYPU's for any file that COYPU's parser accepts with a defined result, so the
    shared engines compute the same result from either. Inputs COYPU accepts with an undefined result are
    refused, as the module docstring says.
    """
    # readfile.py lines 92-96: an empty document is refused, the document is parsed by ElementTree
    if not text:
        raise EngineInputError("the LandXML text is empty, so there is no alignment to read")
    document = decode_coypu_text(text) if isinstance(text, bytes) else text
    try:
        root = ET.fromstring(document)
    except (ET.ParseError, LookupError, ValueError) as exc:
        raise EngineInputError(f"the LandXML text does not parse as XML: {exc}") from exc

    target = _select_alignment(root, alignment_index)

    # readfile.py lines 108-112: the alignment length and its start station
    length = _floats(
        [target.get("length", "0"), target.get("staStart", "0")], "the alignment length or staStart"
    )
    _require_finite(length, "the alignment length or staStart")

    # readfile.py lines 114-129: the cant stations and values, with the end point appended, or a synthesised
    # zero cant
    station_cant: list[Any] = []
    cant: list[Any] = []
    for element in target.iter():
        if element.tag.endswith("CantStation"):
            station_cant.append(element.get("station", "0"))
            cant.append(element.get("appliedCant", "0"))
    if cant:
        station_cant.append(length[0] + length[1])
        cant.append(cant[-1])
    else:
        station_cant = [length[1], length[0] + length[1]]
        cant = [0.0, 0.0]

    # readfile.py lines 131-162: the vertical, from the text of PVI and CircCurve only
    station_vertical: list[str] = []
    elevation: list[str] = []
    for element in target.iter():
        if element.tag.endswith("PVI") or element.tag.endswith("CircCurve"):
            vertical_data = element.text
            if vertical_data:
                parts = vertical_data.strip().split()
                if len(parts) >= 2:
                    station_vertical.append(parts[0])
                    elevation.append(parts[1])
    if len(station_vertical) >= 2:
        with np.errstate(divide="ignore", invalid="ignore"):
            delta_z = np.diff(_floats(elevation, "a vertical elevation"))
            delta_x = np.diff(_floats(station_vertical, "a vertical station"))
            slope = (delta_z / delta_x) * 1000
    else:
        slope = np.array([0.0])
        if not station_vertical:
            station_vertical = [str(length[1]), str(length[0] + length[1])]
            elevation = ["0", "0"]

    # readfile.py lines 170-235 and 191-208: the coordinate texts, checked where COYPU converts them
    _check_coordinates(target)

    # readfile.py lines 261-291: the horizontal elements in document order, each with its station start and
    # end
    elements: list[ET.Element] = []
    for element in target.iter():
        if _local(element.tag) in _ELEMENT_KINDS:
            elements.append(element)
    if not elements:
        raise EngineInputError(
            "the alignment has no Line, Spiral or Curve element, so the engines have no track to design"
        )

    # readfile.py lines 263-276: an element without a usable staStart takes the running station
    element_starts: list[Any] = []
    running_sta: Any = length[1]
    for element in elements:
        sta_text = element.get("staStart")
        try:
            sta = float(sta_text) if sta_text is not None else running_sta
        except ValueError:
            sta = running_sta
        element_starts.append(sta)
        running_sta = sta
    starts_m = _floats(element_starts, "an element staStart")
    _require_finite(starts_m, "an element staStart")
    _check_starts_do_not_decrease(starts_m)

    for element, sta in zip(elements, element_starts, strict=True):
        _check_element_parts(element, float(sta))

    station_horizontal: list[Any] = []
    for index, element in enumerate(elements):
        sta_start = element_starts[index]
        if index + 1 < len(elements):
            sta_end = element_starts[index + 1]
            if sta_end <= sta_start:
                sta_end = sta_start + _infer_elem_length(element)
        else:
            sta_end = length[0] + length[1]
        station_horizontal.append(sta_start)
        station_horizontal.append(sta_end)

    # readfile.py lines 334-380: the curvature and the sign per node, two nodes per element
    radius_values: list[Any] = []
    curvature: list[Any] = []
    curvature_sign: list[float] = []
    geometry_type: list[str] = []
    for element in elements:
        sign = 1.0
        if element.tag.endswith("Curve") or element.tag.endswith("Spiral"):
            if element.get("rot") == "ccw":
                sign = -1.0
        if element.tag.endswith("Line"):
            radius_values += ["INF", "INF"]
            geometry_type += ["Line", "Line"]
            curvature += [0, 0]
            curvature_sign += [sign, sign]
        elif element.tag.endswith("Spiral"):
            radius_values += [element.get("radiusStart"), element.get("radiusEnd")]
            geometry_type += ["Spiral", "Spiral"]
            curvature += [
                _inverse_radius(element.get("radiusStart")),
                _inverse_radius(element.get("radiusEnd")),
            ]
            curvature_sign += [sign, sign]
        elif element.tag.endswith("Curve"):
            radius_values += [element.get("radius"), element.get("radius")]
            geometry_type += ["Curve", "Curve"]
            curvature += [_inverse_radius(element.get("radius")), _inverse_radius(element.get("radius"))]
            curvature_sign += [sign, sign]

    # readfile.py lines 388-430: the spiral and curve attributes are converted to float arrays by COYPU too
    spirals = [element for element in elements if element.tag.endswith("Spiral")]
    curves = [element for element in elements if element.tag.endswith("Curve")]
    _floats([s.get("length") for s in spirals], "a spiral length")
    _floats([s.get("radiusStart") for s in spirals], "a spiral radiusStart")
    _floats([s.get("radiusEnd") for s in spirals], "a spiral radiusEnd")
    _floats([s.get("consant") for s in spirals], "a spiral consant")
    _floats([c.get("radius") for c in curves], "a curve radius")
    _floats(radius_values, "a radius")
    for element, sta in zip(elements, element_starts, strict=True):
        if element.tag.endswith("Spiral"):
            _check_radius(element.get("radiusStart"), "a spiral radiusStart", float(sta))
            _check_radius(element.get("radiusEnd"), "a spiral radiusEnd", float(sta))
        elif element.tag.endswith("Curve"):
            _check_radius(element.get("radius"), "a curve radius", float(sta))

    # readfile.py lines 432-447: the cant table in station order, the exact repeats dropped
    station_cant_m = _floats(station_cant, "a CantStation station")
    cant_values = _floats(cant, "a CantStation appliedCant")
    _require_finite(station_cant_m, "a CantStation station")
    _require_finite(cant_values, "a CantStation appliedCant")
    station_cant_km = station_cant_m / 1000
    if len(station_cant_km) > 1:
        order = np.argsort(station_cant_km, kind="stable")
        station_cant_km, cant_values = station_cant_km[order], cant_values[order]
        is_redundant = np.zeros(len(station_cant_km), dtype=bool)
        is_redundant[1:] = (station_cant_km[1:] == station_cant_km[:-1]) & (
            cant_values[1:] == cant_values[:-1]
        )
        station_cant_km, cant_values = station_cant_km[~is_redundant], cant_values[~is_redundant]

    # readfile.py lines 448-452: stations to km, the signs, and the signed curvature
    station_horizontal_m = _floats(station_horizontal, "a station")
    _require_finite(station_horizontal_m, "a horizontal station")
    _check_span(station_horizontal_m)
    station_horizontal_km = station_horizontal_m / 1000
    geometry_type_array = np.array(geometry_type)
    curvature_sign_array = _floats(curvature_sign, "a curvature sign")
    curvature_array = _floats(curvature, "a curvature") * curvature_sign_array

    # readfile.py lines 454-461: the cant takes the sign of the element it lies on
    if len(station_horizontal_km) > 0 and len(curvature_sign_array) > 0:
        starts = station_horizontal_km[::2]
        signs = curvature_sign_array[::2]
        indices = np.searchsorted(starts, station_cant_km, side="right") - 1
        indices = np.clip(indices, 0, len(signs) - 1)
        cant_signs = np.where(signs[indices] < 0, -1.0, 1.0)
        cant_values = np.abs(cant_values) * cant_signs

    # readfile.py lines 463-464 and 493: the vertical stations to km, and the slope in per mille
    station_vertical_km = _floats(station_vertical, "a vertical station") / 1000
    _floats(elevation, "a vertical elevation")
    slope_array = np.array(slope, dtype=float)

    return {
        "stationCant": station_cant_km,
        "cant": cant_values,
        "stationHorizontal": station_horizontal_km,
        "geometryType": geometry_type_array,
        "curvature": curvature_array,
        "curvatureSign": curvature_sign_array,
        "stationVertical": station_vertical_km,
        "slope": slope_array,
    }


def _check_starts_do_not_decrease(starts_m: np.ndarray) -> None:
    decreasing = np.flatnonzero(np.diff(starts_m) < 0)
    if decreasing.size:
        i = int(decreasing[0])
        raise EngineInputError(
            f"the element starts fall from {starts_m[i]:g} m to {starts_m[i + 1]:g} m, so the stations "
            "do not increase; COYPU's result for such an alignment is undefined"
        )


def _check_span(stations_m: np.ndarray) -> None:
    span = float(stations_m.max() - stations_m.min()) if stations_m.size else 0.0
    if span > MAX_SPAN_M:
        raise EngineInputError(
            f"the horizontal span is {span / 1000:g} km, more than the {MAX_SPAN_M / 1000:g} km the port "
            "accepts; "
            "COYPU's result for such an alignment is undefined"
        )
