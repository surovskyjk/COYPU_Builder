"""The drainage exchange files (T-336 part 1): the schemas, the worked examples, the token.

The hydraulics below are written apart from `tools/make_drainage_exchange.py`, from the README's words and by
other means: the wetted section by summing strips, the depth by a scan over them, volumes by time steps. The
token too is computed a second time.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import math
import re
import sys
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path

import numpy as np
import pytest
import yaml
from jsonschema import Draft202012Validator

REPO = Path(__file__).resolve().parents[2]
FOLDER = REPO / "shared" / "exchange" / "drainage"
NAMES = ("ditch_culvert", "missing_roughness", "one_pipe", "overloaded_pipe", "soakaway", "three_pipes")
AGREEMENT = 0.005


def read(name: str) -> dict:
    return json.loads((FOLDER / name).read_text(encoding="utf-8"))


def pair(name: str) -> tuple[dict, dict]:
    return read(f"examples/{name}.request.json"), read(f"examples/{name}.result.json")


REQUESTS = Draft202012Validator(read("request_1.schema.json"))
RESULTS = Draft202012Validator(read("result_1.schema.json"))
CASES = Draft202012Validator(read("case_1.schema.json"))


@pytest.fixture(scope="module")
def tool():
    spec = importlib.util.spec_from_file_location("exchange", REPO / "tools" / "make_drainage_exchange.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# --- The files


def test_the_folder_holds_the_pairs_as_the_tool_makes_them(tool):
    assert sorted(path.name for path in (FOLDER / "examples").iterdir()) == sorted(
        f"{name}.{kind}.json" for name in NAMES for kind in ("request", "result")
    )
    assert tool.differences() == []


def test_the_check_reports_a_changed_a_missing_and_a_foreign_file(tool, tmp_path):
    for path in (FOLDER / "examples").iterdir():
        (tmp_path / path.name).write_bytes(path.read_bytes())
    (tmp_path / "one_pipe.request.json").unlink()
    (tmp_path / "other.json").write_text("{}")
    changed = tmp_path / "soakaway.result.json"
    changed.write_text(changed.read_text(encoding="utf-8").replace('"done"', '"failed"'), encoding="utf-8")
    assert tool.differences(tmp_path) == [
        "one_pipe.request.json: missing",
        "other.json: not made by this tool",
        "soakaway.result.json: differs",
    ]


@pytest.mark.parametrize("validator", [REQUESTS, RESULTS, CASES])
def test_the_schemas_are_schemas(validator):
    Draft202012Validator.check_schema(validator.schema)


def undeclared(value, schema: dict, root: dict, where: str = "") -> list[str]:
    """Members a schema does not name. The schemas let them pass, so a misspelt one would go unseen."""
    if "$ref" in schema:
        return undeclared(value, root["$defs"][schema["$ref"].rsplit("/", 1)[1]], root, where)
    if "shape" in str(schema.get("oneOf", "")) and isinstance(value, dict):
        schema = next(s for s in schema["oneOf"] if s["properties"]["shape"]["const"] == value["shape"])
    if "anyOf" in schema and "properties" not in schema and isinstance(value, dict):
        schema = next(s for s in schema["anyOf"] if s.get("type") == "object")
    if isinstance(value, list):
        return [x for item in value for x in undeclared(item, schema.get("items", {}), root, where + "[]")]
    if not isinstance(value, dict):
        return []
    named, others = schema.get("properties", {}), schema.get("additionalProperties")
    found = []
    for key, member in value.items():
        if key in named or isinstance(others, dict):
            found += undeclared(member, named.get(key, others), root, f"{where}.{key}")
        else:
            found.append(f"{where}.{key}")
    return found


@pytest.mark.parametrize("name", NAMES)
def test_an_example_keeps_its_schemas_and_names_no_member_beyond_them(name):
    request, result = pair(name)
    case = yaml.safe_load(request["case"]["text"])
    for validator, value in ((REQUESTS, request), (RESULTS, result), (CASES, case)):
        assert [error.message for error in validator.iter_errors(value)] == []
        assert undeclared(value, validator.schema, validator.schema) == []


def outlets(system: dict, nodes: dict, links: dict) -> list[str]:
    """Every way out of a system, found as the README tells a calculation to find it."""
    entered = {links[link_id]["to"] for link_id in system["link_ids"]}
    return sorted(x for x in entered if nodes[x]["kind"] in {"outfall", "soakaway"})


@pytest.mark.parametrize("name", NAMES)
def test_an_example_is_whole(name):
    request, result = pair(name)
    nodes = {node["id"]: node for node in request["nodes"]}
    links = {link["id"]: link for link in request["links"]}
    assert len(nodes) == len(request["nodes"]) and len(links) == len(request["links"])
    assert sorted(x for system in request["systems"] for x in system["node_ids"]) == sorted(nodes)
    assert sorted(x for system in request["systems"] for x in system["link_ids"]) == sorted(links)
    for system in request["systems"]:
        assert system["outlet_id"] == outlets(system, nodes, links)[0]
    for link in links.values():
        a, b = nodes[link["from"]], nodes[link["to"]]
        assert math.dist((a["e"], a["n"]), (b["e"], b["n"])) == pytest.approx(link["length_m"], abs=2e-3)
        assert link["invert_from"] >= a["invert"] and link["invert_to"] >= b["invert"]
    assert {area["receiver"] for area in request["areas"]} <= {*nodes, *links}
    assert request["case"]["sha256"] == hashlib.sha256(request["case"]["text"].encode()).hexdigest()

    assert result["request_id"] == request["request_id"]
    assert result["project"] == {key: request["project"][key] for key in ("id", "variant_id")}
    for ours, theirs in zip(result["systems"], request["systems"], strict=True):
        assert (ours["token"], ours["outlet_id"]) == (theirs["token"], theirs["outlet_id"])
    done = [
        asked
        for asked, answered in zip(request["systems"], result["systems"], strict=True)
        if answered["state"] == "done"
    ]
    assert [row["id"] for row in result["links"]] == [x for system in done for x in system["link_ids"]]
    assert [row["id"] for row in result["nodes"]] == [x for system in done for x in system["node_ids"]]
    parts = {part["part"] for part in request["proposals_from"]}
    for proposal in result["proposals"]:
        assert proposal["part"] in parts and proposal["link_id"] in links


def test_the_examples_show_what_the_readme_says():
    requests = {name: pair(name)[0] for name in NAMES}
    ditch = requests["ditch_culvert"]
    first, second, culvert = ditch["links"]
    whole = first["id"].removesuffix("#1")
    assert second["id"] == f"{whole}#2"
    assert first["to"] == second["from"] == f"{whole}@1"
    assert [link["kind"] for link in ditch["links"]] == ["section_ditch", "section_ditch", "culvert"]
    assert culvert["profile"]["shape"] == "rectangle"
    assert [link["material"] for link in ditch["links"]] == [link["kind"] for link in ditch["links"]]
    assert any(area["cut_off"] for area in ditch["areas"])
    assert any(link["inflow_per_m"] for link in requests["soakaway"]["links"])
    assert requests["three_pipes"]["language"] == "cs"
    text = (FOLDER / "README.md").read_text(encoding="utf-8")
    assert set(
        re.findall(r"^\| `(\w+)` \| .*(?:pipe|ditch|drain)", text.split("## The examples")[1], re.M)
    ) == set(NAMES)


def test_a_missing_roughness_fails_its_system_alone():
    request, result = pair("missing_roughness")
    nodes = {node["id"]: node for node in request["nodes"]}
    links = {link["id"]: link for link in request["links"]}
    roughness = yaml.safe_load(request["case"]["text"])["roughness"]
    good, bad = result["systems"]
    assert (good["state"], bad["state"]) == ("done", "failed")
    lacking = [link["id"] for link in links.values() if link["material"] not in roughness]
    (error,) = bad["messages"]
    assert (error["level"], error["ids"]) == ("error", lacking) and "grass" in error["text"]
    assert lacking[0] in request["systems"][1]["link_ids"]
    ways_out = outlets(request["systems"][1], nodes, links)
    assert {nodes[node_id]["kind"] for node_id in ways_out} == {"soakaway", "outfall"}


# --- What the schemas refuse


def set_at(value: dict, path: tuple, member) -> dict:
    changed = copy.deepcopy(value)
    place = changed
    for key in path[:-1]:
        place = place[key]
    if member is KeyError:
        del place[path[-1]]
    else:
        place[path[-1]] = member
    return changed


@pytest.mark.parametrize(
    ("path", "member"),
    [
        (("schema",), "coypu/drainage_request/2"),
        (("project", "id"), "not-an-id"),
        (("nodes", 0, "invert"), None),
        (("nodes", 0, "invert"), "200"),
        (("nodes", 0, "top"), KeyError),
        (("links", 0, "length_m"), 0.0),
        (("links", 0, "kind"), "canal"),
        (("links", 0, "profile"), {"shape": "circle", "width_m": 1.0}),
        (("links", 0, "profile"), {"shape": "egg", "diameter_m": 1.0}),
        (("links", 0, "inflow_per_m"), 0.002),
        (("links", 0, "material"), ""),
        (("proposals_from", 0, "material"), ""),
        (("proposals_from", 0, "form"), "canal"),
        (("nodes", 0, "kind"), "pump"),
        (("systems", 0, "outlet_id"), KeyError),
        (("systems", 0, "token"), "0" * 64),
        (("areas", 0, "class"), "tarmac"),
        (("areas", 0, "area_m2"), -1.0),
        (("systems", 0, "token"), "ABC"),
        (("systems",), []),
    ],
)
def test_the_request_schema_refuses(path, member):
    request = pair("one_pipe")[0]
    assert REQUESTS.is_valid(request)
    assert not REQUESTS.is_valid(set_at(request, path, member))


def test_the_request_schema_wants_the_size_of_a_soakaway():
    request = pair("soakaway")[0]
    index = next(i for i, node in enumerate(request["nodes"]) if node["kind"] == "soakaway")
    for name in ("length_m", "width_m", "depth_m", "porosity"):
        assert not REQUESTS.is_valid(set_at(request, ("nodes", index, "parameters", name), KeyError))


@pytest.mark.parametrize(
    ("path", "member"),
    [
        (("schema",), "coypu/drainage_request/1"),
        (("links", 0, "fill"), -0.01),
        (("links", 0, "fill"), "0.5"),
        (("links", 0, "full"), 1),
        (("links", 0, "id"), "x"),
        (("links", 0, "capacity_m3_s"), KeyError),
        (("nodes", 0, "water_level"), None),
        (("nodes", 0, "spilled_m3"), -1.0),
        (("systems", 0, "state"), "ok"),
        (("systems", 0, "state"), "failed"),
        (("systems", 0, "outlet_id"), KeyError),
        (("systems", 0, "messages", 0, "level"), "fatal"),
        (("calculation", "file_name"), "folder/a.file"),
        (("calculation", "file_name"), "folder\\a.file"),
        (("calculation", "file_name"), ".."),
        (("calculation", "file_name"), "C:a.file"),
        (("calculation", "file_name"), "a.file."),
        (("calculation", "file_sha256"), ""),
        (("created",), "2026-12-26"),
        (("proposals", 0, "link_id"), KeyError),
        (("proposals", 0, "node_id"), "3cae9e2c-eb23-5604-adee-ea031ef48dde"),
    ],
)
def test_the_result_schema_refuses(path, member):
    result = pair("overloaded_pipe")[1]
    assert RESULTS.is_valid(result)
    assert not RESULTS.is_valid(set_at(result, path, member))


@pytest.mark.parametrize("name", ["", "a", "calculation 1.v2.file", "Výpočet.file"])
def test_the_result_schema_takes_a_plain_file_name(name):
    assert RESULTS.is_valid(set_at(pair("one_pipe")[1], ("calculation", "file_name"), name))


def example_case() -> dict:
    return yaml.safe_load(pair("one_pipe")[0]["case"]["text"])


@pytest.mark.parametrize(
    ("path", "member"),
    [
        (("schema",), "coypu/drainage_case/2"),
        (("name",), "Two words"),
        (("method",), ""),
        (("settings", "infiltration_m_s"), None),
        (("rainfall",), None),
        (("rainfall", 0, "duration_min"), 0),
        (("rainfall", 0, "intensity_l_s_ha"), "300"),
        (("rainfall", 0, "intensity_l_s_ha"), KeyError),
        (("runoff", "tarmac"), 0.9),
        (("runoff", "paved"), 1.1),
        (("roughness", "concrete"), 0),
        (("entry_time_min",), -1),
        (("sources", "rainfall"), {"note": "neither a reference nor typical"}),
        (("sources", "rainfall"), {"typical": False}),
        *(((key,), KeyError) for key in ("schema", "name", "method", "settings", "rainfall", "runoff")),
        *(((key,), KeyError) for key in ("roughness", "entry_time_min", "drain_inflow_l_s_m")),
    ],
)
def test_the_case_schema_refuses(path, member):
    assert not CASES.is_valid(set_at(example_case(), path, member))


@pytest.mark.parametrize(
    ("path", "member"),
    [
        (("rainfall",), []),
        (("runoff",), {}),
        (("roughness",), {}),
        (("settings",), {}),
        (("sources", "rainfall"), "A text"),
        (("sources", "rainfall"), {"ref": "A text"}),
        *(((key,), KeyError) for key in ("title", "return_period_years", "sources")),
    ],
)
def test_the_case_schema_takes(path, member):
    assert CASES.is_valid(set_at(example_case(), path, member))


def test_the_fixed_values_are_the_same_wherever_they_stand():
    areas = REQUESTS.schema["properties"]["areas"]["items"]["properties"]
    assert CASES.schema["properties"]["runoff"]["propertyNames"]["enum"] == areas["class"]["enum"]
    assert REQUESTS.schema["$defs"]["token"] == RESULTS.schema["$defs"]["token"]


def test_the_schemas_know_the_kinds_the_network_has():
    from coypu_design.drainage.network import LINK_KINDS, NODE_KINDS
    from coypu_design.drainage.schema import FORMS

    members = REQUESTS.schema["properties"]
    assert set(members["nodes"]["items"]["properties"]["kind"]["enum"]) == set(NODE_KINDS)
    assert set(members["links"]["items"]["properties"]["kind"]["enum"]) == set(LINK_KINDS)
    assert set(members["proposals_from"]["items"]["properties"]["form"]["enum"]) == set(FORMS)


def test_unknown_members_pass_and_a_node_says_only_what_applies():
    request, result = pair("one_pipe")
    assert REQUESTS.is_valid({**request, "later": 1})
    assert RESULTS.is_valid({**result, "later": 1})
    assert RESULTS.is_valid(set_at(result, ("nodes", 0), {"id": result["nodes"][0]["id"]}))


# --- The token

PARTS = ("case", "limits", "network", "areas")


def places_of(name: str) -> str:
    if name == "area_m2":
        return "0.01"
    lengths = {"e", "n", "top", "invert", "invert_from", "invert_to", "s_from", "s_to"}
    return "0.001" if name in lengths or name.endswith("_m") else "0.000001"


def written(value, name: str = "") -> str:
    """The canonical text by the README's rules, written out by hand."""
    if isinstance(value, dict):
        return "{" + ",".join(f'"{key}":{written(value[key], key)}' for key in sorted(value)) + "}"
    if isinstance(value, list):
        return "[" + ",".join(written(item, name) for item in value) + "]"
    if value is None or isinstance(value, bool):
        return {None: "null", True: "true", False: "false"}[value]
    if isinstance(value, str):
        return f'"{value}"'
    return repr(float(Decimal(value).quantize(Decimal(places_of(name)), ROUND_HALF_EVEN)) or 0.0)


