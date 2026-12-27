"""Writes the worked examples of the drainage exchange (T-336): `shared/exchange/drainage/examples/`.

Each example is a request and the result that answers it. The requests are made up here. The results are
computed from the text of the request alone, by the rational method and Manning's formula, as the README
beside the examples works them out. This is a tool of the examples and no part of the app: Builder
computes no flow (ADR 0033 §6). Run from backend/:

    uv run python ../tools/make_drainage_exchange.py            # write the examples
    uv run python ../tools/make_drainage_exchange.py --check    # compare them with the files on disk
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

EXAMPLES = Path(__file__).resolve().parents[1] / "shared" / "exchange" / "drainage" / "examples"
REQUEST = "coypu/drainage_request/1"
RESULT = "coypu/drainage_result/1"
APP = {"name": "COYPU Builder", "version": "0.1.0"}
TOOL = {"name": "COYPU Builder, tool of the examples", "version": "1"}
CREATED = "2026-12-26T12:00:00Z"
E0, N0 = -745000.0, -1025000.0

CLOSED_KINDS = {"pipe", "drain", "culvert"}
MIN_ENTRY_SLOPE = 0.001
RESULT_TOLERANCE = 1e-5
"""How far a computed number may differ between platforms, relative. The requests are compared to the byte."""

CASE_TEXT = """\
schema: coypu/drainage_case/1
name: made_up_example
title: Made-up values for the worked examples, of no place and no authority
method: rational
settings:
  infiltration_m_s: 0.00002
return_period_years: 10
rainfall:
  - {duration_min: 5, intensity_l_s_ha: 300}
  - {duration_min: 10, intensity_l_s_ha: 200}
  - {duration_min: 15, intensity_l_s_ha: 160}
  - {duration_min: 30, intensity_l_s_ha: 100}
  - {duration_min: 60, intensity_l_s_ha: 60}
  - {duration_min: 120, intensity_l_s_ha: 36}
  - {duration_min: 360, intensity_l_s_ha: 15}
  - {duration_min: 1440, intensity_l_s_ha: 5}
runoff:
  ballast: 0.5
  formation: 0.6
  slope: 0.4
  paved: 0.9
  roof: 1.0
  grass: 0.2
  woodland: 0.1
  open_ground: 0.2
  water: 1.0
roughness:
  concrete: 0.013
  plastic: 0.011
  section_ditch: 0.035
  culvert: 0.013
entry_time_min: 5
drain_inflow_l_s_m: 0.002
sources:
  rainfall: {typical: true, note: Round values made up for this file}
"""

LIMITS = {
    "drainage.fill.max": (0.7, ""),
    "drainage.velocity.min": (0.5, "m/s"),
    "drainage.velocity.max": (4.0, "m/s"),
}

Json = dict[str, Any]


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- The numbers of a request and the token of a system -----------------------------------------------------


def rounded(name: str, value: Any) -> Any:
    """`value` as a request writes it: by its member's name to 1 mm, 0.01 m² or 1e-6, always a float."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return value
    if name == "area_m2":
        places = 2
    elif name in {"e", "n", "top", "invert", "invert_from", "invert_to", "s_from", "s_to"} or name.endswith(
        "_m"
    ):
        places = 3
    else:
        places = 6
    return round(float(value), places) + 0.0  # + 0.0 turns -0.0 into 0.0


def rounded_tree(node: Any, name: str = "") -> Any:
    if isinstance(node, dict):
        return {key: rounded_tree(value, key) for key, value in node.items()}
    if isinstance(node, list):
        return [rounded_tree(value, name) for value in node]
    return rounded(name, node)


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


COVERED = {
    "nodes": ("id", "kind", "e", "n", "top", "invert", "parameters"),
    "links": (
        *("id", "kind", "from", "to", "length_m", "invert_from", "invert_to"),
        *("material", "profile", "inflow_per_m"),
    ),
    "areas": ("receiver", "side", "class", "area_m2", "path_m", "drop_m", "cut_off", "s_from", "s_to"),
}
"""The members a token covers, by the list they stand in."""


