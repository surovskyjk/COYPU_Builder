"""Catalogue-backed items placed by LRS anchor."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from coypu_kernel.ids import EntityId
from coypu_model.anchor import LrsAnchor


@dataclass(frozen=True, slots=True)
class Asset:
    id: EntityId
    catalogue_id: str
    anchor: LrsAnchor
    layer_id: EntityId | None = None
    properties: Mapping[str, object] = field(default_factory=dict)
    name: str = ""
