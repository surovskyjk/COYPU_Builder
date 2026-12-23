"""Hand-built composed sheets for the drawing writers (T-219 A). The values are synthetic.

The plan is at project coordinates near E = -740 000, N = -1 045 000: made-up round values, not a real site.
It is rotated 23 degrees. The profile sits in a `local` region. The same model piece is shown by a 1:1000 plan
and a 1:200 plan, so the writers must place it once. Text is Czech in both faces, in all nine justifications.

The module is not a test: the tests import it as `drawing_fixtures`."""

from __future__ import annotations

import struct
import zlib
from collections.abc import Sequence
from dataclasses import replace
from functools import cache
from typing import Final

import numpy as np

from coypu_drafting.compose import digest_of
from coypu_drafting.definitions import DrawingDefinitions, DrawingStyle
from coypu_drafting.model import (
    JUSTIFY,
    Box,
    ComposedSheet,
    ComposedViewport,
    Fill,
    Image,
    ModelRegion,
    Path,
    Pen,
    Symbol,
    Text,
    ViewportFrame,
)
from coypu_drafting.regions import layout_regions
from coypu_io_drawings.catalogue import builtin_definitions

PLAN_E: Final = -740_000.0
PLAN_N: Final = -1_045_000.0
PLAN_ROTATION_DEG: Final = 23.0
CRS_BOUNDS: Final[Box] = (PLAN_E - 1_000.0, PLAN_N - 400.0, PLAN_E + 1_000.0, PLAN_N + 400.0)
CZECH: Final = "Příliš žluťoučký kůň úpěl ďábelské ódy"
CZECH_UPPER: Final = "ĚŠČŘŽÝÁÍÉŮÚĎŤŇÓ"
PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"


@cache
def definitions() -> DrawingDefinitions:
    """The built-in definitions, read once: a sheet needs them twice, and a read takes about a second."""
    return builtin_definitions()


def style() -> DrawingStyle:
    catalogue = definitions()
    return catalogue.style(catalogue.builtin["neutral"])


def png_bytes(width: int, height: int, rgb: tuple[int, int, int] = (200, 210, 220)) -> bytes:
    """A small synthetic PNG: one filter byte and `width` pixels per row, eight bits per channel."""
    rows = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        checksum = zlib.crc32(kind + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", checksum)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        PNG_SIGNATURE + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b"")
    )


def _bounds(items: Sequence[Path | Image]) -> Box | None:
    points: list[np.ndarray] = []
    for item in items:
        if isinstance(item, Path):
            points.append(item.points)
        else:
            points.append(np.array([[item.frame[0], item.frame[1]], [item.frame[2], item.frame[3]]]))
    if not points:
        return None
    stacked = np.concatenate(points)
    return (
        float(stacked[:, 0].min()),
        float(stacked[:, 1].min()),
        float(stacked[:, 0].max()),
        float(stacked[:, 1].max()),
    )


def _plan_frame(identifier: str, rect: tuple[float, float, float, float], scale_n: int) -> ViewportFrame:
    return ViewportFrame(
        viewport_id=identifier,
        kind="plan",
        rect=rect,
        scale_n=scale_n,
        vertical_n=None,
        model_origin=(PLAN_E, PLAN_N),
        rotation_rad=np.radians(PLAN_ROTATION_DEG),
        space="crs",
    )


def _profile_frame(identifier: str, rect: tuple[float, float, float, float]) -> ViewportFrame:
    return ViewportFrame(
        viewport_id=identifier,
        kind="profile",
        rect=rect,
        scale_n=1000,
        vertical_n=100,
        model_origin=(0.0, 0.0),
        rotation_rad=0.0,
        space="local",
    )


def _polyline(points: Sequence[tuple[float, float]], key: str, layer: str, **extra: object) -> Path:
    return Path(points=np.array(points, dtype=np.float64), closed=False, layer=layer, key=key, **extra)


def _piece(key: str = "piece:object") -> Path:
    """A synthetic object shown by both plan viewports of the fixture (a closed outline in CRS metres)."""
    centre = (PLAN_E + 120.0, PLAN_N + 40.0)
    outline = [
        (centre[0] - 15.0, centre[1] - 8.0),
        (centre[0] + 15.0, centre[1] - 8.0),
        (centre[0] + 15.0, centre[1] + 8.0),
        (centre[0] - 15.0, centre[1] + 8.0),
    ]
    return Path(points=np.array(outline), closed=True, layer="structure", key=key)