def token(request: Json, system: Json) -> str:
    """The fingerprint of one system, in the parts case, limits, network and areas: README, "The token"."""
    ids = {*system["node_ids"], *system["link_ids"]}

    def rows(kind: str, key: str = "id") -> list[Json]:
        found = ({name: row[name] for name in COVERED[kind]} for row in request[kind] if row[key] in ids)
        return sorted(map(rounded_tree, found), key=canonical if key != "id" else lambda row: row["id"])

    limits = {
        name: {"unit": limit["unit"], "value": limit["value"]} for name, limit in request["limits"].items()
    }
    parts = (
        rounded_tree(limits),
        {"links": rows("links"), "nodes": rows("nodes")},
        rows("areas", "receiver"),
    )
    return "-".join([request["case"]["sha256"], *(sha256(canonical(part)) for part in parts)])


# --- The requests -------------------------------------------------------------------------------------------


class Draft:
    """One example's request in the making. Places are metres east and north of a made-up base point."""

    def __init__(self, example: str, title: str, language: str = "en") -> None:
        self.example = example
        self.title = title
        self.language = language
        self.nodes: list[Json] = []
        self.links: list[Json] = []
        self.areas: list[Json] = []

    def id(self, name: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"coypu/drainage_exchange/{self.example}/{name}"))

    def node(
        self,
        name: str,
        kind: str,
        place: tuple[float, float],
        top: float,
        invert: float,
        *,
        id: str | None = None,
        **parameters: float,
    ) -> str:
        node_id = id or self.id(name)
        self.nodes.append(
            {
                "id": node_id,
                "name": name,
                "kind": kind,
                "e": E0 + place[0],
                "n": N0 + place[1],
                "top": top,
                "invert": invert,
                "part": "" if kind == "joint" else part_hash(kind),
                "parameters": parameters,
            }
        )
        return node_id

    def link(
        self,
        name: str,
        kind: str,
        ends: tuple[str, str],
        length: float,
        inverts: tuple[float, float],
        material: str,
        profile: Json,
        *,
        id: str | None = None,
    ) -> str:
        link_id = id or self.id(name)
        self.links.append(
            {
                "id": link_id,
                "name": name,
                "kind": kind,
                "from": ends[0],
                "to": ends[1],
                "length_m": length,
                "invert_from": inverts[0],
                "invert_to": inverts[1],
                "material": material,
                "profile": profile,
                "inflow_per_m": kind == "drain",
            }
        )
        return link_id

    def area(
        self,
        receiver: str,
        surface: str,
        area_m2: float,
        way: tuple[float, float],
        *,
        side: str = "",
        stations: tuple[float, float] | None = None,
        cut_off: bool = False,
    ) -> None:
        """`way` is the longest way of the water to its receiver, and its fall."""
        self.areas.append(
            {
                "receiver": receiver,
                "side": side,
                "class": surface,
                "area_m2": area_m2,
                "path_m": way[0],
                "drop_m": way[1],
                "cut_off": cut_off,
                "s_from": stations[0] if stations else None,
                "s_to": stations[1] if stations else None,
            }
        )

    def systems(self) -> list[Json]:
        """The links joined by nodes, in the order of their first nodes."""
        groups: list[set[str]] = []
        for link in self.links:
            ends = {link["from"], link["to"]}
            joined = [group for group in groups if group & ends]
            groups = [group for group in groups if not group & ends] + [ends.union(*joined)]
        order = [node["id"] for node in self.nodes]
        out = []
        for group in sorted(groups, key=lambda ids: min(map(order.index, ids))):
            nodes = [node for node in self.nodes if node["id"] in group]
            links = [link for link in self.links if link["from"] in group]
            out.append(
                {
                    "token": "",
                    "outlet_id": outlets(nodes, links)[0],
                    "node_ids": [node["id"] for node in nodes],
                    "link_ids": [link["id"] for link in links],
                }
            )
        return out

    def request(self) -> Json:
        request = {
            "schema": REQUEST,
            "app": APP,
            "project": {
                "id": self.id("project"),
                "name": self.title,
                "variant_id": self.id("variant"),
                "variant": "A",
            },
            "request_id": self.id("request"),
            "crs": "EPSG:5514",
            "height_system": "EPSG:5705",
            "language": self.language,
            "case": {"sha256": sha256(CASE_TEXT), "text": CASE_TEXT},
            "limits": {
                name: {"value": value, "unit": unit, "source": "Made up for this file"}
                for name, (value, unit) in LIMITS.items()
            },
            "proposals_from": [pipe_part(200), pipe_part(300), pipe_part(400)],
            "systems": self.systems(),
            "nodes": self.nodes,
            "links": self.links,
            "areas": self.areas,
        }
        request = rounded_tree(request)
        for system in request["systems"]:
            system["token"] = token(request, system)
        return request


