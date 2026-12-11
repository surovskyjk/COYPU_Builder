"""The cancel token (T-163 contract 1, acceptance criterion 1)."""

from __future__ import annotations

import random
import threading
import time

import pytest

from coypu_kernel.cancel import Cancelled, CancelToken, DeadlineExceeded


def test_a_fresh_token_is_not_cancelled_and_checks_clean():
    token = CancelToken()
    token.check()
    assert token.cancelled is False
    assert token.expired() is False
    assert token.remaining_s() is None


def test_cancel_is_observed_by_check():
    token = CancelToken(label="the probe")
    token.cancel()
    assert token.cancelled is True
    with pytest.raises(Cancelled) as raised:
        token.check()
    assert not isinstance(raised.value, DeadlineExceeded)
    assert "'the probe' was cancelled" in str(raised.value)


def test_cancel_twice_is_harmless():
    token = CancelToken()
    token.cancel()
    token.cancel()
    assert token.cancelled


def test_an_expired_deadline_raises_deadline_exceeded_with_label_and_limit():
    token = CancelToken(deadline_s=-1.0, label="a.gpkg")
    assert token.expired() is True
    with pytest.raises(DeadlineExceeded) as raised:
        token.check()
    assert isinstance(raised.value, Cancelled)
    assert str(raised.value) == "'a.gpkg' took longer than -1 s to read"


def test_a_deadline_is_not_a_cancel():
    token = CancelToken(deadline_s=-1.0)
    assert token.cancelled is False


def test_the_message_without_a_label_names_the_operation():
    token = CancelToken(deadline_s=0.0)
    with pytest.raises(DeadlineExceeded, match="^the operation took longer than 0 s to read$"):
        token.check()


def test_remaining_s_counts_down_and_never_goes_negative():
    token = CancelToken(deadline_s=10.0)
    remaining = token.remaining_s()
    assert remaining is not None and 9.0 < remaining <= 10.0
    assert CancelToken(deadline_s=-5.0).remaining_s() == 0.0


def test_wait_without_cancel_or_deadline_runs_its_course_and_returns_false():
    token = CancelToken()
    start = time.monotonic()
    assert token.wait(0.05) is False
    assert time.monotonic() - start >= 0.045


def test_wait_returns_at_once_when_another_thread_cancels():
    token = CancelToken()
    threading.Timer(0.05, token.cancel).start()
    start = time.monotonic()
    assert token.wait(60.0) is True
    assert time.monotonic() - start < 0.5


def test_wait_stops_at_the_deadline_and_returns_true():
    token = CancelToken(deadline_s=0.05)
    start = time.monotonic()
    assert token.wait(60.0) is True
    assert time.monotonic() - start < 1.0
    with pytest.raises(DeadlineExceeded):
        token.check()


def test_wait_on_a_cancelled_token_returns_true_without_sleeping():
    token = CancelToken()
    token.cancel()
    start = time.monotonic()
    assert token.wait(60.0) is True
    assert time.monotonic() - start < 0.5


def test_a_child_is_cancelled_with_its_parent():
    parent = CancelToken(label="parent")
    child = parent.child(label="child")
    assert child.cancelled is False
    parent.cancel()
    assert child.cancelled is True
    with pytest.raises(Cancelled):
        child.check()


def test_a_child_created_after_the_cancel_is_cancelled_at_once():
    parent = CancelToken()
    parent.cancel()
    assert parent.child().cancelled is True


def test_a_child_cancel_does_not_reach_the_parent():
    parent = CancelToken()
    child = parent.child()
    child.cancel()
    assert child.cancelled is True
    assert parent.cancelled is False


def test_a_grandchild_is_cancelled_with_the_root():
    root = CancelToken()
    middle = root.child()
    leaf = middle.child()
    root.cancel()
    assert leaf.cancelled is True
    assert leaf.wait(60.0) is True


def test_a_child_takes_the_earlier_of_its_own_deadline_and_the_parents():
    parent = CancelToken(deadline_s=0.0, label="parent")
    child = parent.child(deadline_s=60.0)
    with pytest.raises(DeadlineExceeded, match="'parent' took longer than 0 s"):
        child.check()

    lenient = CancelToken(deadline_s=60.0)
    short = lenient.child(deadline_s=0.0, label="short")
    with pytest.raises(DeadlineExceeded, match="'short' took longer than 0 s"):
        short.check()


def test_a_child_without_a_deadline_inherits_the_parents():
    parent = CancelToken(deadline_s=-2.0, label="inherit")
    child = parent.child()
    with pytest.raises(DeadlineExceeded, match="'inherit' took longer than -2 s"):
        child.check()
    assert child.remaining_s() == 0.0


def test_a_child_with_no_deadline_on_either_side_has_none():
    assert CancelToken().child().remaining_s() is None


def test_a_child_inherits_the_label_unless_it_gives_one():
    parent = CancelToken(label="job")
    assert parent.child().label == "job"
    assert parent.child(label="step").label == "step"


def _wait_and_record(token: CancelToken, results: list[tuple[bool, float]], lock: threading.Lock) -> None:
    start = time.monotonic()
    done = token.wait(30.0)
    with lock:
        results.append((done, time.monotonic() - start))


def _spawn_children(parent: CancelToken, made: list[CancelToken]) -> None:
    for _ in range(20):
        made.append(parent.child())


def test_random_cancels_reach_every_concurrent_waiter():
    """Property check: for seeded random schedules of cancels, every waiter on a token (or on a child of it)
    returns True promptly, and a waiter that started before the cancel never sleeps out its full wait."""
    rng = random.Random(163)
    for trial in range(25):
        root = CancelToken(label=f"trial {trial}")
        children = [root.child() if rng.random() < 0.5 else root for _ in range(6)]
        results: list[tuple[bool, float]] = []
        lock = threading.Lock()
        threads = [
            threading.Thread(target=_wait_and_record, args=(token, results, lock)) for token in children
        ]
        for thread in threads:
            thread.start()
        time.sleep(rng.uniform(0.0, 0.03))
        root.cancel()
        for thread in threads:
            thread.join(timeout=5.0)
            assert not thread.is_alive()
        assert len(results) == len(children)
        assert all(done for done, _elapsed in results)
        assert max(elapsed for _done, elapsed in results) < 2.0


def test_a_cancel_racing_child_creation_is_never_lost():
    """Children created while another thread cancels the parent are all cancelled, none is left live."""
    for _ in range(200):
        parent = CancelToken()
        made: list[CancelToken] = []
        thread = threading.Thread(target=_spawn_children, args=(parent, made))
        thread.start()
        parent.cancel()
        thread.join()
        assert all(token.cancelled for token in made)
