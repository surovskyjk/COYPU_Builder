"""The files of a source as its reader reads them (T-319): what a source of display tiles is made again from
when this computer's cache has none, whether the project holds the files or links them.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from coypu_document.store import aliased_inputs, staged_from_files
from coypu_kernel.messages import keyed
from coypu_server import reference_files
from coypu_server.message_keys import MESSAGES
from coypu_server.session import ProjectState, SourceEntry, links_path


@contextmanager
def readable_inputs(project: ProjectState, entry: SourceEntry) -> Iterator[list[tuple[str, str, Path]]]:
    """Blocking: (name, SHA-256, path) of each file the source was imported from, while the block runs. Each
    has the name it was imported with, and its companions beside it. A linked file is looked for where its
    link leads, and one that changed or is gone raises its reason. A source without working copies gives the
    files it was imported from that are still there."""
    files = entry.files
    if any(file.linked for file in files):
        looker = reference_files.Looker(reference_files.context_of(project.project_id, links_path(project)))
        states = looker.look_all(entry.dataset.format_id, files)
        looker.finish()
        placed = reference_files.with_paths(files, states)
        if placed is None:
            reason = reference_files.worst(states.values()).reason
            raise reason or keyed(MESSAGES, "reference.not_checked")
        files = placed
    if project.store is None or not files or any(file.path is None for file in files):
        origin = entry.dataset.origin
        paths = [Path(path) for path in getattr(origin, "paths", ())]
        digests = getattr(origin, "sha256", ())
        yield [(p.name, digest, p) for p, digest in zip(paths, digests, strict=False) if p.is_file()]
        return
    staged = staged_from_files(files)
    with aliased_inputs(staged, project.store) as aliases:
        assert aliases is not None
        yield list(zip(staged.names, staged.digests, aliases, strict=True))