def second_token(request: dict, system: dict) -> str:
    ids = {*system["node_ids"], *system["link_ids"]}

    def rows(kind: str, *without: str) -> str:
        chosen = sorted((row for row in request[kind] if row["id"] in ids), key=lambda row: row["id"])
        return written([{k: v for k, v in row.items() if k not in without} for row in chosen])

    areas = sorted(written(area) for area in request["areas"] if area["receiver"] in ids)
    limits = {k: {"unit": v["unit"], "value": v["value"]} for k, v in request["limits"].items()}
    network = f'{{"links":{rows("links", "name")},"nodes":{rows("nodes", "name", "part")}}}'
    texts = written(limits), network, f"[{','.join(areas)}]"
    hashes = [hashlib.sha256(text.encode("utf-8")).hexdigest() for text in texts]
    return "-".join([request["case"]["sha256"], *hashes])


@pytest.mark.parametrize("name", NAMES)
def test_the_token_is_what_the_readme_says(tool, name):
    request = pair(name)[0]
    for system in request["systems"]:
        assert system["token"] == second_token(request, system) == tool.token(request, system)


@pytest.fixture
def two_systems() -> dict:
    """Two examples in one request. They share the case and the limits."""
    first, second = pair("three_pipes")[0], pair("soakaway")[0]
    return first | {kind: first[kind] + second[kind] for kind in ("systems", "nodes", "links", "areas")}


