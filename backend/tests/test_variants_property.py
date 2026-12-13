"""T-167 (D17, D51, D52, D53; acceptance 9): a seeded random walk over variants, status, stages and
property sets.

Each walk is 500 random steps, with undo and redo. Each accepted command is replayed on a model of the
project that this module keeps apart from the server, and after every step the saved working copy must equal
the model. A refused command must be refused for the reason the model predicts and must leave the model
unchanged. The history cursor must equal its start plus the model's undo depth. At the end, undoing every
entry returns the starting file, redoing the same number returns the final one, and a reopened session shows
the same file again."""

from __future__ import annotations

import copy
import json
import random
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from test_variants import opened, project_file, server, server_url, wall_kind  # noqa: F401 (fixtures)

pytestmark = pytest.mark.usefixtures("wall_kind")

SEEDS = (11, 23, 47)
"""The seeds of the walk. Each is replayed the same way on every run. The first runs by default; the others
take minutes each and run with -m slow (T-200)."""
STEPS = 500
"""Random steps per seed, not counting the final undo and redo."""
STATUSES = ("existing", "new", "modified", "to_be_removed")
OPS = (
    "create",
    "create",
    "delete",
    "preferred",
    "note",
    "status",
    "status",
    "stage_create",
    "stage_create",
    "stage_reorder",
    "stage_delete",
    "set_stage",
    "set_stage",
    "props",
    "props",
    "undo",
    "redo",
)
"""The operations drawn at random, with the more common ones listed more than once."""


def read_working_copy(path: Path) -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    """The saved working copy as a model (variants by name with their rows, and the stages in order), and the
    ids of the same objects, which the commands take."""
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        variants = conn.execute("SELECT id, name, preferred, parent_id, note FROM variant").fetchall()
        names = {vid: name for vid, name, *_ in variants}
        stage_names = {sid: name for sid, name in conn.execute("SELECT id, name FROM stage")}
        model: dict[str, Any] = {"variants": {}, "stages": []}
        ids: dict[str, dict[str, str]] = {"variant": {}, "stage": {}, "row": {}}
        for vid, name, preferred, parent_id, note in variants:
            ids["variant"][name] = vid
            model["variants"][name] = {
                "preferred": bool(preferred),
                "note": note,
                "parent": names.get(parent_id) if parent_id else None,
                "rows": {},
            }
        rows = conn.execute(
            "SELECT id, variant_id, lineage, status, stage_id, props FROM entity WHERE variant_id IS NOT NULL"
        ).fetchall()
        for rid, vid, lineage, status, stage_id, props_text in rows:
            name = names[vid]
            model["variants"][name]["rows"][lineage] = {
                "status": status,
                "stage": stage_names.get(stage_id) if stage_id else None,
                "props": json.loads(props_text) if props_text is not None else None,
            }
            ids["row"][f"{name}|{lineage}"] = rid
        stages = conn.execute(
            'SELECT id, name, planned_start, planned_end, note, "order" FROM stage ORDER BY "order"'
        ).fetchall()
        assert [row[5] for row in stages] == list(range(len(stages))), "stage orders have gaps"
        for sid, name, start, end, note, _ in stages:
            ids["stage"][name] = sid
            model["stages"].append({"name": name, "start": start, "end": end, "note": note})
        return model, ids
    finally:
        conn.close()


def _difference(actual: dict[str, Any], expected: dict[str, Any]) -> str:
    """The first few differences between a saved working copy and the model, as text for a failure message."""
    found: list[str] = []
    for name in sorted(set(actual["variants"]) | set(expected["variants"])):
        got = actual["variants"].get(name)
        want = expected["variants"].get(name)
        if got is None or want is None:
            found.append(f"variant {name}: saved {got is not None}, model {want is not None}")
            continue
        for field in ("preferred", "note", "parent"):
            if got[field] != want[field]:
                found.append(f"variant {name} {field}: saved {got[field]!r}, model {want[field]!r}")
        for lineage in sorted(set(got["rows"]) | set(want["rows"])):
            if got["rows"].get(lineage) != want["rows"].get(lineage):
                found.append(
                    f"variant {name} row {lineage[:8]}: saved {got['rows'].get(lineage)}, "
                    f"model {want['rows'].get(lineage)}"
                )
    if actual["stages"] != expected["stages"]:
        found.append(f"stages: saved {actual['stages']}, model {expected['stages']}")
    return "; ".join(found[:6])


