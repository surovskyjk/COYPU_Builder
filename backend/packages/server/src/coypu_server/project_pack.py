"""`project.pack` (T-312, ADR 0032, point 7): the project as it is now, with its linked files, to send.

A folder or a ZIP holds the project, the linked files under `references/` and the list `references.json`
(docs/data-contracts/references.md). The single form is one project file with every linked file embedded. The
pack is made from a copy of the working copy, so the session's project and its file are not touched, and it
appears under its own name only when it is whole. It holds no path of this computer: the links of the packed
files start from the pack's own project.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import uuid
import zipfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import msgspec

from coypu_document import coypub
from coypu_document import lock as project_lock
from coypu_document.coypub import StoredReading
from coypu_document.links import PROJECT_ROOT, leading_ups
from coypu_document.store import (
    NAMED_COMPANIONS,
    StoredFile,
    file_chunks,
    oversize,
    safe_name,
    write_hashed,
)
from coypu_document.working_copy import WorkingCopy, copy_working_to
from coypu_kernel import __version__
from coypu_kernel.messages import MessageError, keyed
from coypu_model.sources import ProviderOrigin
from coypu_protocol import messages_references as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import handlers, reference_files, reference_state, reference_steps
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.reference_files import OK, LinkContext, Looker, file_key
from coypu_server.session import ProjectState, Session, SourceEntry, check_job, links_path, report_progress

FOLDER, ZIP, SINGLE = "folder", "zip", "single"
SUFFIXES = {ZIP: ".zip", SINGLE: coypub.SUFFIX}
REFERENCES_FOLDER = "references"
LIST_NAME = "references.json"
LIST_FORMAT = "coypu-references"
LIST_VERSION = 1


@dataclass(frozen=True)
class _Source:
    """One source as the pack reads it, copied on the event loop."""

    source_id: str
    entry: SourceEntry

    @property
    def storage(self) -> str:
        if isinstance(self.entry.dataset.origin, ProviderOrigin):
            return "online"
        return "linked" if any(file.linked for file in self.entry.files) else "embedded"


@dataclass(frozen=True)
class _Pack:
    project_id: str
    name: str
    project_path: str | None
    working: WorkingCopy
    scratch: Path  # the project's working store, for the copy the pack is made from
    sources: tuple[_Source, ...]
    alignments: Mapping[str, Any]
    crs: Any


def _packed_name(name: str) -> str:
    return name if safe_name(f"{name}{coypub.SUFFIX}") else "project"


def _target(raw: str, form: str, project: ProjectState) -> Path:
    if form not in (FOLDER, ZIP, SINGLE):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "reference.pack_form", form=form[:40]))
    path = handlers._checked_output_path(raw)
    suffix = SUFFIXES.get(form)
    if suffix is not None and path.suffix.lower() != suffix:
        raise refusal(
            ErrorCode.BAD_PARAMS, keyed(MESSAGES, "reference.pack_suffix", form=form, suffix=suffix)
        )
    path = Path(os.path.abspath(path))
    if project.path is not None and _same_file(path, Path(project.path)):
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MESSAGES, "reference.pack_own_file"))
    return path


def _same_file(first: Path, second: Path) -> bool:
    try:
        return os.path.samefile(first, second)
    except OSError:  # one of them does not exist
        return os.path.normcase(os.path.realpath(first)) == os.path.normcase(os.path.realpath(second))


def _put(temporary: Path, target: Path, overwrite: bool) -> None:
    """Gives the whole pack its name. A file that has appeared there meanwhile stays."""
    coypub.sync_file(temporary)
    if overwrite:
        coypub.replace_file(temporary, target)
        return
    if target.exists():  # `os.rename` refuses it on Windows only
        raise keyed(MESSAGES, "reference.pack_exists", name=target.name)
    try:
        os.rename(temporary, target)
    except FileExistsError:
        raise keyed(MESSAGES, "reference.pack_exists", name=target.name) from None


def _check_free(path: Path, form: str, overwrite: bool) -> None:
    if not path.parent.is_dir():
        raise keyed(MESSAGES, "reference.folder_missing")
    if form == FOLDER and path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise keyed(MESSAGES, "reference.pack_folder_used")
    if form != FOLDER and path.exists() and not (overwrite and path.is_file()):
        raise keyed(MESSAGES, "reference.pack_exists", name=path.name)


def _source_folder(name: str, taken: set[str]) -> str:
    """The folder of one source under `references/`: its own name where a file system takes it."""
    base = name.strip() if safe_name(name.strip()) else "source"
    chosen, number = base, 1
    while chosen.lower() in taken:
        number += 1
        chosen = f"{base} {number}"
    taken.add(chosen.lower())
    return chosen


class _Builder:
    def __init__(self, pack: _Pack) -> None:
        self.pack = pack
        self.ctx: LinkContext = reference_files.context_of(pack.project_id, pack.project_path)
        self.files: list[wire.PackedFileDTO] = []
        self.left_out: list[wire.PackLeftOutDTO] = []
        self.packed: dict[reference_files.FileKey, str] = {}
        self.embedded: set[str] = set()
        self.bodies = Path(tempfile.mkdtemp(prefix="pack-", dir=pack.scratch))  # of files that are gone

    def close(self) -> None:
        shutil.rmtree(self.bodies, ignore_errors=True)

    def _leave_out(self, source_id: str, file: StoredFile, reason: MessageError) -> None:
        self.left_out.append(wire.PackLeftOutDTO(source_id, file.name, reason.key, reason.message))

    def _states(self, looker: Looker, source: _Source) -> dict[reference_files.FileKey, Any]:
        found = looker.look_all(source.entry.dataset.format_id, source.entry.files)
        folder = Path(tempfile.mkdtemp(dir=self.bodies))
        states = reference_steps.with_bodies(self.pack.working, source.entry.files, found, folder)
        for file in source.entry.files:
            state = states[file_key(file)]
            if state.state != OK:
                self._leave_out(
                    source.source_id, file, state.reason or keyed(MESSAGES, "reference.not_checked")
                )
        return states

    def copy_of_working(self) -> WorkingCopy:
        handle, name = tempfile.mkstemp(prefix="pack-", suffix=coypub.SUFFIX, dir=self.pack.scratch)
        os.close(handle)
        path = Path(name)
        path.unlink()
        copy_working_to(self.pack.working.path, path)
        return WorkingCopy(path)

    def references(self, folder: Path) -> None:
        """Copies each linked file that has its recorded content under `references/`."""
        looker = Looker(self.ctx)
        taken: set[str] = set()
        linked = [source for source in self.pack.sources if source.storage == "linked"]
        for done, source in enumerate(linked):
            check_job()
            report_progress("packing", done, len(linked))
            states = self._states(looker, source)
            base = f"{REFERENCES_FOLDER}/{_source_folder(source.entry.dataset.name, taken)}"
            used: dict[tuple[int, str], str] = {}
            for index, file in enumerate(source.entry.files):
                state = states[file_key(file)]
                if state.state != OK:
                    continue
                # two inputs of one name go to folders of their own, each with its companions beside it
                group = index if file.companion_of is None else file.companion_of
                below = base if group == 0 else f"{base}/{group + 1}"
                same_name = any(name == file.name.lower() and g != group for g, name in used)
                own = [name for (g, name) in used if g == group]
                a_mesh = Path(source.entry.files[group].name).suffix.lower() in NAMED_COMPANIONS  # T-319
                place = below if a_mesh or same_name or any(used[(group, n)] != base for n in own) else base
                used[(group, file.name.lower())] = place
                relative = f"{place}/{file.name}"
                target = folder / Path(relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                digest, size = write_hashed(file_chunks(state.path), target)
                if digest != file.sha256:
                    target.unlink()
                    self._leave_out(
                        source.source_id,
                        file,
                        keyed(MESSAGES, "reference.changed_while_copied", name=file.name),
                    )
                    continue
                coypub.sync_file(target)
                self.packed[file_key(file)] = relative
                self.files.append(wire.PackedFileDTO(source.source_id, relative, size))
        looker.finish()

    def project(self, target: Path, saved_at: str) -> None:
        """The project file of a folder or a ZIP: its links lead to the packed files."""
        contents = {(key[0], key[3]): path for key, path in self.packed.items()}
        loose = {key[0] for key in self.packed}

        def change(
            root: str | None, link: str | None, sha256: str, name: str
        ) -> tuple[str | None, str | None]:
            path = self.packed.get((sha256, root, link, name)) or contents.get((sha256, name))
            return (root, link) if path is None else (PROJECT_ROOT, path)

        copy = self.copy_of_working()
        try:
            copy.publish(target, self.pack.name, saved_at, loose=loose, relink=change, rebuild=True)
        finally:
            copy.remove()

    def single(self, target: Path, name: str, saved_at: str) -> None:
        """One project file that holds the linked files itself."""
        looker = Looker(self.ctx)
        copy = self.copy_of_working()
        try:
            conn = copy.connect()
            try:
                linked = [source for source in self.pack.sources if source.storage == "linked"]
                for done, source in enumerate(linked):
                    check_job()
                    report_progress("packing", done, len(linked))
                    states = self._states(looker, source)
                    files = source.entry.files
                    ready = reference_files.with_paths(files, states)
                    if ready is None:
                        continue
                    limit = oversize(source.entry.dataset.name, [replace(f, linked=False) for f in files])
                    if limit is not None:
                        reason = keyed(MESSAGES, "reference.pack_too_large", name=files[0].name, reason=limit)
                        self._leave_out(source.source_id, files[0], reason)
                        continue
                    self._embed(conn, source, ready)
            finally:
                conn.close()
            looker.finish()
            copy.publish(target, name, saved_at, relink=self._no_folder_outside, rebuild=True)
        finally:
            copy.remove()

    def _no_folder_outside(
        self, root: str | None, link: str | None, sha256: str, _name: str
    ) -> tuple[str | None, str | None]:
        """A link of the history to a file the pack holds itself does not name a folder beside the
        project's."""
        outside = root == PROJECT_ROOT and link is not None and leading_ups(link) > 0
        return (None, None) if outside and sha256 in self.embedded else (root, link)

    def _embed(self, conn: Any, source: _Source, ready: tuple[StoredFile, ...]) -> None:
        entry = source.entry
        rows = [replace(f, linked=False, root=None, link=None) for f in ready]
        reading = reference_state.whole_reading(entry, self.pack.crs, self.pack.alignments)
        conn.execute("BEGIN IMMEDIATE")
        try:
            for file in rows:
                coypub.write_body(conn, file)
            conn.execute("DELETE FROM source_file WHERE source_id = ?", (source.source_id,))
            coypub.emit_rows(conn, coypub.source_file_images(source.source_id, tuple(rows)))
            if reading is not None:
                self._keep_reading(conn, source, reading)
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        for file in rows:
            self.embedded.add(file.sha256)
            self.files.append(wire.PackedFileDTO(source.source_id, "", file.size))

    def _keep_reading(self, conn: Any, source: _Source, reading: StoredReading) -> None:
        coypub.emit_rows(conn, coypub.product_images(reading))
        old = source.entry.reading
        if old is None or old.text != reading.text:
            stored = replace(reference_state.stored_source(source.entry), reading=reading)
            image = coypub.source_images(source.source_id, stored)[0]
            data = image[2][image[1].index("data")]
            conn.execute("UPDATE source_dataset SET data = ? WHERE id = ?", (data, source.source_id))

    def listing(self, project_file: str, created_at: str) -> dict[str, Any]:
        """`references.json`: every source of the project, whatever its storage."""
        return {
            "format": LIST_FORMAT,
            "version": LIST_VERSION,
            "created_at": created_at,
            "application": {"name": "COYPU Builder", "version": __version__},
            "project": {"id": self.pack.project_id, "name": self.pack.name, "file": project_file},
            "references": [self._listed(source) for source in self.pack.sources],
        }

    def _listed(self, source: _Source) -> dict[str, Any]:
        dataset = source.entry.dataset
        online = source.storage == "online"
        return {
            "id": source.source_id,
            "name": dataset.name,
            "kind": dataset.kind.value,
            "format": dataset.format_id,
            "storage": source.storage,
            "coordinate_system": dataset.effective_crs,
            "licence": dataset.licence,
            "attribution": dataset.attribution,
            "info": asdict(source.entry.info),
            "files": []
            if online
            else [
                {
                    "name": file.name,
                    "size": file.size,
                    "sha256": file.sha256,
                    "path": self.packed.get(file_key(file)) if file.linked else None,
                }
                for file in source.entry.files
            ],
        }


