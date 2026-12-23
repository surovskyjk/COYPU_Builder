"""DXF survey as terrain (T-183 Part B, D18): survey points and breakline vertices, read as terrain points.

A survey is read from the model space's top-level entities. Its points are POINT entities and the insertion
points of INSERT and MINSERT entities. A block's height is its Z, or the value of the attribute named by the
`height_attribute` setting (in drawing units, scaled as the coordinates are). Its breaklines are 3D polylines
(a POLYLINE with the 3D flag, or a LWPOLYLINE with a non-zero elevation, whose elevation is its height),
densified to one metre so that they add vertices along their length.

Each point or breakline vertex becomes a `TerrainPoints` payload, and the terrain builder triangulates them
with the TIN builder the LAS reader uses (`kernel/terrain_surface.surface_for_source`, with its edge limit).
Breaklines are not enforced as constraints: they only add their vertices, and a warning says so. A survey with
fewer than three points is refused.
"""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path

import numpy as np

from coypu_io_gis.sources.registry import CrsTransform, ImportedObject
from coypu_io_gis.sources.runner import note
from coypu_io_gis.sources.warned import warned
from coypu_io_gis.vector.dxf import (
    CHECK_EVERY,
    MAX_POINTS,
    WHITE,
    Batch,
    Pending,
    digest,
    drawing_scale,
    inside_mask,
    load_drawing,
)
from coypu_io_gis.vector.placement import placed
from coypu_kernel.terrain import TerrainPoints
from coypu_model.sources import ImportSettings
from coypu_protocol.messages import MessageRef

BREAKLINE_STEP_M = 1.0  # a breakline is densified to this step, in metres
MIN_POINTS = 3  # a survey with fewer points cannot make a surface


def densify(points: np.ndarray, step: float) -> np.ndarray:
    """The polyline `points` (n, 3) with every segment cut into pieces of at most `step`, its vertices
    kept."""
    pieces: list[np.ndarray] = []
    for start, end in zip(points[:-1], points[1:], strict=True):
        length = float(np.linalg.norm(end - start))
        count = max(1, math.ceil(length / step))
        fractions = np.arange(count) / count
        pieces.append(start + np.outer(fractions, end - start))
    pieces.append(points[-1:])
    return np.vstack(pieces)


class SurveyCollector:
    """Keeps the survey's terrain points: the vertices inside the clip, one record per point and per
    breakline."""

    def __init__(self, polygon: object | None) -> None:
        self.polygon = polygon
        self.objects: list[ImportedObject] = []
        self.count = 0
        self.breaklines = 0

    def emit(self, pending: Pending, projected: np.ndarray) -> None:
        keep = projected[inside_mask(self.polygon, projected)]
        if not len(keep):
            return
        self.count += len(keep)
        if self.count > MAX_POINTS:
            raise ValueError(f"the survey has more than {MAX_POINTS:,} points after the clip")
        if pending.tag == "survey_line":
            self.breaklines += 1
        self.objects.append(
            ImportedObject(
                pending.key, _digest(pending, keep), TerrainPoints(np.ascontiguousarray(keep), None)
            )
        )


def _digest(pending: Pending, points: np.ndarray) -> str:
    return digest([pending.tag.encode(), pending.layer.encode("utf-8", "surrogatepass"), points.tobytes()])