def _justified_texts(top: float) -> tuple[Text, ...]:
    texts: list[Text] = []
    for index, justify in enumerate(JUSTIFY):
        column, row = index % 3, index // 3
        anchor = (80.0 + column * 110.0, top - row * 22.0)
        texts.append(
            Text(
                text=f"{justify} {CZECH}",
                anchor=anchor,
                height_mm=3.5,
                rotation_rad=0.0,
                justify=justify,
                role="field",
                face="regular",
                layer="annotation",
                key=f"text:{justify}",
            )
        )
        texts.append(
            Text(
                text=CZECH_UPPER,
                anchor=(anchor[0], anchor[1] - 9.0),
                height_mm=2.5,
                rotation_rad=0.0,
                justify=justify,
                role="label",
                face="bold",
                layer="annotation",
                key=f"text-bold:{justify}",
            )
        )
    return tuple(texts)


def _frame_path(paper: tuple[float, float]) -> Path:
    width, height = paper
    rect = [(20.0, 10.0), (width - 10.0, 10.0), (width - 10.0, height - 10.0), (20.0, height - 10.0)]
    return Path(points=np.array(rect), closed=True, layer="frame")


def _composed(
    sheet_id: str,
    viewports: Sequence[ComposedViewport],
    paper_items: Sequence[Path | Text | Symbol | Image],
) -> ComposedSheet:
    catalogue = definitions()
    template = catalogue.template(catalogue.builtin["a1_landscape"])
    current = style()
    pens = tuple(current.pens[name] for name in sorted(current.pens))
    scaled = current.linetype_for("dashed", 0.25)
    held = {**current.linetypes, scaled.name: scaled}
    linetypes = tuple(held[name] for name in sorted(held))
    unsigned = ComposedSheet(
        sheet_id=sheet_id,
        paper=(template.paper.width_mm, template.paper.height_mm),
        layers=current.layers,
        pens=pens,
        linetypes=linetypes,
        paper_items=(_frame_path((template.paper.width_mm, template.paper.height_mm)), *paper_items),
        viewports=tuple(viewports),
        unplaced=(),
        issues=(),
        digest="",
    )
    return replace(unsigned, digest=digest_of(unsigned))


def _plan_viewport(
    identifier: str, rect: tuple[float, float, float, float], scale_n: int, items: Sequence[Path | Image]
) -> ComposedViewport:
    frame = _plan_frame(identifier, rect, scale_n)
    return ComposedViewport(frame=frame, model_items=tuple(items), model_bounds=_bounds(items))


def _ground_patch(current: DrawingStyle) -> Path:
    corners = [
        (PLAN_E - 200.0, PLAN_N - 120.0),
        (PLAN_E - 80.0, PLAN_N - 120.0),
        (PLAN_E - 60.0, PLAN_N - 40.0),
    ]
    corners.append((PLAN_E - 180.0, PLAN_N - 30.0))
    fill = Fill(kind="hatch", colour="#808080", hatch=current.hatches["ground"])
    return Path(points=np.array(corners), closed=True, layer="ground", fill=fill, key="ground:patch")


def _solid_block() -> Path:
    corners = [
        (PLAN_E + 60.0, PLAN_N - 150.0),
        (PLAN_E + 140.0, PLAN_N - 150.0),
        (PLAN_E + 140.0, PLAN_N - 100.0),
    ]
    return Path(
        points=np.array(corners),
        closed=True,
        layer="structure",
        fill=Fill(kind="solid", colour="#c0c0c0"),
        key="structure:block",
    )


def _removed_track(current: DrawingStyle) -> Path:
    pen = Pen(
        name="removed",
        width_mm=0.25,
        colour="#c00000",
        linetype=current.linetype_for("dashed", 0.25),
    )
    return Path(
        points=np.array([(PLAN_E - 500.0, PLAN_N + 250.0), (PLAN_E + 500.0, PLAN_N + 150.0)]),
        closed=False,
        layer="track",
        pen=pen,
        status="to_be_removed",
        key="track:removed",
    )