def _preferred(model: dict[str, Any]) -> str:
    return next(name for name, variant in model["variants"].items() if variant["preferred"])


def _row_keys(model: dict[str, Any]) -> list[tuple[str, str]]:
    return [(name, lineage) for name, variant in model["variants"].items() for lineage in variant["rows"]]


def _stage_used(model: dict[str, Any], stage_name: str) -> int:
    return sum(
        1
        for variant in model["variants"].values()
        for row in variant["rows"].values()
        if row["stage"] == stage_name
    )


def _random_date(rng: random.Random) -> str:
    return f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"


def _random_props(rng: random.Random, counter: int) -> dict[str, Any]:
    value: Any = rng.choice([f"text {counter}", counter, round(rng.uniform(-5, 5), 2), rng.random() < 0.5])
    props: dict[str, Any] = {"user": {f"k{rng.randint(0, 4)}": value}}
    if rng.random() < 0.5:
        props["classification"] = {"code": f"C{counter}"}
    return props


Planned = tuple[str, dict[str, Any], str | None, Callable[[dict[str, Any]], None] | None]
"""A command to send: its method, its params, the error code the model expects (None for success), and the
change it makes to the model when it succeeds."""


def _plan(
    op: str,
    rng: random.Random,
    model: dict[str, Any],
    ids: dict[str, dict[str, str]],
    context_id: str,
    counter: int,
) -> Planned:
    names = list(model["variants"])
    keys = _row_keys(model)
    stages = model["stages"]
    if op == "create":
        name = f"V{counter}"
        if rng.random() < 0.1:
            return "variant.create", {"name": "   "}, "E_BAD_PARAMS", None
        parent = rng.choice(names) if rng.random() < 0.5 else None
        params: dict[str, Any] = {"name": name}
        if parent is not None:
            params["parent_id"] = ids["variant"][parent]

        def make(state: dict[str, Any]) -> None:
            source = parent if parent is not None else _preferred(state)
            state["variants"][name] = {
                "preferred": False,
                "note": "",
                "parent": source,
                "rows": copy.deepcopy(state["variants"][source]["rows"]),
            }

        return "variant.create", params, None, make
    if op == "delete":
        target = rng.choice(names)
        refused = len(names) == 1 or model["variants"][target]["preferred"]

        def drop(state: dict[str, Any]) -> None:
            removed = state["variants"].pop(target)
            for variant in state["variants"].values():
                if variant["parent"] == target:
                    variant["parent"] = removed["parent"]

        return (
            "variant.delete",
            {"id": ids["variant"][target]},
            "E_BAD_PARAMS" if refused else None,
            None if refused else drop,
        )
    if op == "preferred":
        target = rng.choice(names)

        def prefer(state: dict[str, Any]) -> None:
            for name, variant in state["variants"].items():
                variant["preferred"] = name == target

        return "variant.set_preferred", {"id": ids["variant"][target]}, None, prefer
    if op == "note":
        target = rng.choice(names)
        text = f"note {counter}"

        def annotate(state: dict[str, Any]) -> None:
            state["variants"][target]["note"] = text

        return "variant.set_note", {"id": ids["variant"][target], "note": text}, None, annotate
    if op == "status" and keys:
        chosen = rng.sample(keys, k=min(len(keys), rng.randint(1, 2)))
        status = rng.choice(STATUSES)
        ids_param = [ids["row"][f"{name}|{lineage}"] for name, lineage in chosen]
        if rng.random() < 0.1:
            return "entity.set_status", {"ids": ids_param, "status": "removed"}, "E_BAD_PARAMS", None
        if rng.random() < 0.05:
            return (
                "entity.set_status",
                {"ids": ids_param + [context_id], "status": status},
                "E_BAD_PARAMS",
                None,
            )

        def restatus(state: dict[str, Any]) -> None:
            for name, lineage in chosen:
                state["variants"][name]["rows"][lineage]["status"] = status

        return "entity.set_status", {"ids": ids_param, "status": status}, None, restatus
    if op == "stage_create":
        name = f"S{counter}"
        start = _random_date(rng)
        end = _random_date(rng) if rng.random() < 0.7 else None
        if end is not None and end < start and rng.random() < 0.5:
            return (
                "stage.create",
                {"name": name, "planned_start": start, "planned_end": end},
                "E_BAD_PARAMS",
                None,
            )
        if end is not None and end < start:
            end = start
        params = {"name": name, "planned_start": start}
        if end is not None:
            params["planned_end"] = end

        def add(state: dict[str, Any]) -> None:
            state["stages"].append({"name": name, "start": start, "end": end, "note": ""})

        return "stage.create", params, None, add
    if op == "stage_reorder" and stages:
        order = [stage["name"] for stage in stages]
        rng.shuffle(order)
        if rng.random() < 0.1:
            return (
                "stage.reorder",
                {"ids": [ids["stage"][name] for name in order[:-1]]},
                "E_BAD_PARAMS",
                None,
            )

        def reorder(state: dict[str, Any]) -> None:
            by_name = {stage["name"]: stage for stage in state["stages"]}
            state["stages"] = [by_name[name] for name in order]

        return ("stage.reorder", {"ids": [ids["stage"][name] for name in order]}, None, reorder)
    if op == "stage_delete" and stages:
        target = rng.choice(stages)["name"]
        used = _stage_used(model, target)
        others = [stage["name"] for stage in stages if stage["name"] != target]
        if used and rng.random() < 0.3:
            return ("stage.delete", {"id": ids["stage"][target]}, "E_BAD_PARAMS", None)
        if used or rng.random() < 0.5:
            to = rng.choice(others + [None]) if others else None
            if used == 0 and to is None:
                params = {"id": ids["stage"][target], "reassign_to": None}
            else:
                params = {
                    "id": ids["stage"][target],
                    "reassign_to": ids["stage"][to] if to is not None else None,
                }
        else:
            to = None
            params = {"id": ids["stage"][target]}

        def retire(state: dict[str, Any]) -> None:
            for variant in state["variants"].values():
                for row in variant["rows"].values():
                    if row["stage"] == target:
                        row["stage"] = to
            state["stages"] = [stage for stage in state["stages"] if stage["name"] != target]

        return "stage.delete", params, None, retire
    if op == "set_stage" and keys:
        chosen = rng.sample(keys, k=min(len(keys), rng.randint(1, 3)))
        ids_param = [ids["row"][f"{name}|{lineage}"] for name, lineage in chosen]
        if stages and rng.random() < 0.85:
            target = rng.choice(stages)["name"]
            stage_param: str | None = ids["stage"][target]
        else:
            target = None
            stage_param = None
        if rng.random() < 0.05:
            return ("entity.set_stage", {"ids": ids_param, "stage_id": "no-such-stage"}, "E_NOT_FOUND", None)

        def assign(state: dict[str, Any]) -> None:
            for name, lineage in chosen:
                state["variants"][name]["rows"][lineage]["stage"] = target

        return "entity.set_stage", {"ids": ids_param, "stage_id": stage_param}, None, assign
    if op == "props" and keys:
        name, lineage = rng.choice(keys)
        rid = ids["row"][f"{name}|{lineage}"]
        if rng.random() < 0.1:
            return ("entity.set_props", {"id": rid, "props": {"user": {"bad key": 1}}}, "E_BAD_PARAMS", None)
        value = _random_props(rng, counter)

        def fill(state: dict[str, Any]) -> None:
            state["variants"][name]["rows"][lineage]["props"] = copy.deepcopy(value)

        return "entity.set_props", {"id": rid, "props": value}, None, fill
    return _plan("stage_create", rng, model, ids, context_id, counter)


