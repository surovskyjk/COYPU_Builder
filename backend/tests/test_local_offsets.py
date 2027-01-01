"""The local offsets by date that the app's hello brings (T-400)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytest

from coypu_protocol.messages import SessionHelloParams
from coypu_server import handlers, local_offsets
from coypu_server.session import Session


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        pytest.skip("this computer has no time zone database")


def _offset_of(zone: ZoneInfo):
    return lambda unix_s: int(datetime.fromtimestamp(unix_s, zone).utcoffset().total_seconds())


def _unix(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp())


def _held(changes, unix_s: int) -> int:
    return [minutes for since, minutes in changes if since <= unix_s][-1]


def test_central_europe_changes_twice_a_year_at_one_oclock_utc():
    changes = local_offsets.local_offsets(_offset_of(_zone("Europe/Prague")))
    assert changes[0] == (_unix("1990-01-01T00:00:00"), 60)
    assert (_unix("2026-03-29T01:00:00"), 120) in changes
    assert (_unix("2026-10-25T01:00:00"), 60) in changes
    assert [since for since, _ in changes] == sorted(since for since, _ in changes)
    assert len(changes) == 1 + 2 * (local_offsets.LAST_YEAR - local_offsets.FIRST_YEAR + 1)


@pytest.mark.parametrize("name", ["Europe/Prague", "America/St_Johns", "Australia/Lord_Howe", "Asia/Tokyo"])
def test_the_offset_of_any_date_is_the_zones_own(name):
    offset = _offset_of(_zone(name))
    changes = local_offsets.local_offsets(offset)
    for unix_s in range(_unix("1990-01-01T00:00:00"), _unix("2037-12-31T00:00:00"), 1_234_567):
        assert _held(changes, unix_s) == offset(unix_s) // 60, unix_s


def test_every_change_is_found_to_the_second():
    """Summer time from 1 April 02:30:07 to 1 October 01:00:00 UTC of each year: needs no zone database."""

    def offset_s(unix_s: int) -> int:
        at = datetime.fromtimestamp(unix_s, UTC)
        begins, ends = datetime(at.year, 4, 1, 2, 30, 7, tzinfo=UTC), datetime(at.year, 10, 1, 1, tzinfo=UTC)
        return 7200 if begins <= at < ends else 3600

    changes = local_offsets.local_offsets(offset_s)
    years = range(local_offsets.FIRST_YEAR, local_offsets.LAST_YEAR + 1)
    expected = [(_unix("1990-01-01T00:00:00"), 60)]
    for year in years:
        expected += [(_unix(f"{year}-04-01T02:30:07"), 120), (_unix(f"{year}-10-01T01:00:00"), 60)]
    assert list(changes) == expected


def test_the_systems_clock_gives_summer_and_winter_their_own_offset():
    """The real clock of a process in Central Europe, by `TZ`: Windows reads no rules in it."""
    shown = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json; from coypu_server.local_offsets import local_offsets; "
            "print(json.dumps(local_offsets()))",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
        env={**os.environ, "TZ": "CET-1CEST" if sys.platform == "win32" else "CET-1CEST,M3.5.0,M10.5.0/3"},
    )
    changes = json.loads(shown.stdout)
    assert _held(changes, _unix("2026-06-21T13:00:00")) == 120
    assert _held(changes, _unix("2026-12-21T13:00:00")) == 60
    # past 2038-01-19, where a count of seconds in 32 bits ends
    assert _held(changes, _unix("2060-06-21T13:00:00")) == 120
    assert _held(changes, _unix("2060-12-21T13:00:00")) == 60


def test_no_offset_of_this_computer_exceeds_a_day():
    changes = local_offsets.local_offsets()
    assert all(abs(minutes) < 24 * 60 for _, minutes in changes)
    assert all(
        abs(local_offsets.system_offset_s(_unix(f"{year}-02-01T00:00:00"))) < 86400
        for year in range(1990, 2071)
    )


def test_a_zone_without_summer_time_has_one_entry():
    assert local_offsets.local_offsets(lambda _: 3600) == ((_unix("1990-01-01T00:00:00"), 60),)


def test_this_computers_own_offset_is_read():
    now = int(datetime.now(UTC).timestamp())
    expected = int(datetime.fromtimestamp(now).astimezone().utcoffset().total_seconds()) // 60
    assert _held(local_offsets.local_offsets(), now) == expected


def test_only_the_apps_hello_brings_the_offsets():
    app = handlers.session_hello_result(
        Session(session_id="s", expected_token=None),
        SessionHelloParams(client="c", client_version="1", role="app"),
    )
    assert [tuple(entry) for entry in app["utc_offsets"]] == list(local_offsets.local_offsets())
    other = handlers.session_hello_result(
        Session(session_id="s", expected_token=None), SessionHelloParams(client="c", client_version="1")
    )
    assert list(other["utc_offsets"]) == []
