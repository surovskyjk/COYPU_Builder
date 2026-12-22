"""The BCF 3.0 exchange of the review topics (T-229 B, ADR 0028 §5): `review.import_bcf` and the job
`review.export_bcf`.

**Cameras** are in the IFC export's engineering coordinates in the file and in world coordinates in the
document; `coypu_kernel.bcf_camera` converts them. A project without a base point uses (0, 0, 0).

**Components** are IFC GlobalIds in the file and entity ids in the document. An entity's GlobalId is
`coypu_io_ifc.guid.global_id` of its id, and an object's that of its `guid` (T-224 B contract 8), as the IFC
export writes them. On import a GlobalId is resolved with `entity_id_of` to an entity of the project or to the
object with that `guid`, then against every path the IFC export writes for an entity
(`ifc_elements.export_paths`: a design's part and pieces, a junction's rails and bearers, an assembly's parts,
a structure's parts and elements); one that resolves to none is kept in the topic's `unresolved_global_ids`.
A BCF topic has no components of its own, so on export a topic's components and its unresolved GlobalIds join
the selection of its first viewpoint, and on import a topic's components are the union of its viewpoints'
selections. A topic with components and no viewpoint writes no components.

**Check issues** (ADR 0021) become topics only on export. A topic's GUID is a UUID v5 of the issue id in
`ISSUE_NAMESPACE`, so a second export names the same topic. Its default viewpoint stands 50 m back along the
design from the start of the issue's station range and 20 m above it, and looks at the range's midpoint. On
import, a topic whose GUID is that of an issue of the newest check run takes the issue as its `related_issue`.

**Merge.** A topic whose GUID the project knows takes the archive's fields when the archive's `ModifiedDate`
(its `CreationDate` when it has none) is later than the topic's `modified`, and the comments and viewpoints
whose GUIDs it lacks. Any other topic is added with the origin `bcf`. The whole import is one command, so one
undo removes it; an import that changes nothing writes no history entry. The archive is read on a worker
thread before the command runs.

Imported text is cleaned rather than refused: a one-line field (title, type, status, priority, label, author,
assignee, date, stage) has each run of whitespace and control characters made one space; a description or a
comment keeps its line breaks and tabs and loses other control characters; each is cut to the limit the
commands use.
"""

from __future__ import annotations

import hashlib
import math
import re
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import msgspec

from coypu_design.alignment.alignment_design import Infeasible
from coypu_document import coypub
from coypu_document.recorder import ENTITY
from coypu_io_bcf import BcfArchive, BcfComment, BcfTopic, BcfViewpoint, read_bcf, write_bcf
from coypu_io_bcf import BcfCamera as FileCamera
from coypu_io_ifc.guid import entity_id_of, global_id
from coypu_kernel import bcf_camera
from coypu_kernel.cancel import CancelToken
from coypu_kernel.crs import BasePoint
from coypu_kernel.ids import new_id
from coypu_kernel.messages import MessageError, keyed
from coypu_model.review import Camera, Comment, ReviewTopic, Viewpoint
from coypu_protocol.messages_review import (
    ReviewExportBcfParams,
    ReviewExportBcfResult,
    ReviewImportBcfParams,
    ReviewImportBcfResult,
)
from coypu_protocol.spec import ErrorCode
from coypu_server import commands, handlers, ifc_elements
from coypu_server.check_view import message_of
from coypu_server.commands import CommandOutcome, command
from coypu_server.design_cache import evaluation_of
from coypu_server.errors import ProtocolError
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.review_commands import (
    LABELS_MAX,
    NAME_MAX,
    PNG_SIGNATURE,
    SNAPSHOT_MAX_BYTES,
    TEXT_MAX,
    TITLE_MAX,
    UNKNOWN_AUTHOR,
    WORD_MAX,
)
from coypu_server.rule_checks import CachedRun
from coypu_server.session import ProjectState, Session, current_job, report_progress

HandlerResult = tuple[dict[str, Any], dict[str, Any]]

