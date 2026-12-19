"""The offline validation of an IFC file (ADR 0024 §10, T-222 contract 8).

Layer 1 is ifcopenshell's validation of the schema: each error it logs is a `ifc.schema` finding. Layer 2 is
the structural rules of this package, in `STRUCTURAL_RULES`, a registry that later tasks extend with
`register_rule`: every product is contained or aggregated exactly once, every GlobalId is unique, every
property value has its template's type, and no custom property set uses a reserved prefix. Layer 3 (T-223 B)
reads every alignment with the alignment reader: a refusal is one finding with the reader's key, and with the
expected kernel alignments every segment's type and parameters must match to 1e-9, else
`ifc.alignment_roundtrip`. Nothing is downloaded: the schema is the one ifcopenshell ships."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from coypu_io_ifc import alignment_export, alignment_import, psets
from coypu_io_ifc.errors import refuse
from coypu_kernel.cancel import CancelToken
from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.messages import MessageError

SCHEMA_LAYER: Final = 1
STRUCTURAL_LAYER: Final = 2
ALIGNMENT_LAYER: Final = 3
SIMPLE_VALUE_TYPES: Final = ("IfcLabel", "IfcText", "IfcReal", "IfcBoolean")
"""The types a free property value may take."""
_TEXT_TYPES: Final = ("IfcLabel", "IfcText")


@dataclass(frozen=True)
class Finding:
    """One finding: its layer, its key (ADR 0019), its named values, its English sentence, and the GlobalId of
    the object it concerns, when it concerns one."""

    layer: int
    key: str
    args: Mapping[str, Any]
    message: str
    global_id: str | None = None


@dataclass(frozen=True)
class ValidationReport:
    findings: tuple[Finding, ...] = ()
    counts: Mapping[str, int] = field(default_factory=dict)
    """The number of findings of each key."""


Rule = Callable[[Any], Iterable[Finding]]
STRUCTURAL_RULES: list[Rule] = []
"""The layer 2 rules, each `rule(file) -> findings`.

A rule is added by `register_rule`, never by editing the list.
"""


def register_rule(rule: Rule) -> Rule:
    """Adds a layer 2 rule to the registry. Returns the rule, so it can decorate a function."""
    STRUCTURAL_RULES.append(rule)
    return rule


def _ifcopenshell() -> Any:
    try:
        import ifcopenshell
        import ifcopenshell.util.pset  # noqa: F401 (loaded here so an extra's absence is one refusal)
        import ifcopenshell.validate  # noqa: F401
    except ImportError:
        raise refuse("ifc.unavailable") from None
    return ifcopenshell


def _name(entity: Any) -> str:
    return entity.Name or entity.is_a()


@register_rule
def contained_once(file: Any) -> Iterable[Finding]:
    """Every product is contained in a spatial structure or aggregated by one, exactly once.

    The project is the root and is not counted. An object nested in another (an alignment's layouts, a
    layout's segments and an alignment's referents, T-223) is counted by its `IfcRelNests`.
    """
    count: Counter[int] = Counter()
    for relation in file.by_type("IfcRelContainedInSpatialStructure"):
        for element in relation.RelatedElements or ():
            count[element.id()] += 1
    for relation in file.by_type("IfcRelAggregates"):
        for related in relation.RelatedObjects or ():
            count[related.id()] += 1
    for relation in file.by_type("IfcRelNests"):
        for related in relation.RelatedObjects or ():
            count[related.id()] += 1
    for product in file.by_type("IfcProduct"):
        if product.is_a("IfcProject"):
            continue
        times = count[product.id()]
        if times == 0:
            yield Finding(
                STRUCTURAL_LAYER,
                "ifc.not_contained",
                {"name": _name(product)},
                refuse("ifc.not_contained", name=_name(product)).message,
                product.GlobalId,
            )
        elif times > 1:
            message = refuse("ifc.contained_twice", name=_name(product), count=times).message
            yield Finding(
                STRUCTURAL_LAYER,
                "ifc.contained_twice",
                {"name": _name(product), "count": times},
                message,
                product.GlobalId,
            )


@register_rule
def unique_global_ids(file: Any) -> Iterable[Finding]:
    """No two objects share a GlobalId: one finding per GlobalId that more than one object holds."""
    seen: Counter[str] = Counter(root.GlobalId for root in file.by_type("IfcRoot") if root.GlobalId)
    for global_id, times in sorted(seen.items()):
        if times > 1:
            message = refuse("ifc.duplicate_global_id", global_id=global_id, count=times).message
            yield Finding(
                STRUCTURAL_LAYER,
                "ifc.duplicate_global_id",
                {"global_id": global_id, "count": times},
                message,
                global_id,
            )


def _expected(set_name: str, prop: str) -> tuple[str, ...]:
    kind = psets.TEMPLATE_TYPES.get(set_name, {}).get(prop)
    if kind == "text":
        return _TEXT_TYPES
    if kind == "number":
        return ("IfcReal",)
    return SIMPLE_VALUE_TYPES


@register_rule
def property_types(file: Any) -> Iterable[Finding]:
    """Every value of the property sets the export writes has its template's type (ADR 0024 §8 and §10)."""
    for pset_entity in file.by_type("IfcPropertySet"):
        set_name = pset_entity.Name or ""
        if not (set_name.startswith(psets.COYPU_PREFIX) or set_name in psets.TEMPLATE_TYPES):
            continue
        for single in pset_entity.HasProperties or ():
            value = single.NominalValue
            if value is None:
                continue
            actual = value.is_a()
            expected = _expected(set_name, single.Name or "")
            if actual not in expected:
                message = refuse(
                    "ifc.property_type",
                    set=set_name,
                    property=single.Name,
                    actual=actual,
                    expected=" or ".join(expected),
                ).message
                yield Finding(
                    STRUCTURAL_LAYER,
                    "ifc.property_type",
                    {"set": set_name, "property": single.Name, "actual": actual},
                    message,
                    pset_entity.GlobalId,
                )


