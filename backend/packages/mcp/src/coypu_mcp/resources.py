"""The MCP server's resources (ADR 0028 §4, T-232 contract 4): what the project holds, read live on every
request, and the authoring guide.

A resource is one read method with fixed params, whose result is selected or, for the designs and the review
topics, completed by one more read per item. A resource whose data does not exist yet (no check run, no
quantities) answers one plain line that says so. Every text is redacted and cut at the tool results' limit.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from importlib import resources as package_files
from typing import Any, Final, Protocol

from mcp import types
from mcp.shared.exceptions import MCPError

from coypu_mcp import message_keys, tools
from coypu_mcp.link import REDACTOR, BackendError, Reply

RESOURCE_MIME: Final = "application/json"
RESOURCE_CUT_MIME: Final = "text/plain"  # a resource cut at the size limit is no longer JSON
LINE_MIME: Final = "text/plain"  # a resource whose data is missing: one line
GUIDE_MIME: Final = "text/markdown"
GUIDE_FILE: Final = "guide/authoring.md"
CLOSED_TOPIC_STATUSES: Final = frozenset({"resolved", "closed"})
"""The review statuses that end a topic (BCF statuses are text; the app offers Open, In progress, Resolved and
Closed). Any other status, compared without case, is open."""
QUANTITY_GROUPING: Final = ("wbs:1",)


class Requester(Protocol):
    async def request(self, method: str, params: dict[str, Any] | None = None) -> Reply: ...


@dataclass(frozen=True)
class Missing:
    """A resource's answer when its data does not exist yet: one keyed line."""

    key: str


def _whole(result: dict[str, Any]) -> Any:
    return result


def _alignments(result: dict[str, Any]) -> Any:
    return result.get("alignments", [])


Reader = Callable[[Requester, dict[str, Any]], Awaitable[Any]]


@dataclass(frozen=True)
class ResourceSpec:
    uri: str
    name: str
    description: str
    method: str | None  # the read method it is over; None for the authoring guide, which is package data
    select: Callable[[dict[str, Any]], Any] = _whole
    params: Mapping[str, Any] | None = None  # the method's params; None sends none
    # More reads after the method's: given the requester and the method's result, the content
    reader: Reader | None = None
    mime: str = RESOURCE_MIME


async def _designs(session: Requester, result: dict[str, Any]) -> Any:
    """Each design of `project.get` with its derived tracks, from one `design.get` per design: a derived track
    names its reference, so the references' lists are the inverse."""
    designs = [row for row in result.get("alignments", []) if row.get("design")]
    status: dict[str, str] = {}
    reference: dict[str, str | None] = {}
    for row in designs:
        detail = (await session.request("design.get", {"design_id": row["alignment_id"]})).result
        status[row["alignment_id"]] = detail.get("status", "")
        derived = detail.get("derived")
        reference[row["alignment_id"]] = derived.get("reference_id") if isinstance(derived, dict) else None
    return [
        {
            "id": row["alignment_id"],
            "name": row.get("name"),
            "mode": row.get("mode"),
            "status": status[row["alignment_id"]],
            "station_start": row.get("station_start"),
            "station_end": row.get("station_end"),
            "length": row.get("length"),
            "source_alignment_id": row.get("source_alignment_id"),
            "derived_from": reference[row["alignment_id"]],
            "derived_tracks": [child for child, parent in reference.items() if parent == row["alignment_id"]],
        }
        for row in designs
    ]


_ISSUE_FIELDS: Final = (
    "id",
    "severity",
    "check",
    "family",
    "message",
    "s_from",
    "s_to",
    "objects",
    "args",
    "rule",
    "source",
    "typical",
)


async def _issues(_session: Requester, result: dict[str, Any]) -> Any:
    """The open issues of the newest full check run: those not accepted. Their `args` pass as they come."""
    if result.get("revision") is None:
        return Missing("mcp.resource.no_check_run")
    issues = [
        {name: issue.get(name) for name in _ISSUE_FIELDS}
        for issue in result.get("issues", [])
        if not issue.get("accepted", False)
    ]
    return {
        "revision": result.get("revision"),
        "stale": result.get("stale"),
        "issues": issues,
        "not_checked": result.get("not_checked", []),
    }


