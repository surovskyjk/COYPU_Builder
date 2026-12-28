"""What an export leaves out, as issues the client lists (T-291, F315): a keyed message, how many entities it
holds for, and those entities by kind, id and name, so that a click selects one.

An export adds each entity it leaves out where it leaves it out. Two of one key with the same arguments are
one issue. An entity counts once however many of its parts are left out, and an issue names at most
`MAX_OBJECTS` of them. The issues keep the order in which each first came up."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final

from coypu_document import (
    cable_rows,
    drainage_rows,
    junction_rows,
    label_rows,
    migrations,
    placement_rows,
    structure_rows,
)
from coypu_document.design_tables import DesignRow
from coypu_kernel.messages import keyed
from coypu_protocol.spec import ExportIssueDTO, ExportObjectDTO
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES
from coypu_server.session import ProjectState

MAX_OBJECTS: Final = 100


def entity_name(project: ProjectState, row: DesignRow) -> str:
    """The name the app shows for a design row, or "" for a kind that has none."""
    if row.kind == migrations.ALIGNMENT_DESIGN_KIND:
        entry = project.design_entry(row.id)
        return "" if entry is None else entry.design.name
    if row.kind == placement_rows.OBJECT_KIND:
        record = placement_rows.object_of(row.data)
        return record.name or record.text
    if row.kind == placement_rows.GENERATOR_KIND:
        return placement_rows.generator_of(row.data).name
    if row.kind == structure_rows.STRUCTURE_KIND:
        return structure_rows.structure_of(row.data).name
    if row.kind == cable_rows.ROUTE_KIND:
        return cable_rows.route_of(row.data).name
    if row.kind == cable_rows.CABLE_KIND:
        return cable_rows.cable_of(row.data).cable.name
    if row.kind == drainage_rows.NODE_KIND:
        return drainage_rows.node_of(row.data).node.name
    if row.kind == drainage_rows.LINK_KIND:
        return drainage_rows.link_of(row.data).link.name
    if row.kind == label_rows.KIND:
        return label_rows.record_of(row.data).label.text
    if row.kind == junction_rows.JUNCTION_KIND:
        main = project.design_entry(junction_rows.junction_of(row.data).placement.main)
        return "" if main is None else main.design.name
    return ""


def objects_dto(project: ProjectState, ids: tuple[str, ...] | list[str]) -> tuple[ExportObjectDTO, ...]:
    """The first `MAX_OBJECTS` rows of `ids` as an issue names them; an id with no row is left out."""
    rows = [project.design[row_id] for row_id in ids if row_id in project.design][:MAX_OBJECTS]
    return tuple(ExportObjectDTO(kind=row.kind, id=row.id, name=_name_or_empty(project, row)) for row in rows)


def _name_or_empty(project: ProjectState, row: DesignRow) -> str:
    try:
        return entity_name(project, row)
    except ValueError:  # a damaged row, whose own commands refuse it: the export's report still names its id
        return ""


@dataclass
class _Issue:
    key: str
    message: str
    args: dict[str, Any]
    count: int = 0
    ids: dict[str, None] = field(default_factory=dict)


@dataclass
class IssueLog:
    """The issues of one export."""

    _issues: dict[tuple[str, str], _Issue] = field(default_factory=dict)

    def add(self, key: str, entity: str | None = None, count: int = 1, **args: Any) -> None:
        """`key` of the server's messages holds for `entity`, or for `count` things that have no id."""
        self._add(key, keyed(MESSAGES, key, **args).message, args, entity, count)

    def refused(self, exc: ProtocolError, entity: str | None = None) -> None:
        """`entity` is left out for the reason `exc` gives, with its own key where it has one."""
        self._add(exc.key, exc.message, exc.message_args, entity, 1)

    def _add(self, key: str, message: str, args: Mapping[str, Any], entity: str | None, count: int) -> None:
        issue = self._issues.setdefault((key, message), _Issue(key, message, dict(args)))
        if entity is None:
            issue.count += count
        elif entity not in issue.ids:
            issue.ids[entity] = None
            issue.count += 1

    def dtos(self, project: ProjectState) -> tuple[ExportIssueDTO, ...]:
        return tuple(
            ExportIssueDTO(
                key=issue.key,
                message=issue.message,
                args=issue.args,
                count=issue.count,
                objects=objects_dto(project, list(issue.ids)),
            )
            for issue in self._issues.values()
        )