def add(amount: float):
    return lambda value: value + amount


@pytest.mark.parametrize(
    ("path", "change", "changed"),
    [
        (("nodes", 0, "invert"), add(0.002), [True, False]),
        (("links", 0, "invert_to"), add(0.002), [True, False]),
        (("links", -1, "length_m"), add(0.002), [False, True]),
        (("links", 0, "material"), lambda _: "plastic", [True, False]),
        (("areas", 0, "area_m2"), add(0.02), [True, False]),
        (("areas", -1, "class"), lambda _: "slope", [False, True]),
        (("case", "sha256"), lambda value: value[::-1], [True, True]),
        (("limits", "drainage.fill.max", "value"), add(0.05), [True, True]),
        (("nodes", 0, "invert"), add(1e-7), [False, False]),
        (("nodes", 0, "invert"), add(0.0004), [False, False]),
        (("nodes", 0, "invert"), add(0.0006), [True, False]),
        (("areas", 0, "area_m2"), add(0.004), [False, False]),
        (("areas", 0, "area_m2"), add(0.006), [True, False]),
        (("nodes", -1, "parameters", "porosity"), add(4e-7), [False, False]),
        (("nodes", -1, "parameters", "porosity"), add(2e-6), [False, True]),
        (("nodes", 0, "e"), add(1e-7), [False, False]),
        (("areas", 0, "area_m2"), add(1e-7), [False, False]),
        (("nodes", 0, "name"), lambda _: "Renamed", [False, False]),
        (("links", 0, "name"), lambda _: "Renamed", [False, False]),
        (("nodes", 0, "part"), lambda _: "0" * 64, [False, False]),
        (("project", "name"), lambda _: "Renamed", [False, False]),
        (("limits", "drainage.fill.max", "source"), lambda _: "Another", [False, False]),
        (("nodes",), lambda rows: rows[::-1], [False, False]),
        (("links",), lambda rows: rows[::-1], [False, False]),
        (("areas",), lambda rows: rows[::-1], [False, False]),
    ],
)
def test_the_token_changes_with_what_matters_and_with_nothing_else(tool, two_systems, path, change, changed):
    value = two_systems
    for key in path:
        value = value[key]
    edited = set_at(two_systems, path, change(value))
    for make in (tool.token, second_token):
        tokens = [make(edited, system) for system in edited["systems"]]
        parts = [
            {
                part
                for part, a, b in zip(PARTS, new.split("-"), old["token"].split("-"), strict=True)
                if a != b
            }
            for new, old in zip(tokens, two_systems["systems"], strict=True)
        ]
        own = {"case": "case", "limits": "limits", "areas": "areas"}.get(path[0], "network")
        assert parts == [{own} if differs else set() for differs in changed]