@pytest.mark.parametrize(
    "seed", [SEEDS[0], *(pytest.param(seed, marks=pytest.mark.slow) for seed in SEEDS[1:])]
)
async def test_seeded_walk_matches_the_model_then_undoes_and_redoes_to_the_ends(
    server_url,  # noqa: F811
    tmp_path,
    seed,
):
    """Acceptance 9: 500 seeded steps, each checked against the model, then undo to the start and redo to
    the end, then a reopen. An operation that does not apply to the current state becomes a stage creation."""
    await _walk(server_url, tmp_path / f"seed{seed}", seed)


async def _walk(url: str, folder: Path, seed: int) -> None:
    folder.mkdir(parents=True)
    rng = random.Random(seed)
    path, context = await project_file(url, folder, walls=4, name="walk.coypub")
    async with opened(url, path) as client:
        await client.ok("s0", "project.save")
        model, ids = read_working_copy(path)
        initial = copy.deepcopy(model)
        start_cursor = (await client.ok("h-start", "history.list"))["cursor"]
        undo: list[dict[str, Any]] = []
        redo: list[dict[str, Any]] = []
        counter = 0
        accepted = 0
        refused = 0
        trail: list[str] = []
        for step in range(STEPS):
            counter += 1
            op = rng.choice(OPS)
            where = f"seed {seed} step {step} op {op}"
            if op == "undo":
                if undo:
                    redo.append(copy.deepcopy(model))
                    model = undo.pop()
                    reply, _ = await client.call(f"u{step}", "history.undo")
                    assert reply.type == "res", f"{where}: {reply.error}"
                    accepted += 1
                else:
                    reply, _ = await client.call(f"u{step}", "history.undo")
                    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS"), where
                    refused += 1
                    continue
            elif op == "redo":
                if redo:
                    undo.append(copy.deepcopy(model))
                    model = redo.pop()
                    reply, _ = await client.call(f"r{step}", "history.redo")
                    assert reply.type == "res", f"{where}: {reply.error}"
                    accepted += 1
                else:
                    reply, _ = await client.call(f"r{step}", "history.redo")
                    assert (reply.type, reply.error.code) == ("err", "E_BAD_PARAMS"), where
                    refused += 1
                    continue
            else:
                method, params, expect, mutate = _plan(op, rng, model, ids, context["alignment"], counter)
                reply, _ = await client.call(f"c{step}", method, params)
                if expect is None:
                    assert reply.type == "res", f"{where} ({method}): {reply.error}"
                    assert mutate is not None, where
                    before = copy.deepcopy(model)
                    mutate(model)
                    accepted += 1
                    if model != before:
                        undo.append(before)
                        redo.clear()
                else:
                    assert (reply.type, reply.error.code) == ("err", expect), f"{where} ({method})"
                    refused += 1
            trail.append(f"{step}:{op}")
            await client.ok(f"s{step}", "project.save")
            actual, ids = read_working_copy(path)
            assert actual == model, (
                f"{where}: working copy differs from the model: {_difference(actual, model)}; "
                f"recent operations: {trail[-8:]}"
            )
            listing = await client.ok(f"hc{step}", "history.list")
            assert listing["cursor"] == start_cursor + len(undo), (
                f"{where}: the history cursor is {listing['cursor']}, the model has {len(undo)} entries "
                f"after cursor {start_cursor}; recent operations: {trail[-8:]}"
            )
        assert accepted > 0 and refused > 0
        final = copy.deepcopy(model)

        undone = 0
        while undo:
            await client.ok("uu", "history.undo")
            undone += 1
            redo.append(copy.deepcopy(model))
            model = undo.pop()
            await client.ok("s-undo", "project.save")
            actual, _ = read_working_copy(path)
            assert actual == model, (
                f"seed {seed}: undo to the entry {len(undo)} differs: {_difference(actual, model)}"
            )
        assert model == initial, f"seed {seed}: undoing every entry missed the start"

        for _ in range(undone):
            await client.ok("rr", "history.redo")
            model = redo.pop()
            await client.ok("s-redo", "project.save")
            actual, _ = read_working_copy(path)
            assert actual == model, (
                f"seed {seed}: redo to the entry {len(redo)} differs: {_difference(actual, model)}"
            )
        assert model == final, f"seed {seed}: redoing every entry undone missed the end"

    async with opened(url, path) as reopened:
        await reopened.ok("s-reopen", "project.save")
    assert read_working_copy(path)[0] == final, f"seed {seed}: the reopened file differs from the model"
