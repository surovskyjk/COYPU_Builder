"""T-231 A, contract 1 and criteria 1 and 8: the id source of `kernel.ids`. A seeded source gives the same ids
for the same seed, history position, method and params; a different method or position gives new ids; random
mode keeps its form; a worker thread and a process job carry the seed. A grep fixes which sites still call
`uuid4` and why."""

from __future__ import annotations

import contextvars
import dataclasses
import hashlib
import json
import re
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from coypu_kernel import ids
from coypu_kernel.ids import (
    IdOutsideScopeError,
    method_scope,
    new_id,
    scope_handoff,
    seeded_source,
    use_id_source,
)

BACKEND = Path(__file__).resolve().parents[1]
PARAMS = {"name": "Kralupy design", "pis": [1, 2]}


def _mint(count: int) -> list[uuid.UUID]:
    return [new_id() for _ in range(count)]


def _in_method(source, cursor: int, method: str, params: dict, count: int) -> list[uuid.UUID]:
    with use_id_source(source), method_scope(cursor, method, params):
        return _mint(count)


def test_the_same_seed_method_position_and_params_give_the_same_ids():
    first = _in_method(seeded_source("recipe text"), 4, "design.create", PARAMS, 3)
    again = _in_method(seeded_source("recipe text"), 4, "design.create", PARAMS, 3)
    assert first == again
    assert len(set(first)) == 3


def test_a_second_command_with_the_same_params_restarts_its_count():
    """The counter of ids is per command: a command run again at the same position starts from index 0."""
    source = seeded_source("seed")
    assert _in_method(source, 4, "design.create", PARAMS, 2) == _in_method(
        source, 4, "design.create", PARAMS, 2
    )


def test_a_different_method_or_position_gives_new_ids():
    source = seeded_source("seed")
    base = _in_method(source, 4, "design.create", PARAMS, 2)
    assert set(base).isdisjoint(_in_method(source, 4, "design.derive", PARAMS, 2))
    assert set(base).isdisjoint(_in_method(source, 5, "design.create", PARAMS, 2))
    assert set(base).isdisjoint(_in_method(source, 4, "design.create", {"name": "other"}, 2))


def test_another_seed_gives_other_ids():
    assert _in_method(seeded_source("a"), 0, "m", {}, 2) != _in_method(seeded_source("b"), 0, "m", {}, 2)


def test_the_seeded_ids_follow_the_documented_formula():
    namespace = uuid.UUID(bytes=hashlib.sha256(b"seed").digest()[:16])
    digest = hashlib.sha256(("design.create" + ids.canonical_params(PARAMS)).encode("utf-8")).hexdigest()
    expected = [uuid.uuid5(namespace, f"7:{digest}:{k}") for k in range(2)]
    assert _in_method(seeded_source("seed"), 7, "design.create", PARAMS, 2) == expected


def test_ten_thousand_ids_over_one_hundred_commands_have_no_duplicate():
    source = seeded_source("many")
    seen: set[uuid.UUID] = set()
    with use_id_source(source):
        for command in range(100):
            with method_scope(command % 9, f"command.{command}", {"n": command}):
                seen.update(_mint(100))
    assert len(seen) == 10_000


def test_a_seeded_id_outside_a_method_is_a_bug_and_raises():
    with use_id_source(seeded_source("seed")), pytest.raises(IdOutsideScopeError):
        new_id()


def test_random_mode_keeps_its_form_and_is_not_seeded():
    with use_id_source(ids.random_source()):
        first, second = new_id(), new_id()
    assert isinstance(first, uuid.UUID) and first.version == 4
    assert first != second
    with method_scope(3, "design.create", PARAMS):  # no effect under a random source
        assert new_id().version == 4


def test_the_default_source_is_random_and_use_id_source_restores_it():
    assert new_id().version == 4
    expected = _in_method(seeded_source("inner"), 0, "m", {}, 1)
    with use_id_source(seeded_source("inner")), method_scope(0, "m", {}):
        assert _mint(1) == expected
    assert new_id().version == 4