def _zip(folder: Path, target: Path, overwrite: bool) -> None:
    """A ZIP of the folder's files under their relative names, written whole and then renamed."""
    files = sorted(path for path in folder.rglob("*") if path.is_file())
    handle, name = tempfile.mkstemp(prefix=".coypu-pack-", dir=target.parent)
    os.close(handle)
    try:
        with zipfile.ZipFile(name, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
            for done, path in enumerate(files):
                check_job()
                report_progress("compressing", done, len(files))
                archive.write(path, path.relative_to(folder).as_posix())
        _put(Path(name), target, overwrite)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def build(pack: _Pack, target: Path, form: str, overwrite: bool) -> wire.ProjectPackResult:
    """Blocking: the pack at `target`."""
    _check_free(target, form, overwrite)
    builder = _Builder(pack)
    try:
        return _build(builder, target, form, overwrite)
    finally:
        builder.close()


def _build(builder: _Builder, target: Path, form: str, overwrite: bool) -> wire.ProjectPackResult:
    pack = builder.pack
    now = coypub.now_iso()
    if form == SINGLE:
        temporary = target.with_name(f".coypu-pack-{uuid.uuid4().hex[:12]}{coypub.SUFFIX}")
        try:
            builder.single(temporary, target.stem, now)
            _put(temporary, target, overwrite)
        except BaseException:
            coypub.remove_leftovers(temporary)
            raise
        size = target.stat().st_size
        builder.files = [wire.PackedFileDTO("", target.name, size)]
        return _result(builder, target, form, size)
    holder = Path(tempfile.mkdtemp(prefix=".coypu-pack-", dir=target.parent))
    try:
        folder = holder / "pack"
        folder.mkdir()
        builder.references(folder)
        project_file = f"{_packed_name(pack.name)}{coypub.SUFFIX}"
        builder.project(folder / project_file, now)
        listing = builder.listing(project_file, now)
        data = json.dumps(listing, ensure_ascii=False, indent=2) + "\n"
        (folder / LIST_NAME).write_bytes(data.encode("utf-8"))
        for name in (project_file, LIST_NAME):
            builder.files.append(wire.PackedFileDTO("", name, (folder / name).stat().st_size))
        check_job()
        if form == ZIP:
            _zip(folder, target, overwrite)
            size = target.stat().st_size
        else:
            if target.exists():
                target.rmdir()  # it is empty: `_check_free`
            os.rename(folder, target)
            size = sum(file.size for file in builder.files)
    finally:
        shutil.rmtree(holder, ignore_errors=True)
    return _result(builder, target, form, size)


def _result(builder: _Builder, target: Path, form: str, size: int) -> wire.ProjectPackResult:
    return wire.ProjectPackResult(
        path=str(target),
        form=form,
        bytes=size,
        files=tuple(builder.files),
        left_out=tuple(builder.left_out),
    )


async def handle_project_pack(session: Session, params: dict[str, Any] | None) -> handlers.HandlerResult:
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.ProjectPackParams)
    target = _target(req.path, req.form, project)
    working = handlers._require_working(project)
    pack = _Pack(
        project_id=project.project_id,
        name=project.name,
        project_path=links_path(project),
        working=working,
        scratch=working.path.parent,
        sources=tuple(
            _Source(source_id, replace(entry)) for source_id, entry in handlers._source_order(project)
        ),
        alignments={key: value.alignment for key, value in project.alignments.items()},
        crs=project.crs,
    )
    report_progress("packing", 0)
    lock = None
    if req.form == SINGLE and target.parent.is_dir():  # a project that somebody edits is never replaced
        lock, _stale = await handlers._lock_for_save(session, project, target)
    try:
        result = await handlers._offload(session, build, pack, target, req.form, req.overwrite)
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    except (OSError, coypub.ProjectFileError) as exc:
        text = exc.strerror if isinstance(exc, OSError) and exc.strerror else type(exc).__name__
        raise refusal(
            ErrorCode.BAD_PARAMS, keyed(MESSAGES, "reference.write_failed", name=target.name, reason=text)
        ) from exc
    finally:
        if lock is not None:
            await handlers._offload(session, project_lock.release, lock)
    return msgspec.to_builtins(result), {}