def outlets(nodes: list[Json], links: list[Json]) -> list[str]:
    """The ways out of a system; the first one names it: README, "Systems"."""
    entered = {link["to"] for link in links}
    return sorted(x["id"] for x in nodes if x["kind"] in {"outfall", "soakaway"} and x["id"] in entered)


def part_hash(name: str) -> str:
    """A stand-in for the hash of a part's definition: the examples name parts that no file holds."""
    return sha256(f"made-up part of the examples: {name}")


def pipe_part(diameter_mm: int) -> Json:
    name = f"example_pipe_{diameter_mm}"
    inner = diameter_mm / 1000.0
    return {
        "part": part_hash(name),
        "form": "pipe",
        "name": name,
        "material": "concrete",
        "parameters": {
            "inner_diameter_m": inner,
            "wall_m": 0.05,
            "trench_width_m": inner + 0.7,
            "bed_m": 0.1,
            "surround_m": 0.3,
        },
    }


def circle(diameter_m: float) -> Json:
    return {"shape": "circle", "diameter_m": diameter_m}


INLET = {
    "inner_width_m": 0.5,
    "inner_length_m": 0.5,
    "wall_m": 0.1,
    "base_m": 0.15,
    "sump_m": 0.0,
    "cover_m": 0.1,
}
MANHOLE = {"inner_diameter_m": 1.0, "wall_m": 0.12, "base_m": 0.2, "sump_m": 0.0, "cover_m": 0.2}


def one_pipe() -> Draft:
    draft = Draft("one_pipe", "One pipe with one paved area")
    inlet = draft.node("Inlet 1", "inlet", (0.0, 0.0), 201.5, 200.0, **INLET)
    outfall = draft.node("Outfall 1", "outfall", (50.0, 0.0), 200.2, 199.5)
    draft.link("Pipe 1", "pipe", (inlet, outfall), 50.0, (200.0, 199.5), "concrete", circle(0.3))
    draft.area(inlet, "paved", 1000.0, (40.0, 0.8))
    return draft


def three_pipes() -> Draft:
    draft = Draft("three_pipes", "Tři potrubí a dvě plochy", "cs")
    first = draft.node("Šachta 1", "manhole", (0.0, 60.0), 212.0, 210.0, **MANHOLE)
    second = draft.node("Šachta 2", "manhole", (0.0, -45.0), 211.6, 209.9, **MANHOLE)
    meeting = draft.node("Šachta 3", "manhole", (0.0, 0.0), 211.4, 209.4, **MANHOLE)
    outfall = draft.node("Výust", "outfall", (80.0, 0.0), 209.8, 209.0)
    draft.link("Potrubí 1", "pipe", (first, meeting), 60.0, (210.0, 209.4), "concrete", circle(0.4))
    draft.link("Potrubí 2", "pipe", (second, meeting), 45.0, (209.9, 209.45), "plastic", circle(0.3))
    draft.link("Potrubí 3", "pipe", (meeting, outfall), 80.0, (209.4, 209.0), "concrete", circle(0.5))
    draft.area(first, "paved", 3000.0, (60.0, 0.9))
    draft.area(second, "grass", 8000.0, (300.0, 6.0))
    return draft