@register_rule
def reserved_prefixes(file: Any) -> Iterable[Finding]:
    """No custom property set uses the reserved prefixes `Pset_` or `Qto_`; the standard sets of the 4.3
    templates and the one the export writes are allowed."""
    from ifcopenshell.util import pset as templates

    template = templates.get_template("IFC4X3_ADD2")
    for pset_entity in file.by_type("IfcPropertySet"):
        name = pset_entity.Name or ""
        if not name.startswith(psets.RESERVED_PREFIXES):
            continue
        if name in psets.STANDARD_SETS or template.get_by_name(name) is not None:
            continue
        message = refuse("ifc.reserved_prefix", set=name).message
        yield Finding(
            STRUCTURAL_LAYER,
            "ifc.reserved_prefix",
            {"set": name},
            message,
            pset_entity.GlobalId,
        )


ALIGNMENT_LENGTH_TOLERANCE_M: Final = 1e-6
"""The position tolerance of the alignment rules (ADR 0024 §10, T-223 contract 4)."""
ALIGNMENT_ANGLE_TOLERANCE_RAD: Final = 1e-9
"""The direction tolerance of the alignment rules."""
_LAYOUTS: Final = (
    ("IfcAlignmentHorizontal", "horizontal"),
    ("IfcAlignmentVertical", "vertical"),
    ("IfcAlignmentCant", "cant"),
)


def _nested_by_parent(file: Any) -> dict[int, list[Any]]:
    children: dict[int, list[Any]] = {}
    for relation in file.by_type("IfcRelNests"):
        children.setdefault(relation.RelatingObject.id(), []).extend(relation.RelatedObjects or ())
    return children


def _horizontal_of(parameters: Any) -> Any:
    x, y = parameters.StartPoint.Coordinates[0], parameters.StartPoint.Coordinates[1]
    return alignment_export.HorizontalSpec(
        parameters.PredefinedType,
        float(x),
        float(y),
        float(parameters.StartDirection),
        float(parameters.StartRadiusOfCurvature),
        float(parameters.EndRadiusOfCurvature),
        float(parameters.SegmentLength),
    )


def _vertical_of(parameters: Any) -> Any:
    return alignment_export.VerticalSpec(
        parameters.PredefinedType,
        float(parameters.StartDistAlong),
        float(parameters.HorizontalLength),
        float(parameters.StartHeight),
        float(parameters.StartGradient),
        float(parameters.EndGradient),
    )


def _angle_of(direction: Any) -> float:
    ratios = direction.DirectionRatios if direction is not None else (1.0, 0.0)
    return math.atan2(float(ratios[1]), float(ratios[0]))


