"""The edges of the cancel token (T-163, item 10): a NaN deadline is refused by name, and a job whose token is
already cancelled starts no child at all."""

from __future__ import annotations

import time

import pytest

from coypu_io_gis import jobs
from coypu_kernel.cancel import Cancelled, CancelToken


def test_a_nan_deadline_is_refused_naming_the_operation():
    with pytest.raises(ValueError, match="the deadline of 'kralupy.xml' is NaN"):
        CancelToken(float("nan"), "kralupy.xml")


def test_a_nan_deadline_of_a_child_is_refused_naming_the_child():
    parent = CancelToken(None, "the import")
    with pytest.raises(ValueError, match="the deadline of 'the step' is NaN"):
        parent.child(float("nan"), "the step")


def test_a_nan_deadline_of_an_unlabelled_child_names_the_parent():
    parent = CancelToken(None, "the import")
    with pytest.raises(ValueError, match="the deadline of 'the import' is NaN"):
        parent.child(float("nan"))


def test_a_finite_deadline_is_accepted_by_a_token_and_its_child():
    parent = CancelToken(5.0, "ok")
    assert parent.child(1.0, "ok child").expired() is False


def test_a_job_whose_token_is_cancelled_makes_no_context_pipe_or_process(monkeypatch):
    # a child that is killed at once could still have started, so the test watches the calls that start one
    made: list[str] = []

    class _Context:
        def Pipe(self, duplex: bool = True) -> tuple[object, object]:
            made.append("pipe")
            return object(), object()

        def Process(self, *args: object, **kwargs: object) -> object:
            made.append("process")
            raise AssertionError("a child process was made for a cancelled job")

    def _get_context(method: str | None = None) -> _Context:
        made.append("context")
        return _Context()

    monkeypatch.setattr(jobs.multiprocessing, "get_context", _get_context)
    token = CancelToken(label="the import")
    token.cancel()
    started = time.monotonic()
    with pytest.raises(Cancelled):
        jobs.run_job("coypu_io_gis.job_probes:sleep_and_report", ("unused",), 120.0, token=token)
    assert time.monotonic() - started < 1.0
    assert made == []