def test_a_member_added_later_is_not_in_the_token(tool, two_systems):
    for kind in ("nodes", "links", "areas"):
        two_systems[kind][0]["later"] = 1.0
    for system in two_systems["systems"]:
        assert tool.token(two_systems, system) == system["token"]


# --- The numbers, a second time

CLOSED = {"pipe", "drain", "culvert"}


def width_at(profile: dict, heights: np.ndarray) -> np.ndarray:
    if profile["shape"] == "circle":
        radius = profile["diameter_m"] / 2
        return 2 * np.sqrt(np.maximum(radius**2 - (heights - radius) ** 2, 0.0))
    if profile["shape"] == "rectangle":
        return np.full_like(heights, profile["width_m"])
    return profile["bottom_width_m"] + (profile["slope_left"] + profile["slope_right"]) * heights


def walls_per_height(profile: dict, heights: np.ndarray) -> np.ndarray:
    if profile["shape"] == "circle":
        radius = profile["diameter_m"] / 2
        return 2 * radius / np.sqrt(np.maximum(radius**2 - (heights - radius) ** 2, 1e-300))
    if profile["shape"] == "rectangle":
        return np.full_like(heights, 2.0)
    return np.full_like(
        heights, sum(math.sqrt(1 + profile[side] ** 2) for side in ("slope_left", "slope_right"))
    )