def _segment_findings(
    alignment: Any, layout_name: str, layout_gid: str, segments: list[Any]
) -> Iterable[Finding]:
    parameters = [segment.DesignParameters for segment in segments]
    if not parameters:
        return
    final = parameters[-1]
    final_length = final.SegmentLength if layout_name == "horizontal" else final.HorizontalLength
    if abs(float(final_length)) > ALIGNMENT_LENGTH_TOLERANCE_M:
        message = refuse("ifc.alignment_final_segment", name=_name(alignment), layout=layout_name).message
        yield Finding(
            STRUCTURAL_LAYER,
            "ifc.alignment_final_segment",
            {"name": _name(alignment), "layout": layout_name},
            message,
            layout_gid,
        )
    for index in range(len(parameters) - 1):
        yield from _joint_findings(alignment, layout_name, segments, parameters, index)


def _joint_findings(
    alignment: Any, layout_name: str, segments: list[Any], parameters: list[Any], index: int
) -> Iterable[Finding]:
    gid = segments[index].GlobalId
    name = _name(alignment)
    if layout_name == "horizontal":
        current = _horizontal_of(parameters[index])
        following = _horizontal_of(parameters[index + 1])
        try:
            element = alignment_export.horizontal_element(current)
        except ValueError:  # a type the kernel does not build: layer 3 names it (T-223 B)
            return
        end = element.end
        gap = math.hypot(float(end[0]) - following.x, float(end[1]) - following.y)
        turn = float(_wrap(element.heading_end - following.direction))
        if gap > ALIGNMENT_LENGTH_TOLERANCE_M:
            yield _finding(
                "ifc.alignment_gap",
                {"name": name, "layout": layout_name, "index": index, "distance": gap},
                gid,
            )
        if abs(turn) > ALIGNMENT_ANGLE_TOLERANCE_RAD:
            yield _finding(
                "ifc.alignment_kink",
                {"name": name, "layout": layout_name, "index": index, "angle": abs(turn)},
                gid,
            )
        return
    if layout_name == "vertical":
        current = _vertical_of(parameters[index])
        following = _vertical_of(parameters[index + 1])
        height = alignment_export.vertical_end_height(current)
        gap = abs(height - following.height)
        kink = abs(current.end_gradient - following.start_gradient)
        if gap > ALIGNMENT_LENGTH_TOLERANCE_M:
            yield _finding(
                "ifc.alignment_gap",
                {"name": name, "layout": layout_name, "index": index, "distance": gap},
                gid,
            )
        if kink > ALIGNMENT_ANGLE_TOLERANCE_RAD:
            yield _finding(
                "ifc.alignment_kink",
                {"name": name, "layout": layout_name, "index": index, "angle": kink},
                gid,
            )


def _wrap(angle: float) -> float:
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def _finding(key: str, args: dict[str, Any], global_id: str) -> Finding:
    message = refuse(key, **args).message
    return Finding(STRUCTURAL_LAYER, key, args, message, global_id)


@register_rule
def alignment_structure(file: Any) -> Iterable[Finding]:
    """Each alignment's layouts end in a zero-length segment, and consecutive segments of each layout meet: an
    end point within 1e-6 m and a direction within 1e-9 rad (horizontal), a height within 1e-6 m and a
    gradient within 1e-9 (vertical and cant rails are not joined by a position)."""
    children = _nested_by_parent(file)
    for alignment in file.by_type("IfcAlignment"):
        for ifc_class, layout_name in _LAYOUTS:
            layout = next((c for c in children.get(alignment.id(), []) if c.is_a(ifc_class)), None)
            if layout is None:
                continue
            segments = [s for s in children.get(layout.id(), []) if s.is_a("IfcAlignmentSegment")]
            yield from _segment_findings(alignment, layout_name, layout.GlobalId, segments)


@register_rule
def alignment_geometry(file: Any) -> Iterable[Finding]:
    """Each horizontal segment starts where its curve segment does (1e-6 m and 1e-9 rad). The curve is the 2D
    composite of the alignment's `Curve2D` representation, with one curve segment per horizontal segment."""
    children = _nested_by_parent(file)
    for alignment in file.by_type("IfcAlignment"):
        layout = next((c for c in children.get(alignment.id(), []) if c.is_a("IfcAlignmentHorizontal")), None)
        if layout is None:
            continue
        composite = _composite_2d(alignment)
        segments = [s for s in children.get(layout.id(), []) if s.is_a("IfcAlignmentSegment")]
        curves = [] if composite is None else list(composite.Segments or ())
        for index, segment in enumerate(segments[: len(curves)]):
            spec = _horizontal_of(segment.DesignParameters)
            curve = curves[index]
            location = curve.Placement.Location.Coordinates
            offset = math.hypot(float(location[0]) - spec.x, float(location[1]) - spec.y)
            turn = abs(_wrap(_angle_of(curve.Placement.RefDirection) - spec.direction))
            name = _name(alignment)
            if offset > ALIGNMENT_LENGTH_TOLERANCE_M:
                yield _finding(
                    "ifc.alignment_geometry",
                    {"name": name, "index": index, "distance": offset},
                    segment.GlobalId,
                )
            elif turn > ALIGNMENT_ANGLE_TOLERANCE_RAD:
                yield _finding(
                    "ifc.alignment_geometry",
                    {"name": name, "index": index, "angle": turn},
                    segment.GlobalId,
                )