class _Survey:
    def __init__(
        self, drawing, settings: ImportSettings, batch: Batch, token, messages: list[MessageRef]
    ) -> None:
        self.drawing = drawing
        self.batch = batch
        self.token = token
        self.messages = messages
        self.layers = None if settings.layers is None else frozenset(settings.layers)
        self.height_attribute = settings.height_attribute
        self.skipped: Counter[str] = Counter()
        self.missing_attribute: set[str] = set()

    def _layer(self, entity) -> str:
        return str(entity.dxf.get("layer", "0"))

    def _wanted(self, entity) -> bool:
        return self.layers is None or self._layer(entity) in self.layers

    def run(self, scale: float) -> None:
        from coypu_io_gis.jobs import check_deadline  # deferred (ADR 0012)

        for index, entity in enumerate(self.drawing.modelspace()):
            if index % CHECK_EVERY == 0:
                check_deadline(self.token)
            if not self._wanted(entity):
                continue
            kind = entity.dxftype()
            handle = str(entity.dxf.get("handle") or f"#{index}")
            if kind == "POINT":
                point = np.asarray([tuple(entity.dxf.location)], dtype=np.float64) * scale
                self._point(handle, entity, point)
            elif kind == "INSERT":
                self._insert(handle, entity, scale)
            elif kind == "POLYLINE" and entity.is_3d_polyline:
                self._breakline(handle, entity, scale, [tuple(v.dxf.location) for v in entity.vertices])
            elif kind == "LWPOLYLINE" and float(entity.dxf.get("elevation", 0.0)) != 0.0:
                xy = [(float(p[0]), float(p[1])) for p in entity.get_points(format="xy")]
                elevation = float(entity.dxf.get("elevation", 0.0))
                self._breakline(handle, entity, scale, [(x, y, elevation) for x, y in xy])
            else:
                self.skipped[kind] += 1

    def _point(self, key: str, entity, point: np.ndarray) -> None:
        self.batch.add(Pending(key, "survey_point", self._layer(entity), WHITE, point))

    def _insert(self, handle: str, entity, scale: float) -> None:
        elements = list(entity.multi_insert()) if entity.mcount > 1 else [entity]
        for number, element in enumerate(elements):
            key = handle if len(elements) == 1 else f"{handle}[{number}]"
            x, y, z = (float(v) for v in element.dxf.insert)
            height = self._block_height(element, entity, z, scale)
            point = np.array([[x * scale, y * scale, height]], dtype=np.float64)
            self._point(key, entity, point)

    def _block_height(self, element, entity, z: float, scale: float) -> float:
        attribute = self.height_attribute
        if attribute is None:
            return z * scale
        for attrib in element.attribs:
            if str(attrib.dxf.get("tag", "")) == attribute:
                try:
                    return float(str(attrib.dxf.get("text", "")).strip()) * scale
                except ValueError:
                    break
        name = str(entity.dxf.get("name", ""))
        if name not in self.missing_attribute:
            self.missing_attribute.add(name)
            self.messages.append(warned("survey.no_height_attribute", block=name, attribute=attribute))
        return z * scale

    def _breakline(self, key: str, entity, scale: float, vertices: list[tuple[float, float, float]]) -> None:
        if len(vertices) < 2:
            self.skipped["breakline"] += 1
            return
        local = np.array(vertices, dtype=np.float64) * scale
        self.batch.add(
            Pending(key, "survey_line", self._layer(entity), WHITE, densify(local, BREAKLINE_STEP_M))
        )


def read_survey(
    path: Path, settings: ImportSettings, transform: CrsTransform, clip_polygon: object | None
) -> list[ImportedObject]:
    """The survey of a DXF drawing as terrain objects, one per point, per block and per breakline."""
    from coypu_io_gis.jobs import default_token  # deferred (ADR 0012)

    token = default_token(Path(path).name)
    messages: list[MessageRef] = []
    name = Path(path).name
    drawing = load_drawing(path, messages, token)
    scale = drawing_scale(drawing, settings.drawing_unit_m, messages, name)
    collector = SurveyCollector(clip_polygon)
    survey = _Survey(
        drawing,
        settings,
        Batch(placed(transform, settings.placement), collector.emit, token),
        token,
        messages,
    )
    survey.run(scale)
    survey.batch.flush()
    if collector.count < MIN_POINTS:
        raise ValueError(
            f"the survey '{name}' has {collector.count} point(s) inside the import; a survey needs at least "
            f"{MIN_POINTS} to make a surface"
        )
    for message in messages:
        note(message)
    if collector.breaklines:
        note(warned("survey.breaklines", name=name, count=collector.breaklines))
    if survey.skipped:
        listed = ", ".join(f"{kind} ({count})" for kind, count in sorted(survey.skipped.items()))
        note(warned("survey.types_not_read", name=name, listed=listed))
    return collector.objects