class Curve:
    """Area and flow over the depth, summed over thin strips from the bottom up."""

    def __init__(self, profile: dict, kind: str, slope: float, roughness: float) -> None:
        self.height = profile.get("diameter_m") or profile.get("height_m") or profile["depth_m"]
        strips = 200_000
        middles = (np.arange(strips) + 0.5) * self.height / strips
        self.depths = (np.arange(strips) + 1.0) * self.height / strips
        self.areas = np.cumsum(width_at(profile, middles)) * self.height / strips
        bottom = {
            "circle": 0.0,
            "rectangle": profile.get("width_m"),
            "trapezoid": profile.get("bottom_width_m"),
        }
        wetted = (
            bottom[profile["shape"]] + np.cumsum(walls_per_height(profile, middles)) * self.height / strips
        )
        self.flows = np.sqrt(slope) / roughness * self.areas ** (5 / 3) / wetted ** (2 / 3)
        lid = profile["width_m"] if profile["shape"] == "rectangle" and kind in CLOSED else 0.0
        self.full_area = self.areas[-1]
        self.capacity = (
            math.sqrt(slope) / roughness * self.full_area ** (5 / 3) / (wetted[-1] + lid) ** (2 / 3)
        )

    def depth_and_area(self, flow: float) -> tuple[float, float]:
        first = int(np.argmax(self.flows >= flow))
        return float(self.depths[first]), float(self.areas[first])


