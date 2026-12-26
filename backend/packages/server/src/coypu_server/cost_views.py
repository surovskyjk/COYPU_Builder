"""The price lists' and the estimate's read methods (T-212, ADR 0027 §5): `pricelist.list` and `estimate.get`.
A read changes nothing: no history entry and no revision.

The project's lists are its `definition` rows of kind `pricelist`; the active one is named by the project
setting `pricelist.active`. The built-in examples are `coypu_design.cost`'s package data, read through
`importlib.resources`. A list's text is loaded once per text (`loaded`), so a read prices with no parse.

`estimate.get` prices the quantity result `quantities.get` would answer for the variant: the result of the
current history position, else the newest the variant holds, marked `stale`. On the Kralupy model at the size
of scenario 1 it takes a few milliseconds (`tests/test_cost_methods.py` measures it), so it runs on the event
loop, as `quantities.get` does.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from importlib import resources
from typing import Any, Final

import msgspec

from coypu_design.cost import CATALOGUE
from coypu_design.cost.estimate import Estimate, StatusCount, estimate
from coypu_design.cost.pricelist import PriceList, load_pricelist
from coypu_design.cost.schema import KIND
from coypu_design.quantities.rules import MeasureRules
from coypu_document import settings as project_settings
from coypu_kernel.messages import MessageError, keyed
from coypu_params.errors import DefinitionError
from coypu_protocol import messages_cost as wire
from coypu_protocol.messages import ErrorCode
from coypu_server import handlers, quantity_jobs
from coypu_server.message_keys import MESSAGES, refusal
from coypu_server.session import ProjectState, Session

COST_PACKAGE: Final = "coypu_design.cost"
SUFFIXES: Final = (".yaml", ".yml")
PROJECT: Final = "project"
BUILTIN: Final = "builtin"
HandlerResult = tuple[dict[str, Any], dict[str, Any]]


@lru_cache(maxsize=16)
def loaded(text: str) -> PriceList:
    """The price list of `text`, loaded once. Raises the loader's `DefinitionError`, which is not cached."""
    return load_pricelist(text, source="pricelist")


@dataclass(frozen=True)
class CatalogueList:
    """One built-in example file: its name, its text, and the loaded list (None when it does not load)."""

    file: str
    text: str
    pricelist: PriceList | None


@lru_cache(maxsize=1)
def builtin_lists() -> tuple[CatalogueList, ...]:
    """The example lists shipped in `coypu_design.cost/catalogue`, by file name."""
    folder = resources.files(COST_PACKAGE) / CATALOGUE
    found: list[CatalogueList] = []
    for entry in sorted(folder.iterdir(), key=lambda item: item.name):
        if not entry.name.endswith(SUFFIXES):
            continue
        text = entry.read_bytes().decode("utf-8")
        try:
            found.append(CatalogueList(entry.name, text, loaded(text)))
        except DefinitionError:
            found.append(CatalogueList(entry.name, text, None))
    return tuple(found)


def builtin_by_hash(digest: str) -> CatalogueList | None:
    return next(
        (item for item in builtin_lists() if item.pricelist is not None and item.pricelist.hash == digest),
        None,
    )


def active_hash(project: ProjectState) -> str | None:
    """The hash `pricelist.active` names; None when no list is active."""
    text = project.settings.get(project_settings.ACTIVE_PRICELIST)
    return None if text is None else json.loads(text)


def active_pricelist(project: ProjectState) -> PriceList:
    """The active list, loaded from the text the project holds for its hash. Refused with `E_NOT_FOUND` and
    `pricelist.none_active` when no list is active."""
    digest = active_hash(project)
    if digest is None:
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "pricelist.none_active"))
    held = project.definitions.get(digest)
    if held is None or held.kind != KIND:
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "pricelist.unknown", hash=digest))
    try:
        return loaded(held.text)
    except DefinitionError as exc:
        raise refusal(
            ErrorCode.INTERNAL,
            keyed(MESSAGES, "pricelist.definition", line=exc.line, column=exc.column, message=exc.message),
        ) from exc


def _list_dto(pricelist: PriceList, source: str, active: str | None) -> wire.PriceListDTO:
    return wire.PriceListDTO(
        hash=pricelist.hash,
        name=pricelist.name,
        currency=pricelist.currency,
        decimals=pricelist.decimals,
        items=len(pricelist.items),
        adjustments=len(pricelist.adjustments),
        source=source,
        active=pricelist.hash == active,
        description=pricelist.description,
    )


