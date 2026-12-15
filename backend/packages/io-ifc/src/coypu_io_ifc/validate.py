"""The offline validation of an IFC file (ADR 0024 §10, T-222 contract 8).

Layer 1 is ifcopenshell's validation of the schema: each error it logs is a `ifc.schema` finding. Layer 2 is
the structural rules of this package, in `STRUCTURAL_RULES`, a registry that later tasks extend with
`register_rule`: every product is contained or aggregated exactly once, every GlobalId is unique, every
property value has its template's type, and no custom property set uses a reserved prefix. Layer 3, the
alignment round trip, is T-223's. Nothing is downloaded: the schema is the one ifcopenshell ships."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from coypu_io_ifc import psets
from coypu_io_ifc.errors import refuse
from coypu_kernel.cancel import CancelToken

SCHEMA_LAYER: Final = 1
STRUCTURAL_LAYER: Final = 2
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

    The project is the root and is not counted.
    """
    count: Counter[int] = Counter()
    for relation in file.by_type("IfcRelContainedInSpatialStructure"):
        for element in relation.RelatedElements or ():
            count[element.id()] += 1
    for relation in file.by_type("IfcRelAggregates"):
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


def validate(path: Path, token: CancelToken | None = None) -> ValidationReport:
    """Validates the IFC file at `path` (absolute). Raises a keyed refusal when the path is not absolute, the
    file cannot be read, or ifcopenshell is not installed; otherwise returns every finding of both layers."""
    ifcopenshell = _ifcopenshell()
    if not path.is_absolute():
        raise refuse("ifc.path_not_absolute", path=str(path))
    token = token or CancelToken()
    token.check()
    try:
        file = ifcopenshell.open(str(path))
    except (OSError, RuntimeError) as exc:
        raise refuse("ifc.cannot_read", path=str(path), reason=str(exc)) from None
    token.check()
    findings = _schema_findings(ifcopenshell, file)
    for rule in STRUCTURAL_RULES:
        token.check()
        findings.extend(rule(file))
    counts = Counter(finding.key for finding in findings)
    return ValidationReport(tuple(findings), dict(sorted(counts.items())))