def spill_by_steps(flow: float, passed: float, duration: float) -> float:
    times = np.linspace(0.0, 2 * duration, 200_001)
    inflow = flow * (1 - np.abs(times / duration - 1))
    return float(np.sum(np.maximum(inflow - passed, 0.0)) * (times[1] - times[0]))


def recompute(request: dict) -> tuple[dict, dict]:
    case = yaml.safe_load(request["case"]["text"])
    minutes = [row["duration_min"] for row in case["rainfall"]]
    litres = [row["intensity_l_s_ha"] for row in case["rainfall"]]
    nodes = {node["id"]: node for node in request["nodes"]}
    into: dict[str, list[dict]] = {node_id: [] for node_id in nodes}
    for link in request["links"]:
        into[link["to"]].append(link)

    def effective_hectares(ids: set[str]) -> float:
        areas = [area for area in request["areas"] if area["receiver"] in ids]
        return sum(area["area_m2"] / 1e4 * case["runoff"][area["class"]] for area in areas)

    def entry(area: dict) -> float:
        slope = max(area["drop_m"] / area["path_m"], 0.001)
        return max(case["entry_time_min"], 0.0195 * area["path_m"] ** 0.77 / slope**0.385)

    def above(link: dict) -> set[str]:
        ids = {link["id"], link["from"]}
        for upper in into[link["from"]]:
            ids |= above(upper)
        return ids

    def drained(ids: set[str]) -> float:
        """Litres a second that enter the drains among `ids`."""
        lengths = [
            link["length_m"] for link in request["links"] if link["id"] in ids and link["inflow_per_m"]
        ]
        return case["drain_inflow_l_s_m"] * sum(lengths)

    rows: dict[str, dict] = {}
    levels: dict[str, list[float]] = {node_id: [] for node_id in nodes}
    points: dict[str, dict] = {node_id: {} for node_id in nodes}

    def solve(link: dict) -> dict:
        if link["id"] in rows:
            return rows[link["id"]]
        uppers = [solve(upper) for upper in into[link["from"]]]
        ids = above(link)
        own = [entry(a) for a in request["areas"] if a["receiver"] in {link["id"], link["from"]}]
        time = max([case["entry_time_min"], *own, *(upper["out"] for upper in uppers)])
        rain = float(np.interp(time, minutes, litres))
        flow, duration = (rain * effective_hectares(ids) + drained(ids)) / 1000, time
        for upper in uppers:
            if upper["flow_m3_s"] > flow:
                flow, duration = upper["flow_m3_s"], upper["duration_min"]
        fall = link["invert_from"] - link["invert_to"]
        curve = Curve(
            link["profile"], link["kind"], fall / link["length_m"], case["roughness"][link["material"]]
        )
        full = flow >= curve.capacity
        if full:
            depth, passed = curve.height, flow
            outlet = link["invert_to"] + depth
            head = outlet + fall * (flow / curve.capacity) ** 2
            top = nodes[link["from"]]["top"]
            if head > top:
                head, passed = top, curve.capacity * math.sqrt((top - outlet) / fall)
                points[link["from"]]["spilled_m3"] = spill_by_steps(flow, passed, duration * 60)
            velocity = passed / curve.full_area
            levels[link["from"]].append(head)
        else:
            depth, area = curve.depth_and_area(flow)
            velocity = flow / area
            levels[link["from"]].append(link["invert_from"] + depth)
        levels[link["to"]].append(link["invert_to"] + depth)
        rows[link["id"]] = {
            "flow_m3_s": flow,
            "capacity_m3_s": curve.capacity,
            "velocity_m_s": velocity,
            "depth_m": depth,
            "fill": depth / curve.height,
            "full": full,
            "duration_min": duration,
            "out": time + link["length_m"] / velocity / 60,
        }
        return rows[link["id"]]

    for system in request["systems"]:
        own = [link for link in request["links"] if link["id"] in system["link_ids"]]
        if any(link["material"] not in case["roughness"] for link in own):
            for node_id in system["node_ids"]:
                del points[node_id]
            continue
        for link in own:
            solve(link)
    for node in (nodes[node_id] for node_id in points):
        if node["kind"] != "soakaway":
            points[node["id"]]["water_level"] = max(levels[node["id"]])
            continue
        size = node["parameters"]
        bottom = size["length_m"] * size["width_m"]
        everything = {*nodes, *rows}
        leaves = case["settings"]["infiltration_m_s"] * bottom
        most = 0.0
        for duration, rain in zip(minutes, litres, strict=True):
            comes = (rain * effective_hectares(everything) + drained(everything)) / 1000
            steps = np.full(1000, (comes - leaves) * duration * 60 / 1000)
            most = max(most, float(np.cumsum(steps)[-1]))
        assert most < bottom * size["depth_m"] * size["porosity"], "the example's soakaway does not spill"
        points[node["id"]] = {
            "water_level": node["invert"] + most / bottom / size["porosity"],
            "storage_m3": most,
            "emptying_h": most / leaves / 3600,
        }
    return rows, points


