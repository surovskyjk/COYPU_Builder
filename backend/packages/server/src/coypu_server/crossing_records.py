"""The level crossings of the project as the checks read them (T-285): one record per generator of a layout
rule of the kind `crossing`, and the carriageway widths of the roads.

A whole crossing's protection is its generator's own, else its rule's (T-280). Any other crossing's is read
from the roles its generator places: a role named for a barrier makes it `barriers`, one named for a light or
a signal `lights`, and the rest have warning crosses alone. Its road's clear width is the generator's
parameter `road_width`, else the rule's own value.

A road's widths are those of its assigned sections only (`paved_widths.SECTION`): the mode's section and the
fixed width are drawing defaults, and no check holds a road to a default.
"""

from __future__ import annotations

from typing import Final

from coypu_design.checks.objects import BARRIERS, CROSSES, LIGHTS, CrossingRecord, WidthSpan
from coypu_design.systems.engine import RuleSpec
from coypu_design.systems.layout import PROTECTION_ROLES
from coypu_document.placement_rows import GeneratorRecord
from coypu_server import paved_widths
from coypu_server.errors import ProtocolError
from coypu_server.session import ProjectState

CROSSING: Final = "crossing"
ROAD_WIDTH: Final = "road_width"
_ROLES: Final = (("barrier", BARRIERS), ("light", LIGHTS), ("signal", LIGHTS))


def protection_of(roles: tuple[str, ...]) -> str:
    """How a crossing is protected, from the names of the roles it places."""
    for word, protection in _ROLES:
        if any(word in role for role in roles):
            return protection
    return CROSSES


def _records(project: ProjectState, generator_id: str, record: GeneratorRecord) -> tuple[CrossingRecord, ...]:
    """One record for each track of the crossing (T-304): it protects every one of them."""
    from coypu_server import rule_generators  # noqa: PLC0415  (a cycle through `commands`)

    spec = record.spec
    if not isinstance(spec, RuleSpec) or spec.road is None or not spec.tracks:
        return ()
    try:
        rule = rule_generators.rule_entry(project, record.ref).layout
    except ProtocolError:
        return ()
    if rule.kind != CROSSING:
        return ()
    width = dict(record.parameters).get(ROAD_WIDTH)
    if width is None:
        width = next((item.default for item in rule.parameters if item.name == ROAD_WIDTH), None)
    protection = spec.protection or rule.protection
    if protection:  # a whole crossing's rule names the parts of every protection it can take (T-280)
        roles = PROTECTION_ROLES[protection]
    else:
        roles = spec.roles or (*rule.places, *(role for role, _ref in spec.places))
    clear = None if width is None else float(width)
    return tuple(
        CrossingRecord(generator_id, rail, spec.road, protection_of(roles), clear)
        for rail in dict.fromkeys(track.design for track in spec.tracks)
    )


def crossing_records(project: ProjectState) -> tuple[CrossingRecord, ...]:
    """The crossings placed by rule, in the order of their generators' ids."""
    from coypu_server import rule_generators  # noqa: PLC0415  (a cycle through `commands`)

    return tuple(
        item
        for row, record in rule_generators._rule_generators(project)
        for item in _records(project, row.id, record)
    )


def road_widths(project: ProjectState, design_ids: tuple[str, ...]) -> dict[str, tuple[WidthSpan, ...]]:
    """The widths of each road of `design_ids` that has a section, by design."""
    found: dict[str, tuple[WidthSpan, ...]] = {}
    for design_id in design_ids:
        entry = project.design_entry(design_id)
        if entry is None or not entry.section_regions or not paved_widths.is_street(entry):
            continue
        found[design_id] = tuple(
            WidthSpan(span.station_from, span.station_to, span.width_m)
            for span in paved_widths.paved_spans(project, entry)
            if span.source == paved_widths.SECTION
        )
    return found