def ditch_culvert() -> Draft:
    draft = Draft("ditch_culvert", "A ditch into a culvert")

    def on_track(distance: float) -> tuple[float, float]:
        return 0.6 * distance, 0.8 * distance

    ditch = draft.id("Ditch 1")
    pieces = f"{ditch}#1", f"{ditch}#2"
    start = draft.node("Ditch 1, start", "joint", on_track(0.0), 250.5, 250.0)
    cut = draft.node("", "joint", on_track(120.0), 250.0, 249.4, id=f"{ditch}@1")
    end = draft.node("Culvert 1, inlet", "joint", on_track(200.0), 249.88, 249.08)
    beyond = on_track(200.0)
    outfall = draft.node("Outfall 1", "outfall", (beyond[0] + 11.2, beyond[1] - 8.4), 249.74, 248.94)

    def ditch_profile(depth: float) -> Json:
        return {
            "shape": "trapezoid",
            "bottom_width_m": 0.4,
            "depth_m": depth,
            "slope_left": 1.5,
            "slope_right": 1.5,
        }

    draft.link(
        "Ditch 1",
        "section_ditch",
        (start, cut),
        120.0,
        (250.0, 249.4),
        "section_ditch",
        ditch_profile(0.5),
        id=pieces[0],
    )
    draft.link(
        "Ditch 1",
        "section_ditch",
        (cut, end),
        80.0,
        (249.4, 249.08),
        "section_ditch",
        ditch_profile(0.6),
        id=pieces[1],
    )
    culvert = {"shape": "rectangle", "width_m": 1.0, "height_m": 0.8}
    draft.link("Culvert 1", "culvert", (end, outfall), 14.0, (249.08, 248.94), "culvert", culvert)
    first, second = (1000.0, 1120.0), (1120.0, 1200.0)
    draft.area(pieces[0], "ballast", 420.0, (3.5, 0.3), side="R", stations=first)
    draft.area(pieces[0], "slope", 1200.0, (12.0, 6.0), side="R", stations=first)
    draft.area(pieces[0], "open_ground", 30000.0, (250.0, 9.0), side="R", stations=first, cut_off=True)
    draft.area(pieces[1], "ballast", 280.0, (3.5, 0.3), side="R", stations=second)
    draft.area(pieces[1], "formation", 120.0, (1.5, 0.06), side="R", stations=second)
    draft.area(pieces[1], "slope", 640.0, (10.0, 5.0), side="R", stations=second)
    return draft


def soakaway() -> Draft:
    draft = Draft("soakaway", "A drain into a soakaway")
    start = draft.node("Drain 1, start", "joint", (0.0, 0.0), 151.2, 150.0)
    manhole = draft.node("Manhole 1", "manhole", (80.0, 0.0), 151.1, 149.5, **MANHOLE)
    sink = draft.node(
        "Soakaway 1",
        "soakaway",
        (80.0, 20.0),
        151.0,
        148.0,
        length_m=12.0,
        width_m=2.5,
        depth_m=1.5,
        porosity=0.35,
    )
    drain = draft.link("Drain 1", "drain", (start, manhole), 80.0, (150.0, 149.6), "plastic", circle(0.2))
    draft.link("Pipe 1", "pipe", (manhole, sink), 20.0, (149.5, 149.3), "plastic", circle(0.2))
    stations = (500.0, 580.0)
    draft.area(drain, "ballast", 360.0, (4.5, 0.3), side="L", stations=stations)
    draft.area(drain, "formation", 480.0, (6.0, 0.24), side="L", stations=stations)
    return draft


def overloaded_pipe() -> Draft:
    draft = Draft("overloaded_pipe", "An overloaded pipe")
    inlet = draft.node("Inlet 1", "inlet", (0.0, 0.0), 101.2, 100.0, **INLET)
    outfall = draft.node("Outfall 1", "outfall", (0.0, 40.0), 100.3, 99.6)
    draft.link("Pipe 1", "pipe", (inlet, outfall), 40.0, (100.0, 99.6), "concrete", circle(0.15))
    draft.area(inlet, "paved", 1500.0, (50.0, 1.0))
    return draft


