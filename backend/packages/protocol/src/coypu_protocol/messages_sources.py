"""Values and their sources on the wire (T-266, ADR 0030): `rules.details` and `catalogue.bundled_packs`, two
reads.

A definition's `sources:` map says where its values come from: a reference (a document, its edition and the
article, table, figure or annex), or `typical` for a value no cited source gives, with a note. `SourceDTO`
carries one entry. `rules.details` lists a rule pack's limits and outlines with their sources, for the Pack
details dialog; `catalogue.bundled_packs` lists the catalogue packs shipped with the application, which
`catalogue.inspect_pack` and `catalogue.import_pack` take by their `path`.

`SOURCE_METHODS` joins the method table through `messages.FEATURE_METHODS`. This module imports `spec.py`
only.
"""

from __future__ import annotations

import msgspec

from coypu_protocol.spec import ErrorCode, MethodSpec, Stability


class SourceDTO(msgspec.Struct, frozen=True):
    ref: str = ""  # the reference; empty for a typical value without one
    typical: bool = False  # no cited source gives the value
    note: str = ""


class RulesDetailsParams(msgspec.Struct, frozen=True):
    hash: str  # the SHA-256 of a shipped rule pack or one of the project's (`rules.list`)


class PackLimitDTO(msgspec.Struct, frozen=True):
    # the entry's key: `<limit>` for a common one, `bands.<v_max_kmh>.<limit>` for a band's,
    # `categories.<category>.<limit>` for a track category's, `dated.<YYYY-MM-DD>.<limit>` for a dated one
    key: str
    name: str  # the limit's name
    text: str  # the value as the pack writes it, such as "150 mm" or "1:1.25"
    value: float | None = None  # in `unit`; null for `gauge.default` and `gauge.widening`
    unit: str = ""  # the unit `value` is in: "m", "mm", "‰", "" for a ratio, or the SI unit of an extension
    v_max_kmh: float | None = None  # the band's top speed; null for a common entry
    source: SourceDTO | None = None
    valid_from: str = ""  # the date a dated limit replaces the common one from, YYYY-MM-DD (T-285)
    category: str = ""  # the track category a limit is for (T-285)


class PackGaugeDTO(msgspec.Struct, frozen=True):
    name: str
    points: int  # the outline's points
    default: bool = False  # the common `gauge.default` names it
    source: SourceDTO | None = None


class RulesDetailsResult(msgspec.Struct, frozen=True):
    hash: str
    name: str
    description: str = ""
    modes: tuple[str, ...] = ()
    source: str = ""  # "builtin", "bundled" or "project"
    limits: tuple[PackLimitDTO, ...] = ()  # the common entries in the file's order, then each band's
    gauges: tuple[PackGaugeDTO, ...] = ()


class BundledPackDTO(msgspec.Struct, frozen=True):
    name: str  # the pack's folder name
    title: str  # its rule pack's name, else the folder name
    description: str = ""  # its rule pack's description
    path: str = (
        ""  # the absolute path of its folder, for `catalogue.inspect_pack` and `catalogue.import_pack`
    )


class CatalogueBundledPacksResult(msgspec.Struct, frozen=True):
    packs: tuple[BundledPackDTO, ...] = ()


SOURCE_METHODS: tuple[MethodSpec, ...] = (
    MethodSpec(
        name="rules.details",
        summary=(
            "A rule pack's details (T-266): its name, description and modes, each limit with its value as "
            "written, its value and unit and its source, and each gauge outline by name with its point count "
            "and its source. A source is a reference, or `typical` for a value no cited source gives, with a "
            "note. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=RulesDetailsParams,
        result=RulesDetailsResult,
        errors=(ErrorCode.NO_SESSION, ErrorCode.NO_PROJECT, ErrorCode.BAD_PARAMS, ErrorCode.NOT_FOUND),
    ),
    MethodSpec(
        name="catalogue.bundled_packs",
        summary=(
            "The catalogue packs shipped with the application (T-266): each with its name, the title and "
            "description of its rule pack, and the absolute path of its folder, which "
            "`catalogue.inspect_pack` and `catalogue.import_pack` take. Read-only."
        ),
        stability=Stability.EXPERIMENTAL,
        mutates=False,
        params=None,
        result=CatalogueBundledPacksResult,
        errors=(ErrorCode.NO_SESSION,),
    ),
)
