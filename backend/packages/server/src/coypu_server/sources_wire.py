"""A value's source on the wire (T-266, ADR 0030): `coypu_design.sources.Source` as `SourceDTO`."""

from __future__ import annotations

from collections.abc import Mapping

from coypu_design.sources import Source
from coypu_protocol.messages_sources import SourceDTO

PARAMETER_PREFIX = "parameters/"


def source_dto(source: Source | None) -> SourceDTO | None:
    if source is None:
        return None
    return SourceDTO(ref=source.ref, typical=source.typical, note=source.note)


def sources_dto(sources: Mapping[str, Source]) -> dict[str, SourceDTO]:
    return {name: SourceDTO(ref=s.ref, typical=s.typical, note=s.note) for name, s in sources.items()}


def parameter_source(sources: Mapping[str, Source], name: str) -> SourceDTO | None:
    """The source of the parameter `name` of an item, an assembly or a layout rule (`parameters/<name>`)."""
    return source_dto(sources.get(PARAMETER_PREFIX + name))