def missing_roughness() -> Draft:
    draft = Draft("missing_roughness", "Two systems, one without a roughness")
    inlet = draft.node("Inlet 1", "inlet", (0.0, 0.0), 301.4, 300.0, **INLET)
    outfall = draft.node("Outfall 1", "outfall", (30.0, 0.0), 300.1, 299.7)
    draft.link("Pipe 1", "pipe", (inlet, outfall), 30.0, (300.0, 299.7), "plastic", circle(0.3))
    draft.area(inlet, "roof", 600.0, (20.0, 0.4))

    start = draft.node("Ditch 1, start", "joint", (0.0, 100.0), 305.0, 304.6)
    sink = draft.node(
        "Soakaway 1",
        "soakaway",
        (60.0, 100.0),
        304.4,
        302.4,
        length_m=8.0,
        width_m=2.0,
        depth_m=1.5,
        porosity=0.35,
    )
    beyond = draft.node("Outfall 2", "outfall", (85.0, 100.0), 304.0, 303.6)
    profile = {
        "shape": "trapezoid",
        "bottom_width_m": 0.3,
        "depth_m": 0.4,
        "slope_left": 1.0,
        "slope_right": 1.5,
    }
    ditch = draft.link("Ditch 1", "ditch", (start, sink), 60.0, (304.6, 304.0), "grass", profile)
    draft.link("Overflow 1", "pipe", (sink, beyond), 25.0, (303.9, 303.6), "plastic", circle(0.2))
    draft.area(ditch, "slope", 900.0, (15.0, 6.0))
    return draft


DRAFTS: tuple[Callable[[], Draft], ...] = (
    one_pipe,
    three_pipes,
    ditch_culvert,
    soakaway,
    overloaded_pipe,
    missing_roughness,
)


# --- The calculation: README, "How the examples are computed" -----------------------------------------------


class UnsupportedError(ValueError):
    """A request the tool's simple method does not cover."""


class Case:
    def __init__(self, text: str) -> None:
        data = YAML(typ="safe").load(text)
        self.settings: Json = dict(data["settings"])
        self.rain = [(row["duration_min"] * 60.0, row["intensity_l_s_ha"] * 1e-7) for row in data["rainfall"]]
        self.runoff: dict[str, float] = data["runoff"]
        self.roughness: dict[str, float] = data["roughness"]
        self.entry_time = data["entry_time_min"] * 60.0
        self.drain_inflow = data["drain_inflow_l_s_m"] * 1e-3
        self.infiltration = float(self.settings["infiltration_m_s"])

    def intensity(self, duration: float) -> float:
        """Metres of rain a second for a duration in seconds: linear between rows, held beyond the ends."""
        if duration <= self.rain[0][0]:
            return self.rain[0][1]
        for (d0, i0), (d1, i1) in zip(self.rain, self.rain[1:], strict=False):
            if duration <= d1:
                return i0 + (i1 - i0) * (duration - d0) / (d1 - d0)
        return self.rain[-1][1]

    def time_of_entry(self, area: Json) -> float:
        """Kirpich's formula in seconds, at least the case's least time of entry."""
        path = area["path_m"]
        if path == 0.0:
            return self.entry_time
        slope = max(area["drop_m"] / path, MIN_ENTRY_SLOPE)
        return max(self.entry_time, 60.0 * 0.0195 * path**0.77 * slope**-0.385)


def height(profile: Json) -> float:
    return profile[
        {"circle": "diameter_m", "trapezoid": "depth_m", "rectangle": "height_m"}[profile["shape"]]
    ]


def wetted(profile: Json, depth: float) -> tuple[float, float]:
    """The wetted area and perimeter at a depth below the crown."""
    if profile["shape"] == "circle":
        diameter = profile["diameter_m"]
        angle = 2.0 * math.acos(1.0 - 2.0 * depth / diameter)
        return diameter**2 / 8.0 * (angle - math.sin(angle)), diameter * angle / 2.0
    if profile["shape"] == "rectangle":
        return profile["width_m"] * depth, profile["width_m"] + 2.0 * depth
    left, right = profile["slope_left"], profile["slope_right"]
    area = depth * (profile["bottom_width_m"] + 0.5 * (left + right) * depth)
    return area, profile["bottom_width_m"] + depth * (math.hypot(1.0, left) + math.hypot(1.0, right))


