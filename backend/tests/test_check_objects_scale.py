"""T-205 Part D: check objects of a generator's outputs are built once per definition and pose batch.

A generator's outputs are posed and boxed as one batch: the definition's boxes are worked out once for the
whole array and each pose's boxes are placed from them. The mutant "the check objects of a generator's
outputs are built per instance again" is killed by
`test_an_arrays_definition_is_boxed_once_for_all_its_masts`.

`contacts_of` finds the contacts of all objects by sorting their attach-point cells. It must give the
contacts a brute-force search gives, including at the large project coordinates of a real project."""

from __future__ import annotations

import numpy as np

from coypu_design.checks.objects import PLACED, CheckObject
from coypu_server import check_objects, check_view
from fixtures.synthetic.placement import bend_session, ok
from fixtures.synthetic.systems import activate

ASSEMBLY = "catenary_mast_assembly"
MASTS = 12
SPACING_M = 25.0


async def test_an_arrays_definition_is_boxed_once_for_all_its_masts(monkeypatch):
    session, design_id = await bend_session()
    await activate(session, "heavy_rail")
    spec = {
        "kind": "array",
        "alignment": design_id,
        "s_from": 50.0,
        "s_to": 50.0 + SPACING_M * (MASTS - 1),
        "spacing": SPACING_M,
        "offset_y": 3.5,
    }
    await ok(session, "generator.create", {"kind": "array", "ref": ASSEMBLY, "spec": spec})
    cache = check_objects.cache_of(session.project)
    cache.built = None
    cache.rows.clear()
    cache.instances.clear()
    calls: list[int] = []
    original = check_objects._flat_boxes

    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(check_objects, "_flat_boxes", counted)
    objects = check_view.session_view(session.project).objects()
    generated = [obj for obj in objects if obj.kind == check_objects.GENERATED]
    assert len(generated) == MASTS
    assert len(calls) == 1, f"the array's definition was boxed {len(calls)} times for {MASTS} masts"


def _brute_contacts(
    points: dict[str, np.ndarray], origins: dict[str, np.ndarray]
) -> dict[str, frozenset[str]]:
    found: dict[str, set[str]] = {}
    for a, origin in origins.items():
        for b, attach in points.items():
            if a == b:
                continue
            if np.any(np.linalg.norm(attach - origin, axis=1) <= check_objects.CONTACT_M):
                found.setdefault(a, set()).add(b)
                found.setdefault(b, set()).add(a)
    return {key: frozenset(value) for key, value in found.items()}


def test_contacts_of_finds_the_contacts_a_brute_force_search_finds():
    rng = np.random.default_rng(205)
    base = np.array([-740000.0, -1040000.0, 200.0])
    built: dict[str, check_objects.Built] = {}
    points: dict[str, np.ndarray] = {}
    origins: dict[str, np.ndarray] = {}
    for index in range(160):
        name = f"obj{index:03d}"
        origin = base + rng.uniform(0.0, 40.0, size=3)
        attach = origin + rng.uniform(-0.6, 0.6, size=(3, 3))
        if index % 5 == 0:  # some origins sit on another object's attach point, within a millimetre
            attach[0] = origins.get(f"obj{index - 1:03d}", origin) + rng.uniform(-6e-4, 6e-4, size=3)
        points[name] = attach
        origins[name] = origin
        obj = CheckObject(name, name, PLACED, "structure_part")
        built[name] = check_objects.Built(obj, origin, attach)
    expected = _brute_contacts(points, origins)
    assert expected, "the fixture must have contacts"
    assert check_objects.contacts_of(built) == expected