def test_a_worker_thread_carries_the_scope_when_the_context_is_copied():
    expected = _in_method(seeded_source("threads"), 2, "design.create", PARAMS, 3)
    with use_id_source(seeded_source("threads")), method_scope(2, "design.create", PARAMS):
        context = contextvars.copy_context()
        with ThreadPoolExecutor(max_workers=1) as pool:
            threaded = pool.submit(context.run, _mint, 3).result()
    assert threaded == expected


def test_a_worker_thread_without_the_copied_context_does_not_get_the_seed():
    """Without `copy_context().run` a thread starts from an empty context: its ids are not the seeded ones, so
    a call site that forgets the copy is caught by this test rather than by a changed document."""
    expected = _in_method(seeded_source("threads"), 2, "design.create", PARAMS, 1)
    with use_id_source(seeded_source("threads")), method_scope(2, "design.create", PARAMS):
        with ThreadPoolExecutor(max_workers=1) as pool:
            unseeded = pool.submit(_mint, 1).result()
    assert unseeded != expected


def test_a_process_job_resumes_the_block_the_parent_reserved_and_no_index_repeats():
    expected = _in_method(seeded_source("child"), 2, "design.create", PARAMS, 4)
    with use_id_source(seeded_source("child")), method_scope(2, "design.create", PARAMS):
        handoff = scope_handoff(2)
        parent_after = _mint(1)[0]
    assert handoff.start == 0 and handoff.stop == 2
    assert parent_after == expected[2]
    payload = json.dumps(dataclasses.asdict(handoff))
    script = (
        "import json, sys\n"
        "from coypu_kernel import ids\n"
        "handoff = ids.ScopeHandoff(**json.loads(sys.argv[1]))\n"
        "with ids.resume_scope(handoff):\n"
        "    print(json.dumps([str(ids.new_id()) for _ in range(2)]))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, payload],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
        cwd=BACKEND,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [str(expected[0]), str(expected[1])]


def test_a_process_job_cannot_make_more_ids_than_it_was_given():
    with use_id_source(seeded_source("bound")), method_scope(0, "m", {}):
        handoff = scope_handoff(1)
    with ids.resume_scope(handoff):
        new_id()
        with pytest.raises(IdOutsideScopeError):
            new_id()


def test_a_handoff_outside_a_seeded_method_is_refused():
    with pytest.raises(IdOutsideScopeError):
        scope_handoff(1)


# Every site that mints an id with `uuid4(` in the four packages that hold entities, each with its reason. A
# new site fails this test until it is either moved to `new_id()` or named here with a reason.
UUID4_SITES = {
    "packages/server/src/coypu_server/app.py": (
        1,
        "the session id of a connection: a session's identity, random by design (ADR 0028 §3)",
    ),
    "packages/document/src/coypu_document/cache.py": (1, "a temporary file name in the provider cache"),
    "packages/document/src/coypu_document/coypub.py": (2, "temporary file names beside a project file"),
    "packages/document/src/coypu_document/link_settings.py": (
        1,
        "the name a damaged settings file is kept under, on this computer alone",
    ),
    "packages/document/src/coypu_document/lock.py": (1, "a staged name for a lock record: a lock token"),
    "packages/document/src/coypu_document/recovery.py": (
        3,
        "folder and temporary file names of the recovery copies on this computer (T-326)",
    ),
    "packages/document/src/coypu_document/store.py": (
        4,
        "temporary, trash and read folders of the store: never part of a document",
    ),
    "packages/document/src/coypu_document/working_copy.py": (1, "a temporary file name of the working copy"),
    "packages/server/src/coypu_server/project_pack.py": (1, "a temporary file name beside a pack"),
    "packages/server/src/coypu_server/ifc_views.py": (
        1,
        "the IFC export's temporary file, renamed into place",
    ),
}


def test_every_uuid4_site_in_the_entity_packages_is_named_with_its_reason():
    found: dict[str, int] = {}
    for package in ("server", "design", "model", "document"):
        for path in sorted((BACKEND / "packages" / package / "src").rglob("*.py")):
            count = len(re.findall(r"uuid4\(", path.read_text(encoding="utf-8")))
            if count:
                found[path.relative_to(BACKEND).as_posix()] = count
    assert found == {path: count for path, (count, _reason) in UUID4_SITES.items()}
    assert all(reason for _count, reason in UUID4_SITES.values())