def full_section(link: Json) -> tuple[float, float]:
    """The area and the perimeter of the whole profile. A closed rectangle is wetted along its top as well."""
    profile = link["profile"]
    area, perimeter = wetted(profile, height(profile))
    if profile["shape"] == "rectangle" and link["kind"] in CLOSED_KINDS:
        perimeter += profile["width_m"]
    return area, perimeter


def manning(area: float, perimeter: float, slope: float, roughness: float) -> float:
    return area * (area / perimeter) ** (2.0 / 3.0) * math.sqrt(slope) / roughness if area > 0.0 else 0.0


def normal_depth(profile: Json, flow: float, slope: float, roughness: float) -> float:
    """The depth at which the profile carries `flow`, by halving. In a circle the search ends at 0.93 of the
    diameter: the flow rises up to there and passes the full one on the way."""
    low, high = 0.0, height(profile) * (0.93 if profile["shape"] == "circle" else 1.0)
    for _ in range(80):
        middle = 0.5 * (low + high)
        if manning(*wetted(profile, middle), slope, roughness) < flow:
            low = middle
        else:
            high = middle
    return 0.5 * (low + high)


class Calculation:
    def __init__(self, request: Json) -> None:
        self.request = request
        self.case = Case(request["case"]["text"])
        self.nodes = {node["id"]: node for node in request["nodes"]}
        self.links = {link["id"]: link for link in request["links"]}
        self.link_rows: list[Json] = []
        self.node_rows: list[Json] = []
        self.proposals: list[Json] = []

    def weighted(self, receivers: set[str]) -> float:
        return sum(
            area["area_m2"] * self.case.runoff[area["class"]]
            for area in self.request["areas"]
            if area["receiver"] in receivers
        )

    def system(self, system: Json) -> Json:
        links = [self.links[link_id] for link_id in system["link_ids"]]
        entry = {"token": system["token"], "outlet_id": system["outlet_id"]}
        lacking = [link for link in links if link["material"] not in self.case.roughness]
        if lacking:
            names = ", ".join(sorted({link["material"] for link in lacking}))
            error = message("error", [x["id"] for x in lacking], f"The case has no roughness for: {names}.")
            return entry | {"state": "failed", "messages": [error]}
        if len(outlets([self.nodes[node_id] for node_id in system["node_ids"]], links)) > 1:
            raise UnsupportedError("the system has more than one way out")
        messages = [
            message(
                "warning",
                [area["receiver"]],
                f"The area {area['class']} is cut off, so its true size is not known.",
            )
            for area in self.request["areas"]
            if area["cut_off"] and area["receiver"] in {*system["node_ids"], *system["link_ids"]}
        ]
        levels: dict[str, float] = {}
        extra: dict[str, Json] = {}
        done: dict[str, Json] = {}
        while len(done) < len(links):
            ready = [
                link
                for link in links
                if link["id"] not in done and all(x["id"] in done for x in links if x["to"] == link["from"])
            ]
            if not ready:
                raise UnsupportedError("the system has a loop")
            for link in ready:
                before = [done[x["id"]] for x in links if x["to"] == link["from"]]
                done[link["id"]] = self.link(link, before, levels, extra, messages)
        if len({link["from"] for link in links}) < len(links):
            raise UnsupportedError("water divides at a node")
        outlet = self.nodes[system["outlet_id"]]
        if outlet["kind"] == "soakaway":
            base = sum(row["base"] for row in done.values() if row["to"] == outlet["id"])
            extra[outlet["id"]] = self.soakaway(outlet, self.weighted({*system["node_ids"], *done}), base)
            levels[outlet["id"]] = extra[outlet["id"]].pop("level")
        self.link_rows += [done[link_id]["row"] for link_id in system["link_ids"]]
        self.node_rows += [
            {"id": node_id, "water_level": round(levels[node_id], 4), **extra.get(node_id, {})}
            for node_id in system["node_ids"]
        ]
        return entry | {"state": "done", "messages": messages}

    def link(
        self,
        link: Json,
        before: list[Json],
        levels: dict[str, float],
        extra: dict[str, Json],
        messages: list[Json],
    ) -> Json:
        case, profile = self.case, link["profile"]
        own = {link["from"], link["id"]}
        entries = [case.time_of_entry(area) for area in self.request["areas"] if area["receiver"] in own]
        duration = max([case.entry_time, *entries, *(row["leaves_after"] for row in before)])
        weighted = self.weighted(own) + sum(row["weighted"] for row in before)
        base = sum(row["base"] for row in before)
        if link["inflow_per_m"]:
            base += case.drain_inflow * link["length_m"]
        longest, flow = duration, case.intensity(duration) * weighted + base
        for row in before:  # a link never carries less than one above it
            if row["flow"] > flow:
                flow, duration = row["flow"], row["duration"]

        slope = (link["invert_from"] - link["invert_to"]) / link["length_m"]
        if slope <= 0.0:
            raise UnsupportedError("a link without a fall")
        roughness = case.roughness[link["material"]]
        section = full_section(link)
        capacity = manning(*section, slope, roughness)
        full = flow >= capacity
        if not full:
            depth = normal_depth(profile, flow, slope, roughness)
            velocity = flow / wetted(profile, depth)[0]
            upper, lower = link["invert_from"] + depth, link["invert_to"] + depth
        else:
            if link["kind"] not in CLOSED_KINDS or before or self.nodes[link["to"]]["kind"] != "outfall":
                raise UnsupportedError("only a single closed link into an outfall may be overloaded")
            depth = height(profile)
            lower = link["invert_to"] + depth
            top = self.nodes[link["from"]]["top"]
            upper = lower + link["length_m"] * slope * (flow / capacity) ** 2
            passed = flow
            text = "The pipe runs full and under pressure."
            if upper > top:
                upper = top
                passed = capacity * math.sqrt((top - lower) / (link["length_m"] * slope))
                spilled = duration * (flow - passed) ** 2 / flow
                extra[link["from"]] = {"spilled_m3": significant(spilled)}
                text = "The pipe is overloaded: water spills at its upper end."
            velocity = passed / section[0]
            messages.append(message("warning", [link["id"], link["from"]], text))
            self.propose(link, flow, slope)
        for node_id, level in ((link["from"], upper), (link["to"], lower)):
            levels[node_id] = max(level, levels.get(node_id, -math.inf))
        return {
            "to": link["to"],
            "weighted": weighted,
            "base": base,
            "flow": flow,
            "duration": duration,
            "leaves_after": longest + link["length_m"] / velocity,
            "row": {
                "id": link["id"],
                "flow_m3_s": significant(flow),
                "capacity_m3_s": significant(capacity),
                "velocity_m_s": significant(velocity),
                "depth_m": significant(depth),
                "fill": significant(depth / height(profile)),
                "full": full,
                "duration_min": significant(duration / 60.0),
            },
        }

    def soakaway(self, node: Json, weighted: float, base: float) -> Json:
        size = node["parameters"]
        bottom = size["length_m"] * size["width_m"]
        leaves = self.case.infiltration * bottom
        stored = max(0.0, *((i * weighted + base - leaves) * d for d, i in self.case.rain))
        room = bottom * size["depth_m"] * size["porosity"]
        kept = min(stored, room)
        row = {
            "level": node["invert"] + kept / (bottom * size["porosity"]),
            "storage_m3": significant(kept),
            "emptying_h": significant(kept / leaves / 3600.0),
        }
        if stored > room:
            row["spilled_m3"] = significant(stored - room)
        return row

    def propose(self, link: Json, flow: float, slope: float) -> None:
        """The first part of the request's list, from the smallest, that keeps the limit of the fill."""
        most = self.request["limits"]["drainage.fill.max"]["value"]
        parts = [part for part in self.request["proposals_from"] if part["form"] == link["kind"]]
        for part in sorted(parts, key=lambda part: part["parameters"]["inner_diameter_m"]):
            diameter = part["parameters"]["inner_diameter_m"]
            roughness = self.case.roughness[part["material"]]
            if flow >= manning(*wetted(circle(diameter), diameter), slope, roughness):
                continue
            fill = normal_depth(circle(diameter), flow, slope, roughness) / diameter
            if fill <= most:
                reason = f"Carries the flow at a fill of {fill:.2f}."
                self.proposals.append(
                    {"link_id": link["id"], "part": part["part"], "parameters": {}, "reason": reason}
                )
                return


