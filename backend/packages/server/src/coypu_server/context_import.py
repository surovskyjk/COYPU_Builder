"""The server's part of the IFC context import (T-226, ADR 0024 §11).

`taken_ids` lists the ids a project already uses, which an imported product may not take: a product takes its
expanded GlobalId only while that id is free (contract 4), and a model exported from this very project carries
the GlobalIds of its own entities. `reader_available` is what `import.formats` says of a reader whose optional
dependency may be missing. `refuse_draped_models` keeps `context.tile`, the draped outlines, to the planar
kinds: a model product is shown by `context.mesh` only.
"""

from __future__ import annotations

from typing import Any

from coypu_kernel.messages import keyed
from coypu_model.message_keys import MESSAGES as MODEL_MESSAGES
from coypu_model.sources import SourceKind
from coypu_protocol.messages import ErrorCode
from coypu_server.message_keys import refusal


def taken_ids(project: Any) -> set[str]:
    """Every entity id of `project`: its alignments, runs, trainsets, design rows, definitions, IFC class
    overrides, variants, stages, breakdown nodes, review topics, and each source with its objects and
    overrides. Read on the event loop, before the import's worker starts."""
    taken: set[str] = set()
    for table in (
        project.alignments,
        project.runs,
        project.trainsets,
        project.design,
        project.definitions,
        project.ifc_map,
        getattr(project, "review_topics", {}),
    ):
        taken.update(str(key) for key in table)
    for record in (*project.variants, *project.stages, *project.wbs):
        identifier = getattr(record, "id", None)
        if identifier is not None:
            taken.add(str(identifier))
    for source_id, entry in project.sources.items():
        taken.add(str(source_id))
        taken.update(str(record.id) for record in entry.dataset.objects)
        taken.update(str(object_id) for object_id in entry.overrides)
    return taken


def reader_available(reader: Any) -> bool:
    """False when the reader says its optional dependency is missing (`available()`); True for a reader that
    does not say."""
    available = getattr(reader, "available", None)
    if not callable(available):
        return True
    return bool(available())


def refuse_draped_models(kind: SourceKind) -> None:
    """`context.tile` serves the draped outlines of the planar kinds; a model's products have none."""
    if kind == SourceKind.MODELS:
        raise refusal(ErrorCode.BAD_PARAMS, keyed(MODEL_MESSAGES, "context.models_not_draped"))
