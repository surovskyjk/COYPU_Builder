"""The labels of the setting-out table's files (T-309): one table per language, with identical keys.

A point's name is the usual letters of the language's survey practice: `point.ts` is TS in English, ZP in
Czech. Points of several names at one station carry them all.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from coypu_io_reports.labels import CZECH, ENGLISH

EN: Final[Mapping[str, str]] = {
    "title": "Setting-out table",
    "page": "Page {page} of {pages}",
    "fact.project": "Project",
    "fact.track": "Track",
    "fact.date": "Date",
    "fact.grid": "Coordinates",
    "fact.heights": "Heights",
    "fact.heights_unnamed": "the project names no height system",
    "fact.scale": "Map lengths",
    "fact.scale_longer": "{mm} mm per km longer on the map than on the ground, in the middle of the track",
    "fact.scale_shorter": "{mm} mm per km shorter on the map than on the ground, in the middle of the track",
    "fact.scale_unknown": "the scale of the map is not known",
    "fact.legend": "Points",
    "fact.legend_value": (
        "TS, SC, CS, ST the joints of a transition; TC, CT the ends of an arc; PVC, PVI, PVT a vertical "
        "curve's begin, vertex and end; BCR, ECR the begin and end of a cant ramp"
    ),
    "fact.values": "Values",
    "fact.values_EN": "bearing clockwise from grid north; a radius to the left is positive; map lengths",
    "fact.values_YX": "bearing clockwise from the +X axis; a radius to the left is positive; map lengths",
    "line.axis": "Axis",
    "line.left_rail": "Left rail",
    "line.right_rail": "Right rail",
    "line.offset": "Offset {offset} m",
    "column.line": "Line",
    "column.number": "No.",
    "column.point": "Point",
    "column.chainage": "Chainage [m]",
    "column.e": "E [m]",
    "column.n": "N [m]",
    "column.y": "Y [m]",
    "column.x": "X [m]",
    "column.height": "Height [m]",
    "column.bearing": "Bearing [gon]",
    "column.radius": "Radius [m]",
    "column.cant": "Cant [mm]",
    "column.grade": "Grade [‰]",
    "column.distance": "From the point before [m]",
    "point.start": "Start",
    "point.end": "End",
    "point.ts": "TS",
    "point.sc": "SC",
    "point.cs": "CS",
    "point.st": "ST",
    "point.tc": "TC",
    "point.ct": "CT",
    "point.cc": "CC",
    "point.ss": "SS",
    "point.tt": "TT",
    "point.vertical_begin": "PVC",
    "point.vertex": "PVI",
    "point.vertical_end": "PVT",
    "point.cant_begin": "BCR",
    "point.cant_end": "ECR",
    "point.point": "",
}

CS: Final[Mapping[str, str]] = {
    "title": "Vytyčovací tabulka",
    "page": "Strana {page} z {pages}",
    "fact.project": "Projekt",
    "fact.track": "Kolej",
    "fact.date": "Datum",
    "fact.grid": "Souřadnice",
    "fact.heights": "Výšky",
    "fact.heights_unnamed": "projekt výškový systém neuvádí",
    "fact.scale": "Délky v mapě",
    "fact.scale_longer": "v mapě o {mm} mm na km delší než ve skutečnosti, uprostřed koleje",
    "fact.scale_shorter": "v mapě o {mm} mm na km kratší než ve skutečnosti, uprostřed koleje",
    "fact.scale_unknown": "měřítko mapy není známé",
    "fact.legend": "Body",
    "fact.legend_value": (
        "ZP, ZO, KO, KP přechodnice a oblouk; ZZ, LN, KZ začátek, lom a konec zaoblení nivelety; "
        "ZV, KV začátek a konec vzestupnice"
    ),
    "fact.values": "Hodnoty",
    "fact.values_EN": "směrník od severu sítě po směru hodin; poloměr vlevo je kladný; délky v mapě",
    "fact.values_YX": "směrník od osy +X po směru hodin; poloměr vlevo je kladný; délky v mapě",
    "line.axis": "Osa",
    "line.left_rail": "Levý kolejnicový pás",
    "line.right_rail": "Pravý kolejnicový pás",
    "line.offset": "Odsazení {offset} m",
    "column.line": "Linie",
    "column.number": "Č.",
    "column.point": "Bod",
    "column.chainage": "Staničení [m]",
    "column.e": "E [m]",
    "column.n": "N [m]",
    "column.y": "Y [m]",
    "column.x": "X [m]",
    "column.height": "Výška [m]",
    "column.bearing": "Směrník [gon]",
    "column.radius": "Poloměr [m]",
    "column.cant": "Převýšení [mm]",
    "column.grade": "Sklon [‰]",
    "column.distance": "Od předchozího bodu [m]",
    "point.start": "ZÚ",
    "point.end": "KÚ",
    "point.ts": "ZP",
    "point.sc": "ZO",
    "point.cs": "KO",
    "point.st": "KP",
    "point.tc": "ZO",
    "point.ct": "KO",
    "point.cc": "SO",
    "point.ss": "SP",
    "point.tt": "Lom",
    "point.vertical_begin": "ZZ",
    "point.vertex": "LN",
    "point.vertical_end": "KZ",
    "point.cant_begin": "ZV",
    "point.cant_end": "KV",
    "point.point": "",
}

TABLES: Final[Mapping[str, Mapping[str, str]]] = {ENGLISH: EN, CZECH: CS}


def label(language: str, key: str, **args: object) -> str:
    text = TABLES[language][key]
    return text.format(**args) if args else text