def message(level: str, ids: list[str], text: str) -> Json:
    return {"level": level, "ids": ids, "text": text}


def significant(value: float) -> float:
    return float(f"{value:.6g}")


def answer(request: Json, example: str) -> Json:
    """The result of a request, from the request alone; `example` only names the calculation's file."""
    calculation = Calculation(request)
    systems = [calculation.system(system) for system in request["systems"]]
    return {
        "schema": RESULT,
        "app": TOOL,
        "method": {
            "name": "rational",
            "settings": {
                "time_of_entry": "kirpich",
                "infiltration_m_s": calculation.case.infiltration,
            },
        },
        "created": CREATED,
        "request_id": request["request_id"],
        "project": {"id": request["project"]["id"], "variant_id": request["project"]["variant_id"]},
        "calculation": {
            "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"coypu/drainage_exchange/{example}/calculation")),
            "name": request["project"]["name"],
            "file_name": "",
            "file_sha256": None,
        },
        "systems": systems,
        "links": calculation.link_rows,
        "nodes": calculation.node_rows,
        "messages": [],
        "proposals": calculation.proposals,
    }


# --- The files ----------------------------------------------------------------------------------------------


def text_of(value: Json) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def examples() -> dict[str, tuple[Json, Json]]:
    pairs = {}
    for make in DRAFTS:
        draft = make()
        request = draft.request()
        pairs[draft.example] = request, answer(json.loads(text_of(request)), draft.example)
    return pairs


