"""GlobalIds of the IFC export (ADR 0024 §4, T-222 acceptance 1): the pure implementation agrees with
ifcopenshell's compression, inverts, and is stable across the two forms of one UUID. The module must
import without ifcopenshell.
"""

from __future__ import annotations

import random
import subprocess
import sys
import uuid

import pytest

from coypu_io_ifc.guid import GLOBAL_ID_LENGTH, entity_id_of, global_id, global_id_for_path
from coypu_kernel.messages import MessageError

PROJECT_ID = "0a1b2c3d-0000-4000-8000-000000000001"
PINNED_PATHS = {
    "project": "2SSM0DBAzKywy9q0NvnY2R",
    "site": "24B1Jtz_zPGBixmGOk5OYr",
    "facility/railway": "0cYjcoc9vVqAhKNmg8jord",
    "part/track/x": "24VKiIkOnOox1CvSjxtLZ_",
    "rel/aggregates/y": "2NmYgv3QrOwwY3F9vdsh4R",
}


def test_ten_thousand_seeded_ids_match_ifcopenshells_compression_and_invert():
    guid = pytest.importorskip("ifcopenshell.guid")
    rng = random.Random(222)
    for _ in range(10_000):
        entity = uuid.UUID(int=rng.getrandbits(128), version=4)
        text = str(entity)
        assert global_id(text) == guid.compress(entity.hex)
        assert len(global_id(text)) == GLOBAL_ID_LENGTH
        recovered = entity_id_of(global_id(text))
        assert isinstance(recovered, uuid.UUID)
        assert recovered == entity


def test_the_dashed_and_the_hex_form_of_one_id_give_one_global_id():
    entity = uuid.UUID("0a1b2c3d-0000-4000-8000-00000000abcd")
    assert global_id(str(entity)) == global_id(entity.hex)
    assert entity_id_of(global_id(entity.hex)) == entity


@pytest.mark.parametrize("path", sorted(PINNED_PATHS))
def test_five_pinned_paths_of_a_fixed_project_id(path):
    assert global_id_for_path(PROJECT_ID, path) == PINNED_PATHS[path]


def test_a_path_global_id_depends_on_the_project_id():
    other = "0a1b2c3d-0000-4000-8000-000000000002"
    assert global_id_for_path(other, "project") != global_id_for_path(PROJECT_ID, "project")


def test_entity_id_of_refuses_a_text_of_the_wrong_length():
    with pytest.raises(MessageError) as refused:
        entity_id_of("2SSM0DBAzKywy9q0NvnY2")
    assert refused.value.key == "ifc.bad_global_id_length"


def test_the_guid_module_imports_without_ifcopenshell():
    code = (
        "import sys\n"
        "sys.modules['ifcopenshell'] = None\n"
        "import coypu_io_ifc.guid as guid\n"
        "assert guid.GLOBAL_ID_LENGTH == 22\n"
    )
    done = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True, timeout=60, check=False
    )
    assert done.returncode == 0, done.stderr