ISSUE_NAMESPACE: Final = uuid.UUID("a2c541c6-c411-4743-b9a2-41c4fb7a9cc2")
"""The namespace of an issue topic's GUID, `uuid5(ISSUE_NAMESPACE, issue id)`. Fixed: changing it would give
every exported issue a new topic."""
ISSUE_TOPIC_TYPE: Final = "Issue"
ISSUE_STATUS: Final = "Open"
ISSUE_PRIORITY: Final = {"error": "High", "warning": "Normal", "info": "Low"}
ISSUE_AUTHOR: Final = "COYPU Builder"
BACK_M: Final = 50.0
UP_M: Final = 20.0
FIELD_OF_VIEW_DEG: Final = 60.0
OUTPUT_SUFFIXES: Final = (".bcf", ".bcfzip")
PROGRESS_PHASE: Final = "topics"
_ONE_LINE = re.compile(r"[\s\x00-\x1f\x7f]+")
_MULTI_LINE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")  # every control character but tab and line feed


def _refuse(status: ErrorCode, key: str, /, **args: Any) -> ProtocolError:
    return refusal(status, keyed(MESSAGES, key, **args))


def _refusal_of_io(exc: MessageError) -> ProtocolError:
    return ProtocolError(ErrorCode.BAD_PARAMS, exc.message, key=exc.key, args=dict(exc.message_args))


def _base(project: ProjectState) -> BasePoint:
    return project.base_point or BasePoint(0.0, 0.0, 0.0)