def same(ours: Any, theirs: Any) -> bool:
    if isinstance(ours, dict) and isinstance(theirs, dict):
        return list(ours) == list(theirs) and all(same(ours[key], theirs[key]) for key in ours)
    if isinstance(ours, list) and isinstance(theirs, list):
        return len(ours) == len(theirs) and all(map(same, ours, theirs))
    if type(ours) is float and type(theirs) is float:
        return math.isclose(ours, theirs, rel_tol=RESULT_TOLERANCE)
    return type(ours) is type(theirs) and ours == theirs


def differences(folder: Path = EXAMPLES) -> list[str]:
    """What the files on disk do not share with the examples made now; empty when they agree."""
    problems = []
    pairs = examples()
    expected = {f"{name}.{kind}.json" for name in pairs for kind in ("request", "result")}
    found = {path.name for path in folder.iterdir()}
    problems += [f"{name}: missing" for name in sorted(expected - found)]
    problems += [f"{name}: not made by this tool" for name in sorted(found - expected)]
    for name, (request, result) in pairs.items():
        request_name, result_name = f"{name}.request.json", f"{name}.result.json"
        if request_name in found and (folder / request_name).read_bytes() != text_of(request).encode("utf-8"):
            problems.append(f"{request_name}: differs")
        if result_name in found and not same(
            json.loads((folder / result_name).read_text(encoding="utf-8")), result
        ):
            problems.append(f"{result_name}: differs")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--check", action="store_true", help="compare with the files on disk, write nothing")
    args = parser.parse_args(argv)
    if args.check:
        problems = differences()
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1 if problems else 0
    EXAMPLES.mkdir(parents=True, exist_ok=True)
    for name, pair in examples().items():
        for kind, value in zip(("request", "result"), pair, strict=True):
            (EXAMPLES / f"{name}.{kind}.json").write_text(text_of(value), encoding="utf-8", newline="\n")
    print(f"wrote {2 * len(DRAFTS)} files to {EXAMPLES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