def handle_pricelist_list(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The project's lists by name then hash, the active one's hash, and the built-in examples. A list that no
    longer loads is left out."""
    project = handlers._require_project(session)
    active = active_hash(project)
    held = sorted(
        (record for record in project.definitions.values() if record.kind == KIND),
        key=lambda record: (record.name, record.sha256),
    )
    lists: list[wire.PriceListDTO] = []
    for record in held:
        try:
            lists.append(_list_dto(loaded(record.text), PROJECT, active))
        except DefinitionError:
            continue
    builtin = tuple(
        _list_dto(item.pricelist, BUILTIN, active) for item in builtin_lists() if item.pricelist is not None
    )
    result = wire.PriceListListResult(lists=tuple(lists), active=active, builtin=builtin)
    return msgspec.to_builtins(result), {}


def decimal_text(value: Decimal) -> str:
    """A decimal as a plain text with its places, never in exponent form: `Decimal("0.00")` is `"0.00"`."""
    return format(value, "f")


def _counts(counts: tuple[StatusCount, ...]) -> tuple[wire.StatusCountDTO, ...]:
    return tuple(wire.StatusCountDTO(status=item.status, count=item.count) for item in counts)


def estimate_dto(
    found: Estimate,
    pricelist: PriceList,
    *,
    variant_id: str,
    history_position: int,
    stale: bool,
    rules: MeasureRules,
) -> wire.EstimateGetResult:
    return wire.EstimateGetResult(
        variant_id=variant_id,
        history_position=history_position,
        stale=stale,
        rules=quantity_jobs.rules_dto(rules),
        pricelist_hash=found.pricelist_hash,
        pricelist_name=pricelist.name,
        currency=found.currency,
        decimals=found.decimals,
        keys=quantity_jobs._key_texts(found.keys),
        lines=tuple(
            wire.EstimateLineDTO(
                labels=line.labels,
                code=line.code,
                name=line.name,
                unit=line.unit,
                quantity=decimal_text(line.quantity),
                unit_price=decimal_text(line.unit_price),
                amount=decimal_text(line.amount),
                count=line.count,
                as_fill=line.as_fill,
            )
            for line in found.lines
        ),
        subtotals=tuple(
            wire.EstimateSubtotalDTO(labels=item.labels, amount=decimal_text(item.amount))
            for item in found.subtotals
        ),
        priced_total=decimal_text(found.priced_total),
        adjustments=tuple(
            wire.EstimateAdjustmentDTO(
                code=item.code,
                name=item.name,
                percent=decimal_text(item.percent),
                applies_to=item.applies_to,
                base=decimal_text(item.base),
                amount=decimal_text(item.amount),
            )
            for item in found.adjustments
        ),
        total=decimal_text(found.total),
        unpriced=tuple(
            wire.EstimateUnpricedDTO(
                code=item.code, dimension=item.dimension, value=decimal_text(item.value), count=item.count
            )
            for item in found.unpriced
        ),
        unpriced_counts=_counts(found.unpriced_counts),
        skipped=_counts(found.skipped),
    )


def handle_estimate_get(session: Session, params: dict[str, Any] | None) -> HandlerResult:
    """The estimate of the named variant's newest quantity result, priced with the active list (see the
    module). A variant with no result is refused before anything is priced."""
    project = handlers._require_project(session)
    req = handlers._convert(params, wire.EstimateGetParams)
    variant = quantity_jobs._read_variant(project, req.variant)
    result, stale = quantity_jobs._newest(project, variant)
    if result is None:
        raise refusal(ErrorCode.NOT_FOUND, keyed(MESSAGES, "estimate.no_quantities", variant=variant))
    pricelist = active_pricelist(project)
    keys = tuple(quantity_jobs._key(text) for text in req.group_by)
    try:
        found = estimate(result, pricelist, group_by=keys, filters=quantity_jobs._filters(req.filters))
    except MessageError as exc:
        raise refusal(ErrorCode.BAD_PARAMS, exc) from exc
    reply = estimate_dto(
        found,
        pricelist,
        variant_id=result.variant_id,
        history_position=result.history_position,
        stale=stale,
        rules=result.rules,
    )
    return msgspec.to_builtins(reply), {}
