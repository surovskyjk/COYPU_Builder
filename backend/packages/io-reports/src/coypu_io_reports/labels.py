"""The report's labels (ADR 0027 §8, P4-D12): one keyed table per language, with identical keys.

The backend never translates a message (ADR 0019). A report is a file the user hands on, so its column labels,
section names and captions are the exception ADR 0027 §8 names: they come from these tables, for the request's
`language`. Codes, item names, units and numbers are never translated. A label with `{name}` fields is filled
with `str.format`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

ENGLISH: Final = "en"
CZECH: Final = "cs"

EN: Final[Mapping[str, str]] = {
    # the sections, in their order
    "section.summary": "Summary",
    "section.quantities": "Quantities",
    "section.estimate": "Estimate",
    "section.unpriced": "Unpriced quantities",
    "section.compare": "Variant comparison",
    "section.records": "Quantity records",
    "section.parcels": "Parcels",
    # the grouping keys of `quantities.get`
    "key.wbs": "WBS",
    "key.wbs_depth": "WBS (level {depth})",
    "key.track": "Track",
    "key.range": "Station range",
    "key.variant": "Variant",
    "key.status": "Status",
    "key.stage": "Stage",
    "key.mode": "Mode",
    "key.code": "Quantity code",
    # the columns
    "column.caption": "Item",
    "column.value": "Value",
    "column.unit": "Unit",
    "column.code": "Quantity code",
    "column.dimension": "Dimension",
    "column.quantity": "Quantity",
    "column.records": "Records",
    "column.item_code": "Item code",
    "column.item_name": "Item",
    "column.unit_price": "Unit price",
    "column.amount": "Amount",
    "column.currency": "Currency",
    "column.subtotal": "Subtotal",
    "column.adjustment_code": "Adjustment code",
    "column.adjustment_name": "Adjustment",
    "column.percent": "Percent",
    "column.applies_to": "Applies to",
    "column.base": "Base amount",
    "column.grouping": "Grouping",
    "column.kind": "Kind",
    "column.status": "Status",
    "column.entities": "Entities",
    "column.a": "Variant A",
    "column.b": "Variant B",
    "column.difference": "Difference (B − A)",
    "column.parcel_number": "Parcel number",
    "column.cadastral_zone": "Cadastral zone",
    "column.parcel_reference": "National reference",
    "column.area_in_footprint": "Area within the footprint",
    "column.quantity_a": "Quantity A",
    "column.quantity_b": "Quantity B",
    "column.amount_a": "Amount A",
    "column.amount_b": "Amount B",
    "column.entity": "Entity",
    "column.lineage": "Lineage",
    "column.track": "Track",
    "column.station_from": "From station",
    "column.station_to": "To station",
    "column.stage": "Stage",
    "column.wbs": "WBS code",
    "column.mode": "Mode",
    "column.source": "Source rule",
    # the captions of the summary, the estimate's totals and the comparison
    "caption.project": "Project",
    "caption.variant": "Variant",
    "caption.variant_id": "Variant id",
    "caption.history_position": "History position",
    "caption.date": "Report date",
    "caption.stale": "Stale",
    "caption.pricelist": "Price list",
    "caption.pricelist_hash": "Price list SHA-256",
    "caption.currency": "Currency",
    "caption.grouping": "Grouping",
    "caption.priced_total": "Priced total",
    "caption.total": "Total with adjustments",
    "caption.unpriced_records": "Unpriced records",
    "caption.skipped_records": "Skipped records",
    "caption.records": "Quantity records",
    "caption.compare_with": "Compared with",
    "caption.variant_a": "Variant A",
    "caption.variant_b": "Variant B",
    # values that are words, not codes
    "value.stale": (
        "The quantities are of an earlier history position; compute them again for the current design"
    ),
    "value.unassigned": "unassigned",
    "value.no_station": "no station",
    "value.range": "{start} to {end}",
    "value.no_grouping": "none",
    "value.unpriced": "unpriced",
    "value.skipped": "skipped",
    "value.more": "+{count}",
}

CS: Final[Mapping[str, str]] = {
    "section.summary": "Souhrn",
    "section.quantities": "Výkaz výměr",
    "section.estimate": "Rozpočet",
    "section.unpriced": "Neoceněné výměry",
    "section.compare": "Porovnání variant",
    "section.records": "Jednotlivé výměry",
    "section.parcels": "Parcely",
    "key.wbs": "WBS",
    "key.wbs_depth": "WBS (úroveň {depth})",
    "key.track": "Kolej",
    "key.range": "Úsek staničení",
    "key.variant": "Varianta",
    "key.status": "Stav",
    "key.stage": "Etapa",
    "key.mode": "Druh dopravy",
    "key.code": "Kód výměry",
    "column.caption": "Údaj",
    "column.value": "Hodnota",
    "column.unit": "Jednotka",
    "column.code": "Kód výměry",
    "column.dimension": "Veličina",
    "column.quantity": "Množství",
    "column.records": "Počet výměr",
    "column.item_code": "Kód položky",
    "column.item_name": "Položka",
    "column.unit_price": "Jednotková cena",
    "column.amount": "Cena",
    "column.currency": "Měna",
    "column.subtotal": "Mezisoučet",
    "column.adjustment_code": "Kód přirážky",
    "column.adjustment_name": "Přirážka",
    "column.percent": "Procento",
    "column.applies_to": "Základ výpočtu",
    "column.base": "Základ",
    "column.grouping": "Seskupení",
    "column.kind": "Druh",
    "column.status": "Stav",
    "column.entities": "Objekty",
    "column.a": "Varianta A",
    "column.b": "Varianta B",
    "column.difference": "Rozdíl (B − A)",
    "column.parcel_number": "Parcelní číslo",
    "column.cadastral_zone": "Katastrální území",
    "column.parcel_reference": "Národní identifikátor",
    "column.area_in_footprint": "Výměra v záboru",
    "column.quantity_a": "Množství A",
    "column.quantity_b": "Množství B",
    "column.amount_a": "Cena A",
    "column.amount_b": "Cena B",
    "column.entity": "Objekt",
    "column.lineage": "Původ",
    "column.track": "Kolej",
    "column.station_from": "Staničení od",
    "column.station_to": "Staničení do",
    "column.stage": "Etapa",
    "column.wbs": "Kód WBS",
    "column.mode": "Druh dopravy",
    "column.source": "Pravidlo výpočtu",
    "caption.project": "Projekt",
    "caption.variant": "Varianta",
    "caption.variant_id": "Identifikátor varianty",
    "caption.history_position": "Pozice v historii",
    "caption.date": "Datum sestavy",
    "caption.stale": "Zastaralé",
    "caption.pricelist": "Ceník",
    "caption.pricelist_hash": "SHA-256 ceníku",
    "caption.currency": "Měna",
    "caption.grouping": "Seskupení",
    "caption.priced_total": "Cena oceněných položek",
    "caption.total": "Celková cena včetně přirážek",
    "caption.unpriced_records": "Neoceněné výměry",
    "caption.skipped_records": "Vynechané výměry",
    "caption.records": "Jednotlivé výměry",
    "caption.compare_with": "Porovnáno s variantou",
    "caption.variant_a": "Varianta A",
    "caption.variant_b": "Varianta B",
    "value.stale": "Výměry odpovídají dřívější pozici v historii; pro aktuální návrh je vypočítejte znovu",
    "value.unassigned": "nepřiřazeno",
    "value.no_station": "bez staničení",
    "value.range": "{start} až {end}",
    "value.no_grouping": "bez seskupení",
    "value.unpriced": "neoceněno",
    "value.skipped": "vynecháno",
    "value.more": "+{count}",
}

CS_WORDS: Final[Mapping[str, Mapping[str, str]]] = {
    "dimension": {
        "length": "délka",
        "area": "plocha",
        "volume": "objem",
        "mass": "hmotnost",
        "count": "počet",
    },
    "unit": {"pcs": "ks"},
    "status": {
        "existing": "stávající",
        "new": "nové",
        "modified": "upravené",
        "to_be_removed": "k odstranění",
    },
    "mode": {
        "heavy_rail": "železnice",
        "light_rail_tram": "tramvaj",
        "trolleybus": "trolejbus",
        "road_service": "obslužná komunikace",
    },
}
"""The Czech of the values that are words, by the last part of their column's key (T-315). An English report
keeps the values as they are, and a value without an entry, a code, is never translated."""

TABLES: Final[Mapping[str, Mapping[str, str]]] = {ENGLISH: EN, CZECH: CS}
"""The label table of each language a report may be written in."""
LANGUAGES: Final = tuple(TABLES)


def tr(key: str, locale: str = ENGLISH, **fields: object) -> str:
    """The label `key` in `locale`, with its `{name}` fields filled. An unknown locale or key raises
    `KeyError`: a report never falls back to another language silently."""
    text = TABLES[locale][key]
    return text.format(**fields) if fields else text