def _base_map() -> Image:
    return Image(
        png=png_bytes(16, 12),
        frame=(PLAN_E - 600.0, PLAN_N - 350.0, PLAN_E + 600.0, PLAN_N + 350.0),
        layer="context",
    )


def _symbols_and_arrows() -> tuple[Symbol, ...]:
    return (
        Symbol(name="north_arrow", at=(700.0, 500.0), scale=1.0, rotation_rad=0.0, layer="annotation"),
        Symbol(
            name="km_post",
            at=(700.0, 470.0),
            scale=1.5,
            rotation_rad=float(np.radians(90.0)),
            layer="annotation",
        ),
        Symbol(name="signal", at=(730.0, 470.0), scale=1.0, rotation_rad=0.0, layer="annotation"),
    )


def plan_sheet() -> ComposedSheet:
    """Sheet 1: a 1:1000 plan with the piece, the dashed removed track, the hatch, the solid fill and the base
    map; Czech text in both faces and all nine justifications; three symbols."""
    current = style()
    track = _polyline([(PLAN_E - 500.0, PLAN_N), (PLAN_E + 500.0, PLAN_N + 300.0)], "track:axis", "track")
    items: list[Path | Image] = [
        _base_map(),
        track,
        _removed_track(current),
        _ground_patch(current),
        _solid_block(),
        _piece(),
    ]
    viewport = _plan_viewport("plan-1000", (40.0, 160.0, 400.0, 200.0), 1000, items)
    return _composed(
        "sheet-plan",
        [viewport],
        [*_justified_texts(top=150.0), *_symbols_and_arrows()],
    )


def detail_sheet() -> ComposedSheet:
    """Sheet 2: the same piece at 1:200. It shares the piece's key, so the DXF writes it once."""
    viewport = _plan_viewport("plan-200", (40.0, 160.0, 200.0, 120.0), 200, [_piece()])
    return _composed(
        "sheet-detail",
        [viewport],
        [
            Text(
                text="Detail 1:200 " + CZECH,
                anchor=(60.0, 140.0),
                height_mm=3.5,
                rotation_rad=0.0,
                justify="bl",
                role="field",
                face="regular",
                layer="annotation",
            )
        ],
    )


def profile_sheet() -> ComposedSheet:
    """Sheet 3: a profile in a `local` region, with the ground line and a grade line on the track layer."""
    ground = _polyline([(0.0, 100.0), (150.0, 101.5), (300.0, 100.5)], "profile:ground", "ground")
    grade = _polyline([(0.0, 100.8), (300.0, 100.2)], "profile:grade", "track")
    frame = _profile_frame("profile-1000", (40.0, 40.0, 300.0, 100.0))
    viewport = ComposedViewport(
        frame=frame, model_items=(ground, grade), model_bounds=_bounds([ground, grade])
    )
    return _composed("sheet-profile", [viewport], [Symbol("mast", (60.0, 200.0), 1.0, 0.0, "annotation")])


def sheets() -> tuple[ComposedSheet, ...]:
    """The three fixture sheets, in sheet order."""
    return (plan_sheet(), detail_sheet(), profile_sheet())


def regions(composed: Sequence[ComposedSheet]) -> tuple[ModelRegion, ...]:
    return layout_regions(composed, CRS_BOUNDS)


def budget_sheets(count: int = 20, vertices_per_sheet: int = 5_000) -> tuple[ComposedSheet, ...]:
    """`count` plan sheets with `vertices_per_sheet` model vertices each, for the time budget."""
    built: list[ComposedSheet] = []
    for index in range(count):
        angles = np.linspace(0.0, 2.0 * np.pi, vertices_per_sheet, endpoint=False)
        radius = 300.0 + index
        ring = np.column_stack([PLAN_E + radius * np.cos(angles), PLAN_N + radius * np.sin(angles)])
        path = Path(points=ring, closed=True, layer="track", key=f"budget:{index}")
        viewport = _plan_viewport(f"budget-{index}", (40.0, 160.0, 400.0, 200.0), 1000, [path])
        built.append(_composed(f"sheet-budget-{index}", [viewport], []))
    return tuple(built)