@pytest.mark.parametrize("name", NAMES)
def test_a_second_calculation_agrees(name):
    request, result = pair(name)
    links, nodes = recompute(request)
    inverts = {node["id"]: node["invert"] for node in request["nodes"]}
    assert {row["id"] for row in result["links"]} == set(links)
    assert {row["id"] for row in result["nodes"]} == set(nodes)
    for row in result["links"]:
        ours = links[row["id"]]
        assert row["full"] is bool(ours["full"])
        for member in ("flow_m3_s", "capacity_m3_s", "velocity_m_s", "depth_m", "fill", "duration_min"):
            assert row[member] == pytest.approx(ours[member], rel=AGREEMENT), member
    for row in result["nodes"]:
        ours = nodes[row["id"]]
        assert set(row) == {"id", *ours}
        for member, value in ours.items():
            # A level is compared above the node's invert: 0.5 % of 200 m would prove nothing.
            base = inverts[row["id"]] if member == "water_level" else 0.0
            assert row[member] - base == pytest.approx(value - base, rel=AGREEMENT), member


def test_the_readme_names_every_limit_and_parameter_of_the_examples():
    text = (FOLDER / "README.md").read_text(encoding="utf-8")
    for name in NAMES:
        request = pair(name)[0]
        parameters = [x["parameters"] for x in request["nodes"] + request["proposals_from"]]
        for member in {*request["limits"], *(key for row in parameters for key in row)}:
            assert f"`{member}`" in text


def test_the_examples_cover_the_cases_the_specification_names():
    results = {name: pair(name)[1] for name in NAMES}
    times = [row["duration_min"] for row in results["three_pipes"]["links"]]
    assert times[0] < times[1] < times[2]
    pipe = results["overloaded_pipe"]["links"][0]
    assert pipe["full"] and pipe["fill"] == 1.0 and pipe["flow_m3_s"] > pipe["capacity_m3_s"]
    assert results["overloaded_pipe"]["nodes"][0]["spilled_m3"] > 0.0
    assert results["overloaded_pipe"]["proposals"]
    assert not any(
        row["full"] for name in NAMES if name != "overloaded_pipe" for row in results[name]["links"]
    )


def test_a_proposed_pipe_carries_the_flow():
    request, result = pair("overloaded_pipe")
    parts = {part["part"]: part for part in request["proposals_from"]}
    for proposal in result["proposals"]:
        link = next(link for link in request["links"] if link["id"] == proposal["link_id"])
        part = parts[proposal["part"]]
        link["material"] = part["material"]
        link["profile"]["diameter_m"] = part["parameters"]["inner_diameter_m"]
    row = next(iter(recompute(request)[0].values()))
    assert not row["full"] and row["fill"] <= request["limits"]["drainage.fill.max"]["value"]