async def _review_topics(session: Requester, result: dict[str, Any]) -> Any:
    """The open review topics, in `review.list`'s order, each with its components from one `review.get`."""
    topics = []
    for summary in result.get("topics", []):
        if str(summary.get("status", "")).casefold() in CLOSED_TOPIC_STATUSES:
            continue
        topic = (await session.request("review.get", {"id": summary["id"]})).result
        topics.append(
            {
                "id": summary["id"],
                "guid": summary.get("guid"),
                "title": summary.get("title"),
                "status": summary.get("status"),
                "priority": summary.get("priority"),
                "components": topic.get("components", []),
            }
        )
    return topics


async def _quantities(_session: Requester, result: dict[str, Any]) -> Any:
    """The newest quantities of the active variant by WBS level 1, with `stale`; the records are left out."""
    if result.get("history_position") is None:
        return Missing("mcp.resource.no_quantities")
    summary = {
        name: result.get(name)
        for name in ("variant_id", "history_position", "stale", "keys", "groups", "total", "count")
    }
    summary["not_measured_count"] = len(result.get("not_measured", []))
    return summary


RESOURCES: tuple[ResourceSpec, ...] = (
    ResourceSpec(
        "coypu://project",
        "project",
        "The open project: name, path, CRS, base point, alignments and whether it has unsaved changes.",
        "project.get",
    ),
    ResourceSpec(
        "coypu://alignments",
        "alignments",
        "The alignments of the open project, from project.get.",
        "project.get",
        _alignments,
    ),
    ResourceSpec(
        "coypu://sources",
        "sources",
        "The data sources of the open project, from source.list.",
        "source.list",
    ),
    ResourceSpec(
        "coypu://designs",
        "designs",
        "The designs of the open project: id, name, mode, status, station range, length, the track each "
        "derived track follows and the derived tracks of each.",
        "project.get",
        reader=_designs,
    ),
    ResourceSpec(
        "coypu://issues",
        "issues",
        "The open issues of the newest check run: id, severity, check, message, station range and arguments; "
        "one line when no check has run.",
        "checks.issues",
        reader=_issues,
    ),
    ResourceSpec(
        "coypu://review-topics",
        "review-topics",
        "The open review topics: GUID, title, status, priority and components.",
        "review.list",
        reader=_review_topics,
    ),
    ResourceSpec(
        "coypu://quantities",
        "quantities",
        "The newest quantities of the active variant grouped by WBS level 1, with `stale`; one line when "
        "none have been computed.",
        "quantities.get",
        params={"group_by": list(QUANTITY_GROUPING)},
        reader=_quantities,
    ),
    ResourceSpec(
        "coypu://guide/authoring",
        "authoring guide",
        "How to author a project through this server: the model, the workflow, positions, undo and writes.",
        None,
        mime=GUIDE_MIME,
    ),
)


def resource_named(uri: str) -> ResourceSpec | None:
    return next((spec for spec in RESOURCES if spec.uri == uri), None)


def guide_text() -> str:
    return package_files.files("coypu_mcp").joinpath(GUIDE_FILE).read_text(encoding="utf-8")


async def content_of(session: Requester, spec: ResourceSpec) -> tuple[str, str]:
    """The resource's text and its mime type, before redaction and the cut."""
    if spec.method is None:
        return guide_text(), spec.mime
    reply = await session.request(spec.method, dict(spec.params) if spec.params is not None else None)
    value = spec.select(reply.result) if spec.reader is None else await spec.reader(session, reply.result)
    if isinstance(value, Missing):
        return message_keys.text(value.key), LINE_MIME
    return json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False), spec.mime


async def read_resource(session: Requester, uri: str) -> types.ReadResourceResult:
    spec = resource_named(uri)
    if spec is None:
        raise MCPError(code=types.INVALID_PARAMS, message=message_keys.text("mcp.resource.unknown", uri=uri))
    try:
        payload, mime = await content_of(session, spec)
    except BackendError as exc:
        raise MCPError(code=types.INTERNAL_ERROR, message=exc.message) from None
    full = REDACTOR.apply(payload)
    text = tools.cut_text(full, None)
    if text != full:
        mime = RESOURCE_CUT_MIME
    content = types.TextResourceContents(uri=spec.uri, mime_type=mime, text=text)
    return types.ReadResourceResult(contents=[content])


def listing() -> list[types.Resource]:
    return [
        types.Resource(uri=spec.uri, name=spec.name, description=spec.description, mime_type=spec.mime)
        for spec in RESOURCES
    ]