def _uuid(text: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(text)
    except (ValueError, TypeError, AttributeError):
        return None


def issue_topic_guid(issue_id: str) -> str:
    """The BCF topic GUID of a check issue: the same for every export of the same issue."""
    return str(uuid.uuid5(ISSUE_NAMESPACE, issue_id))


def issue_viewpoint_guid(issue_id: str) -> str:
    return str(uuid.uuid5(ISSUE_NAMESPACE, f"{issue_id}/viewpoint"))


def component_global_id(entity_id: str, guids: Mapping[uuid.UUID, str] | None = None) -> str:
    """The IFC GlobalId of an entity, as the IFC export writes it (ADR 0024 §4): an object's is its `guid`'s,
    found in `guids` (`ifc_elements.object_guids`), and any other entity's its id's."""
    key = _uuid(entity_id)
    guid = None if key is None or guids is None else guids.get(key)
    return global_id(entity_id if guid is None else guid)


# --- cameras --------------------------------------------------------------------------------------------


def to_file_camera(camera: Camera, base: BasePoint) -> FileCamera:
    converted = bcf_camera.to_bcf(camera, base)
    return FileCamera(
        kind=converted.kind,
        position=converted.position,
        direction=converted.direction,
        up=converted.up,
        field_of_view=converted.field_of_view,
        view_to_world_scale=converted.view_to_world_scale,
    )


def from_file_camera(camera: FileCamera, base: BasePoint) -> Camera:
    converted = bcf_camera.from_bcf(camera, base)
    return Camera(
        kind=converted.kind,
        position=converted.position,
        direction=converted.direction,
        up=converted.up,
        field_of_view=converted.field_of_view,
        view_to_world_scale=converted.view_to_world_scale,
    )


def _normalised(x: float, y: float, z: float) -> tuple[float, float, float]:
    length = math.sqrt(x * x + y * y + z * z)
    return (x / length, y / length, z / length)


def issue_camera(alignment: Any, s_from: float | None, s_to: float | None) -> Camera:
    """The default viewpoint of an issue on `alignment`: 50 m back along the design from the start of its
    station range and 20 m above it, looking at the range's midpoint, with the up vector as near to the
    world's up as the view allows. A range missing its start is the whole design; one missing its end is the
    start alone. Both ends are held within the design."""
    start, end = float(alignment.station_start), float(alignment.station_end)
    if s_from is None:
        a, b = start, end
    else:
        a = float(s_from)
        b = a if s_to is None else float(s_to)
    a, b = (min(max(value, start), end) for value in (min(a, b), max(a, b)))
    middle = 0.5 * (a + b)
    stations = [a, middle]
    points = alignment.horizontal.point(stations)
    heights = alignment.vertical.elevation(stations)
    heading = float(alignment.horizontal.heading([a])[0])
    position = (
        float(points[0][0]) - BACK_M * math.cos(heading),
        float(points[0][1]) - BACK_M * math.sin(heading),
        float(heights[0]) + UP_M,
    )
    target = (float(points[1][0]), float(points[1][1]), float(heights[1]))
    direction = _normalised(*(target[i] - position[i] for i in range(3)))
    dz = direction[2]
    up = _normalised(-dz * direction[0], -dz * direction[1], 1.0 - dz * direction[2])
    return Camera("perspective", position, direction, up, field_of_view=FIELD_OF_VIEW_DEG)


# --- export ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _IssuePlan:
    """What the export writes for one issue, read on the event loop."""

    issue_id: str
    title: str
    priority: str
    family: str
    description: str
    components: tuple[str, ...]  # GlobalIds
    camera: Camera | None


def _token() -> CancelToken:
    job = current_job()
    return job.token if job is not None else CancelToken()


def _check_target(raw: str, overwrite: bool) -> Path:
    path = handlers._checked_output_path(raw)
    if path.suffix.lower() not in OUTPUT_SUFFIXES:
        raise _refuse(ErrorCode.BAD_PARAMS, "review.bcf_suffix", path=str(path))
    if path.exists() and not overwrite:
        raise _refuse(ErrorCode.BAD_PARAMS, "review.bcf_overwrite_refused", path=str(path))
    return path


def _chosen_topics(project: ProjectState, ids: tuple[str, ...] | None) -> list[ReviewTopic]:
    if ids is None:
        return sorted(project.review_topics.values(), key=lambda topic: topic.id)
    chosen: dict[str, ReviewTopic] = {}
    for text in ids:
        parsed = _uuid(text)
        topic = None if parsed is None else project.review_topics.get(str(parsed))
        if topic is None:
            raise _refuse(ErrorCode.NOT_FOUND, "review.unknown_topic", id=str(text))
        chosen[topic.id] = topic
    return [chosen[key] for key in sorted(chosen)]


def _chosen_issues(project: ProjectState, req: ReviewExportBcfParams) -> list[Any]:
    if not req.include_open_issues and not req.issues:
        return []
    cached = project.check_result
    if not isinstance(cached, CachedRun):
        raise _refuse(ErrorCode.NOT_FOUND, "review.no_check_run")
    by_id = {issue.id: issue for issue in cached.result.issues}
    chosen: dict[str, Any] = {}
    for issue_id in req.issues or ():
        issue = by_id.get(issue_id)
        if issue is None:
            raise _refuse(ErrorCode.NOT_FOUND, "review.unknown_issue", id=issue_id)
        chosen[issue_id] = issue
    if req.include_open_issues:
        for issue in cached.result.issues:
            note = project.issue_notes.get(coypub.issue_note_row_id(issue.id))
            if note is None or not note.accepted:
                chosen.setdefault(issue.id, issue)
    return [chosen[key] for key in sorted(chosen)]


def _issue_camera_of(project: ProjectState, issue: Any) -> Camera | None:
    design_id = str(issue.args.get("design", ""))
    entry = project.design_entry(design_id)
    if entry is None:
        return None
    try:
        alignment = evaluation_of(project.evaluations, design_id, entry.design).alignment
    except Infeasible:
        return None
    return issue_camera(alignment, issue.s_from, issue.s_to)


TYPICAL_SOURCE: Final = "typical value"
"""What a topic's Source line says for a limit no cited source gives (T-266)."""


def issue_description(message: str, issue: Any) -> str:
    """A topic's description: the issue's sentence and key, then its Rule and Source lines when it compares
    against a pack entry (T-266, ADR 0030): the entry's key, and its reference or "typical value", with the
    entry's note."""
    lines = [f"{message} ({issue.key})"]
    rule = str(getattr(issue, "rule", ""))
    if rule:
        lines.append(f"Rule: {rule}")
        source = TYPICAL_SOURCE if getattr(issue, "typical", False) else str(getattr(issue, "source", ""))
        note = str(getattr(issue, "source_note", ""))
        if source or note:
            lines.append(f"Source: {'; '.join(part for part in (source, note) if part)}")
    return "\n".join(lines)


def _issue_plan(
    project: ProjectState, issue: Any, guids: Mapping[uuid.UUID, str] | None = None
) -> _IssuePlan:
    components = tuple(component_global_id(item, guids) for item in issue.objects if _uuid(item) is not None)
    message = message_of(issue)
    return _IssuePlan(
        issue_id=issue.id,
        title=_one_line(message, TITLE_MAX) or issue.check,
        priority=ISSUE_PRIORITY.get(issue.severity, "Normal"),
        family=issue.family,
        description=issue_description(message, issue),
        components=tuple(dict.fromkeys(components)),
        camera=_issue_camera_of(project, issue),
    )


def topic_to_bcf(
    topic: ReviewTopic,
    snapshots: dict[str, bytes],
    base: BasePoint,
    guids: Mapping[uuid.UUID, str] | None = None,
) -> BcfTopic:
    """A document topic as a BCF topic: its fields, its viewpoints with their cameras in engineering
    coordinates and their components as GlobalIds (an object's from its `guid` in `guids`), its snapshots'
    bytes and its comments."""
    extra = (*(component_global_id(item, guids) for item in topic.components), *topic.unresolved_global_ids)
    viewpoints = []
    for index, viewpoint in enumerate(topic.viewpoints):
        selected = tuple(component_global_id(item, guids) for item in viewpoint.selected)
        if index == 0:
            selected = (*selected, *extra)
        snapshot = None if viewpoint.snapshot is None else snapshots.get(viewpoint.snapshot)
        viewpoints.append(
            BcfViewpoint(
                guid=viewpoint.guid,
                camera=to_file_camera(viewpoint.camera, base),
                selected=tuple(dict.fromkeys(selected)),
                visible=tuple(component_global_id(item, guids) for item in viewpoint.visible),
                snapshot=snapshot,
            )
        )
    comments = tuple(
        BcfComment(
            guid=comment.guid,
            date=comment.date,
            author=comment.author,
            text=comment.text,
            viewpoint=comment.viewpoint,
        )
        for comment in topic.comments
    )
    return BcfTopic(
        guid=topic.guid,
        title=topic.title,
        topic_type=topic.topic_type,
        status=topic.status,
        created=topic.created,
        created_author=topic.author,
        priority=topic.priority,
        labels=topic.labels,
        modified=topic.modified,
        modified_author=topic.modified_author,
        due_date=topic.due_date,
        assignee=topic.assignee,
        stage=topic.stage or None,
        description=topic.description or None,
        viewpoints=tuple(viewpoints),
        comments=comments,
    )


def issue_to_bcf(plan: _IssuePlan, base: BasePoint, now: str) -> BcfTopic:
    """A check issue as a BCF topic: a GUID of its id, its English sentence, and its default viewpoint."""
    viewpoints: tuple[BcfViewpoint, ...] = ()
    if plan.camera is not None:
        viewpoints = (
            BcfViewpoint(
                guid=issue_viewpoint_guid(plan.issue_id),
                camera=to_file_camera(plan.camera, base),
                selected=plan.components,
            ),
        )
    return BcfTopic(
        guid=issue_topic_guid(plan.issue_id),
        title=plan.title,
        topic_type=ISSUE_TOPIC_TYPE,
        status=ISSUE_STATUS,
        created=now,
        created_author=ISSUE_AUTHOR,
        priority=plan.priority,
        labels=(plan.family,),
        modified=now,
        modified_author=ISSUE_AUTHOR,
        description=plan.description,
        viewpoints=viewpoints,
    )


async def handle_review_export_bcf(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The export job. The topics, the issues and their cameras are read on the event loop; the archive is
    built and written on a worker thread under the request's job token, beside its target and renamed on
    success, so a cancel leaves no file."""
    project = handlers._require_project(session)
    req = handlers._convert(params, ReviewExportBcfParams)
    path = _check_target(req.path, req.overwrite)
    topics = _chosen_topics(project, req.topics)
    guids = {uuid.UUID(topic.guid) for topic in topics}
    objects = ifc_elements.object_guids(project)
    plans = [
        _issue_plan(project, issue, objects)
        for issue in _chosen_issues(project, req)
        if uuid.UUID(issue_topic_guid(issue.id)) not in guids  # a topic the project holds wins
    ]
    digests = {item.snapshot for topic in topics for item in topic.viewpoints if item.snapshot is not None}
    snapshots = {
        digest: project.review_snapshots[digest] for digest in digests if digest in project.review_snapshots
    }
    base = _base(project)
    now = coypub.now_iso()
    token = _token()
    total = len(topics) + len(plans)

    def work() -> int:
        written: list[BcfTopic] = []
        for index, topic in enumerate(topics):
            token.check()
            written.append(topic_to_bcf(topic, snapshots, base, objects))
            report_progress(PROGRESS_PHASE, index + 1, total)
        for index, plan in enumerate(plans):
            token.check()
            written.append(issue_to_bcf(plan, base, now))
            report_progress(PROGRESS_PHASE, len(topics) + index + 1, total)
        archive = BcfArchive(topics=tuple(sorted(written, key=lambda item: item.guid)))
        token.check()
        write_bcf(archive, path)
        return path.stat().st_size

    try:
        size = await handlers._offload(session, work)
    except MessageError as exc:
        raise _refusal_of_io(exc) from None
    result = ReviewExportBcfResult(
        path=str(path),
        bytes=size,
        topics=len(topics),
        issue_topics=len(plans),
        snapshots=sum(1 for topic in topics for item in topic.viewpoints if item.snapshot in snapshots),
    )
    return msgspec.to_builtins(result), {}


# --- import ---------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ImportRequest:
    """The command's request: the method's params, and the archive the handler read on a worker thread."""

    params: ReviewImportBcfParams
    archive: BcfArchive


def _one_line(text: str | None, limit: int) -> str:
    return _ONE_LINE.sub(" ", text or "").strip()[:limit].strip()


def _multi_line(text: str | None, limit: int) -> str:
    return _MULTI_LINE.sub("", (text or "").replace("\r\n", "\n").replace("\r", "\n")).strip()[:limit]


def _optional(text: str | None) -> str | None:
    value = _one_line(text, NAME_MAX)
    return value or None


def _moment(text: str | None) -> datetime | None:
    """The time a BCF date names, in UTC; a naive one is read as UTC. None for a text that is not a date."""
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.strip())
    except ValueError:
        return None
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment


def _guid_text(text: str) -> str:
    return str(uuid.UUID(text))


class _Resolver:
    """GlobalIds to entity ids: an entity's own GlobalId (`entity_id_of`), an object's `guid`, then every path
    the IFC export writes for an entity (`ifc_elements.export_paths`, built on the first GlobalId that needs
    it)."""

    def __init__(self, project: ProjectState) -> None:
        self.project = project
        self.rows = {uuid.UUID(row_id): row_id for row_id in project.design if _uuid(row_id) is not None}
        active = project.active_variant_id()
        self.guids: dict[uuid.UUID, str] = {}
        for row_uuid, guid in ifc_elements.object_guids(project).items():
            key = _uuid(guid)
            row_id = self.rows[row_uuid]
            if key is not None and (key not in self.guids or project.design[row_id].variant_id == active):
                self.guids[key] = row_id  # a guid copied into another variant resolves to the active one
        self._paths: dict[str, str] | None = None

    def paths(self) -> dict[str, str]:
        if self._paths is None:
            self._paths = ifc_elements.export_paths(self.project)
        return self._paths

    def entity(self, global_id_text: str) -> str | None:
        try:
            key = entity_id_of(global_id_text)
        except MessageError:
            key = None
        found = None if key is None else self.guids.get(key) or self.rows.get(key)
        return found if found is not None else self.paths().get(global_id_text)

    def split(self, global_ids: Iterable[str]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        """The entity ids the GlobalIds resolve to, and the GlobalIds that resolve to none."""
        resolved: dict[str, None] = {}
        unresolved: dict[str, None] = {}
        for item in global_ids:
            entity = self.entity(item)
            if entity is None:
                unresolved[item] = None
            else:
                resolved[entity] = None
        return tuple(resolved), tuple(unresolved)


@dataclass
class _Tally:
    added: int = 0
    updated: int = 0
    unchanged: int = 0
    comments: int = 0
    viewpoints: int = 0
    dropped: int = 0


class _Merge:
    """The changes of one import, made against copies: nothing in the project changes until `apply`."""

    def __init__(self, project: ProjectState) -> None:
        self.project = project
        self.base = _base(project)
        self.resolver = _Resolver(project)
        self.snapshots: dict[str, bytes] = {}
        self.unresolved: set[str] = set()
        self.tally = _Tally()
        cached = project.check_result
        issues = cached.result.issues if isinstance(cached, CachedRun) else ()
        self.issue_of_guid = {uuid.UUID(issue_topic_guid(issue.id)): issue.id for issue in issues}

    def _snapshot(self, data: bytes | None) -> str | None:
        if data is None:
            return None
        if len(data) > SNAPSHOT_MAX_BYTES or not data.startswith(PNG_SIGNATURE) or data[12:16] != b"IHDR":
            self.tally.dropped += 1
            return None
        digest = hashlib.sha256(data).hexdigest()
        if digest not in self.project.review_snapshots:
            self.snapshots[digest] = data
        return digest

    def viewpoint(self, item: BcfViewpoint) -> tuple[Viewpoint, tuple[str, ...]]:
        """The document's viewpoint of a BCF one, and the GlobalIds of its components that resolve to none."""
        selected, unresolved_selected = self.resolver.split(item.selected)
        visible, unresolved_visible = self.resolver.split(item.visible)
        unresolved = tuple(dict.fromkeys((*unresolved_selected, *unresolved_visible)))
        self.unresolved.update(unresolved)
        try:
            camera = from_file_camera(item.camera, self.base)
        except MessageError as exc:
            raise _refusal_of_io(exc) from None
        viewpoint = Viewpoint(
            guid=_guid_text(item.guid),
            camera=camera,
            selected=selected,
            visible=visible,
            snapshot=self._snapshot(item.snapshot),
        )
        return viewpoint, unresolved

    @staticmethod
    def comment(item: BcfComment, viewpoints: Iterable[str]) -> Comment:
        viewpoint = None if item.viewpoint is None else _guid_text(item.viewpoint)
        return Comment(
            guid=_guid_text(item.guid),
            author=_one_line(item.author, NAME_MAX) or UNKNOWN_AUTHOR,
            date=_one_line(item.date, NAME_MAX),
            text=_multi_line(item.text, TEXT_MAX),
            viewpoint=viewpoint if viewpoint in set(viewpoints) else None,
        )

    @staticmethod
    def fields(item: BcfTopic) -> dict[str, Any]:
        """The fields a BCF topic sets, cleaned as the module says."""
        labels = tuple(
            dict.fromkeys(label for label in (_one_line(text, WORD_MAX) for text in item.labels) if label)
        )
        created_author = _one_line(item.created_author, NAME_MAX) or UNKNOWN_AUTHOR
        created = _one_line(item.created, NAME_MAX)
        return {
            "title": _one_line(item.title, TITLE_MAX) or _guid_text(item.guid),
            "topic_type": _one_line(item.topic_type, WORD_MAX) or ISSUE_TOPIC_TYPE,
            "status": _one_line(item.status, WORD_MAX) or ISSUE_STATUS,
            "priority": _one_line(item.priority, WORD_MAX) or "Normal",
            "labels": labels[:LABELS_MAX],
            "description": _multi_line(item.description, TEXT_MAX),
            "assignee": _optional(item.assignee),
            "due_date": _optional(item.due_date),
            "stage": _one_line(item.stage, NAME_MAX),
            "modified": _one_line(item.modified, NAME_MAX) or created,
            "modified_author": _one_line(item.modified_author, NAME_MAX) or created_author,
        }

    def _parts(
        self, item: BcfTopic, known_viewpoints: set[str]
    ) -> tuple[list[Viewpoint], list[str], list[str]]:
        viewpoints: list[Viewpoint] = []
        components: list[str] = []
        unresolved: list[str] = []
        for bcf_viewpoint in item.viewpoints:
            if _guid_text(bcf_viewpoint.guid) in known_viewpoints:
                continue
            viewpoint, missing = self.viewpoint(bcf_viewpoint)
            viewpoints.append(viewpoint)
            components.extend(viewpoint.selected)
            unresolved.extend(missing)
        return viewpoints, components, unresolved

    def added(self, item: BcfTopic) -> ReviewTopic:
        viewpoints, components, unresolved = self._parts(item, set())
        guids = [viewpoint.guid for viewpoint in viewpoints]
        comments = tuple(self.comment(comment, guids) for comment in item.comments)
        fields = self.fields(item)
        topic_id = str(new_id())
        guid = _guid_text(item.guid)
        self.tally.added += 1
        self.tally.comments += len(comments)
        self.tally.viewpoints += len(viewpoints)
        return ReviewTopic(
            id=topic_id,
            guid=guid,
            author=_one_line(item.created_author, NAME_MAX) or UNKNOWN_AUTHOR,
            created=_one_line(item.created, NAME_MAX),
            components=tuple(dict.fromkeys(components)),
            unresolved_global_ids=tuple(dict.fromkeys(unresolved)),
            pin=None,
            viewpoints=tuple(viewpoints),
            comments=tuple(dict((comment.guid, comment) for comment in comments).values()),
            origin="bcf",
            related_issue=self.issue_of_guid.get(uuid.UUID(guid)),
            **fields,
        )

    def merged(self, topic: ReviewTopic, item: BcfTopic) -> ReviewTopic:
        changes: dict[str, Any] = {}
        theirs = _moment(item.modified) or _moment(item.created)
        ours = _moment(topic.modified)
        if theirs is not None and (ours is None or theirs > ours):
            changes = {
                name: value for name, value in self.fields(item).items() if getattr(topic, name) != value
            }
        known_viewpoints = {viewpoint.guid for viewpoint in topic.viewpoints}
        viewpoints, components, unresolved = self._parts(item, known_viewpoints)
        all_viewpoints = [*known_viewpoints, *(viewpoint.guid for viewpoint in viewpoints)]
        known_comments = {comment.guid for comment in topic.comments}
        comments: dict[str, Comment] = {}
        for bcf_comment in item.comments:
            guid = _guid_text(bcf_comment.guid)
            if guid not in known_comments and guid not in comments:
                comments[guid] = self.comment(bcf_comment, all_viewpoints)
        if viewpoints:
            changes["viewpoints"] = (*topic.viewpoints, *viewpoints)
        if comments:
            changes["comments"] = (*topic.comments, *comments.values())
        more_components = tuple(dict.fromkeys((*topic.components, *components)))
        if more_components != topic.components:
            changes["components"] = more_components
        more_unresolved = tuple(dict.fromkeys((*topic.unresolved_global_ids, *unresolved)))
        if more_unresolved != topic.unresolved_global_ids:
            changes["unresolved_global_ids"] = more_unresolved
        if not changes:
            self.tally.unchanged += 1
            return topic
        self.tally.updated += 1
        self.tally.comments += len(comments)
        self.tally.viewpoints += len(viewpoints)
        return replace(topic, **changes)


@command("review.import_bcf", ReviewImportBcfParams, lambda req: "Import a BCF archive")
def _review_import_bcf(session: Session, project: ProjectState, req: ImportRequest) -> CommandOutcome:
    merge = _Merge(project)
    by_guid = {uuid.UUID(topic.guid): topic for topic in project.review_topics.values()}
    changed: dict[str, ReviewTopic] = {}
    for item in req.archive.topics:
        known = by_guid.get(uuid.UUID(item.guid))
        if known is None:
            topic = merge.added(item)
            changed[topic.id] = topic
            by_guid[uuid.UUID(topic.guid)] = topic
            continue
        topic = merge.merged(known, item)
        if topic is not known:
            changed[topic.id] = topic
            by_guid[uuid.UUID(topic.guid)] = topic
    project.review_snapshots.update(merge.snapshots)
    project.review_topics.update(changed)
    tally = merge.tally
    result = ReviewImportBcfResult(
        topics_added=tally.added,
        topics_updated=tally.updated,
        topics_unchanged=tally.unchanged,
        comments_added=tally.comments,
        viewpoints_added=tally.viewpoints,
        unresolved_components=len(merge.unresolved),
        snapshots_dropped=tally.dropped,
    )
    return msgspec.to_builtins(result), frozenset((ENTITY, topic_id) for topic_id in changed)


async def handle_review_import_bcf(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """Reads the archive on a worker thread, then runs the import as one command on the event loop."""
    project = handlers._require_project(session)
    req = handlers._convert(params, ReviewImportBcfParams)
    path = Path(req.path)
    if not path.is_file():
        raise _refuse(ErrorCode.NOT_FOUND, "review.bcf_not_found", path=str(path))
    try:
        archive = await handlers._offload(session, read_bcf, path)
    except MessageError as exc:
        raise _refusal_of_io(exc) from None
    project = handlers._require_project(session)
    result = commands.run(
        session,
        project,
        commands.COMMANDS["review.import_bcf"],
        ImportRequest(req, archive),
        params,
        handlers._snapshot,
    )
    return result, {}