def _composite_2d(alignment: Any) -> Any:
    if alignment.Representation is None:
        return None
    for representation in alignment.Representation.Representations or ():
        if representation.RepresentationType == "Curve2D" and representation.Items:
            return representation.Items[0]
    return None


@register_rule
def alignment_references(file: Any) -> Iterable[Finding]:
    """Each alignment is aggregated by the project and referenced by a facility part (its track)."""
    aggregated: set[int] = set()
    for relation in file.by_type("IfcRelAggregates"):
        if relation.RelatingObject.is_a("IfcProject"):
            aggregated.update(related.id() for related in relation.RelatedObjects or ())
    referenced: set[int] = set()
    for relation in file.by_type("IfcRelReferencedInSpatialStructure"):
        referenced.update(related.id() for related in relation.RelatedElements or ())
    for alignment in file.by_type("IfcAlignment"):
        if alignment.id() not in aggregated:
            yield _finding(
                "ifc.alignment_unreferenced",
                {"name": _name(alignment), "what": "aggregated by the project"},
                alignment.GlobalId,
            )
        if alignment.id() not in referenced:
            yield _finding(
                "ifc.alignment_unreferenced",
                {"name": _name(alignment), "what": "referenced by a facility part"},
                alignment.GlobalId,
            )


# --- the work schedule (T-225 contract 5) ---------------------------------------------------


def _placed_ids(file: Any) -> set[int]:
    """The objects the spatial structure holds: the products contained in a structure or aggregated by one."""
    placed: set[int] = set()
    for relation in file.by_type("IfcRelContainedInSpatialStructure"):
        placed.update(element.id() for element in relation.RelatedElements or ())
    for relation in file.by_type("IfcRelAggregates"):
        placed.update(related.id() for related in relation.RelatedObjects or ())
    return placed


def _chain_of(tasks: list[Any], sequences: list[Any]) -> list[int]:
    """The ids of `tasks` in the order of their finish-to-start chain. Empty when the sequences do not form
    one
    chain through all of them."""
    ids = {task.id() for task in tasks}
    successor = {
        relation.RelatingProcess.id(): relation.RelatedProcess.id()
        for relation in sequences
        if relation.RelatingProcess.id() in ids and relation.RelatedProcess.id() in ids
    }
    followed = set(successor.values())
    starts = [task_id for task_id in ids if task_id not in followed]
    if len(starts) != 1:
        return []
    chain = [starts[0]]
    while chain[-1] in successor and successor[chain[-1]] not in chain:
        chain.append(successor[chain[-1]])
    return chain if len(chain) == len(ids) else []


@register_rule
def schedule_order(file: Any) -> Iterable[Finding]:
    """The stage tasks nested under a summary task are in the order of their finish-to-start chain (ADR 0024
    §8)."""
    sequences = list(file.by_type("IfcRelSequence"))
    for relation in file.by_type("IfcRelNests"):
        relating = relation.RelatingObject
        nested = list(relation.RelatedObjects or ())
        if not relating.is_a("IfcTask") or not nested or not all(task.is_a("IfcTask") for task in nested):
            continue
        if _chain_of(nested, sequences) != [task.id() for task in nested]:
            yield _finding("ifc.schedule_order", {"name": _name(relating)}, relating.GlobalId)


@register_rule
def task_dates(file: Any) -> Iterable[Finding]:
    """No task finishes before it starts (its `TaskTime`'s `ScheduleFinish` is not before `ScheduleStart`)."""
    for task in file.by_type("IfcTask"):
        time = task.TaskTime
        if time is None or not time.ScheduleStart or not time.ScheduleFinish:
            continue
        if datetime.fromisoformat(time.ScheduleFinish) < datetime.fromisoformat(time.ScheduleStart):
            yield _finding("ifc.task_dates", {"name": _name(task)}, task.GlobalId)


