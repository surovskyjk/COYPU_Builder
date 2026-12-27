"""What the measures share: the dimension names, the effective WBS of an entity (T-210's resolver over the
view's nodes and template), and the one place a record is made, so that every record of an entity
carries the same lineage, status, stage and WBS node (ADR 0027 §1)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from coypu_design.message_keys import MESSAGES
from coypu_design.quantities.records import Course, Pairs, Quantity
from coypu_design.quantities.view import EntityFact, QuantityView
from coypu_design.wbs.template import Resolver, Subject
from coypu_kernel.messages import keyed
from coypu_params.units import AREA, DIMENSIONLESS, LENGTH, MASS, VOLUME, Dimension

_NAMES: Final[Mapping[Dimension, str]] = {
    LENGTH: "length",
    AREA: "area",
    VOLUME: "volume",
    MASS: "mass",
    DIMENSIONLESS: "count",
}


def dimension_name(dimension: Dimension, owner: str, name: str) -> str:
    """The record's dimension for a quantity's dimension. Raises a keyed `MessageError` for any other
    dimension (`quantities.dimension`)."""
    found = _NAMES.get(dimension)
    if found is None:
        raise keyed(MESSAGES, "quantities.dimension", name=name, owner=owner, dimension=str(dimension))
    return found


@dataclass(frozen=True)
class Context:
    """One run's view and the entities of its variant by id, with the WBS resolver."""

    view: QuantityView
    variant_id: str
    entities: Mapping[str, EntityFact]
    resolver: Resolver

    @classmethod
    def of(cls, view: QuantityView, variant_id: str) -> Context:
        entities = {entity.entity_id: entity for entity in view.entities()}
        return cls(view, variant_id, entities, Resolver(view.wbs_nodes, view.wbs_template))

    def wbs_code(self, entity: EntityFact, facts: Mapping[str, object]) -> str | None:
        subject = Subject(entity.entity_id, entity.wbs_id, facts)
        return self.resolver.assign(subject).code

    def record(
        self,
        entity: EntityFact,
        code: str,
        dimension: str,
        value: float,
        facts: Mapping[str, object],
        *,
        source: str,
        track_id: str | None = None,
        s_from: float | None = None,
        s_to: float | None = None,
        mode: str | None = None,
        pairs: Pairs | None = None,
        without: tuple[tuple[float, float, float], ...] = (),
        course: Course | None = None,
    ) -> Quantity:
        """The record of `code` for `entity`, with the entity's lineage, status, stage and effective WBS."""
        return Quantity(
            entity_id=entity.entity_id,
            lineage=entity.lineage,
            code=code,
            dimension=dimension,
            value=float(value),
            track_id=track_id,
            s_from=s_from,
            s_to=s_to,
            status=entity.status,
            stage_id=entity.stage_id,
            wbs_code=self.wbs_code(entity, facts),
            mode=mode,
            source=source,
            facts=dict(facts),
            without=without,
            pairs=pairs,
            course=course,
        )
