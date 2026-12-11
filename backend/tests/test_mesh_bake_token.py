"""The mesh bake runs on a token (T-163 contract 2): an expired deadline stops it as a timeout, a cancel stops
it
as `Cancelled`, and a context made with only a `deadline` (as the server makes it) keeps that deadline."""

from __future__ import annotations

import time

import numpy as np
import pytest

from coypu_io_mesh.context_mesh import MeshBakeTimeout, MeshContext, check_deadline, footprint_geometry
from coypu_kernel.cancel import Cancelled, CancelToken


def _context(**kwargs) -> MeshContext:
    # the stack, base point, bounds and settings are not read by the deadline check, so they are left empty
    return MeshContext(
        stack=None,
        base=None,
        origin=(0.0, 0.0, 0.0),
        bounds=(0.0, 0.0, 1.0, 1.0),
        alignments=(),
        settings={},
        **kwargs,
    )


def test_a_deadline_that_has_passed_stops_the_bake_as_a_timeout():
    context = _context(deadline=time.monotonic() - 1.0)
    with pytest.raises(MeshBakeTimeout):
        check_deadline(context)


def test_a_cancelled_token_stops_the_bake_as_cancelled_not_as_a_timeout():
    token = CancelToken(label="the mesh bake")
    token.cancel()
    context = _context(token=token)
    with pytest.raises(Cancelled) as info:
        check_deadline(context)
    assert not isinstance(info.value, MeshBakeTimeout)


def test_a_context_made_from_a_deadline_gets_a_token_that_keeps_it():
    deadline = time.monotonic() + 60.0
    context = _context(deadline=deadline)
    assert context.token is not None
    assert abs(context.token.remaining_s() - 60.0) < 5.0
    check_deadline(context)  # a live deadline does not stop the bake


def test_a_context_with_no_deadline_or_token_is_never_stopped():
    context = _context()
    assert context.token is not None and context.token.remaining_s() is None
    check_deadline(context)


def test_a_cancelled_bake_gives_up_its_footprint_repair_at_once():
    # the footprint repair of an invalid footprint over the in-process cap takes the bake's token (T-163,
    # F79): a cancel ends the batch, which is dropped, rather than the bake waiting for the repair worker
    t = np.linspace(0.0, 2.0 * np.pi, 400, endpoint=False)
    ring = np.column_stack([100.0 * np.sin(t), 100.0 * np.sin(t) * np.cos(t)])
    context = _context(token=CancelToken(label="the mesh bake"))
    context.token.cancel()
    started = time.monotonic()
    assert footprint_geometry([[ring]], context.token) is None
    assert time.monotonic() - started < 0.5