@register_rule
def task_foreign_element(file: Any) -> Iterable[Finding]:
    """Every product a task is assigned to, as an input (`IfcRelAssignsToProcess`) or as an output
    (`IfcRelAssignsToProduct`), is a product of the spatial structure of the file."""
    placed = _placed_ids(file)
    for relation in file.by_type("IfcRelAssignsToProcess"):
        task = relation.RelatingProcess
        for related in relation.RelatedObjects or ():
            if not (related.is_a("IfcProduct") and related.id() in placed):
                yield _finding(
                    "ifc.task_foreign_element",
                    {"name": _name(task), "global_id": related.GlobalId},
                    related.GlobalId,
                )
    for relation in file.by_type("IfcRelAssignsToProduct"):
        product = relation.RelatingProduct
        if not product.is_a("IfcProduct") or product.id() in placed:
            continue
        for task in relation.RelatedObjects or ():
            if task.is_a("IfcTask"):
                yield _finding(
                    "ifc.task_foreign_element",
                    {"name": _name(task), "global_id": product.GlobalId},
                    product.GlobalId,
                )


SUPERSEDED_BY_STRUCTURE = "Rule IfcRoot.UR1:"
"""The schema rule that a GlobalId is unique.

Layer 2's `unique_global_ids` reports the same defect by GlobalId, so the schema's statement of it is left
out: one defect gives one finding.
"""


def _schema_findings(ifcopenshell: Any, file: Any) -> list[Finding]:
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(file, logger)
    found = []
    for statement in logger.statements:
        message = str(statement["message"])
        if SUPERSEDED_BY_STRUCTURE in message:
            continue
        found.append(Finding(SCHEMA_LAYER, "ifc.schema", {"message": message}, message))
    return found


def _roundtrip(alignment: str, layout: str, index: int, global_id: str) -> Finding:
    message = refuse("ifc.alignment_roundtrip", alignment=alignment, layout=layout, index=index)
    return Finding(ALIGNMENT_LAYER, message.key, dict(message.message_args), message.message, global_id)


def alignment_findings(
    file: Any, expected: Mapping[str, Alignment] | None = None, token: CancelToken | None = None
) -> list[Finding]:
    """Layer 3: reads every alignment of the opened file. A refusal is one finding with the reader's key.
    With `expected` (GlobalId to kernel alignment), every segment's type and parameters must match to 1e-9,
    else one `ifc.alignment_roundtrip` finding per segment; an expected alignment the file lacks is one
    finding with the layout `alignment`."""
    try:
        read = alignment_import.alignments_of(file, token)
    except MessageError as exc:
        return [Finding(ALIGNMENT_LAYER, exc.key, dict(exc.message_args), exc.message)]
    if expected is None:
        return []
    found = []
    by_id = {item.global_id: item for item in read.alignments}
    for gid, alignment in sorted(expected.items()):
        imported = by_id.get(gid)
        if imported is None:
            found.append(_roundtrip(alignment.name, "alignment", 0, gid))
            continue
        for layout, index, _before, _after in alignment_import.spec_differences(
            imported.alignment, alignment, read.origin
        ):
            found.append(_roundtrip(imported.name, layout, index, gid))
    return found


def validate(
    path: Path, token: CancelToken | None = None, expected: Mapping[str, Alignment] | None = None
) -> ValidationReport:
    """Validates the IFC file at `path` (absolute). Raises a keyed refusal when the path is not absolute, the
    file cannot be read, or ifcopenshell is not installed; otherwise returns every finding of the three
    layers. `expected` maps a GlobalId to the kernel alignment the file must hold (layer 3)."""
    ifcopenshell = _ifcopenshell()
    if not path.is_absolute():
        raise refuse("ifc.path_not_absolute", path=str(path))
    token = token or CancelToken()
    token.check()
    try:
        file = ifcopenshell.open(str(path))
    except (OSError, RuntimeError, ifcopenshell.Error) as exc:  # a file it cannot parse is an `Error` (T-227)
        raise refuse("ifc.cannot_read", path=str(path), reason=str(exc)) from None
    token.check()
    findings = _schema_findings(ifcopenshell, file)
    for rule in STRUCTURAL_RULES:
        token.check()
        findings.extend(rule(file))
    token.check()
    findings.extend(alignment_findings(file, expected, token))
    counts = Counter(finding.key for finding in findings)
    return ValidationReport(tuple(findings), dict(sorted(counts.items())))
