"""Integration 4: one `ProtocolError` for T-163 Part B and T-182. Its key and args are stored as `key` and
`message_args` (`args` is Exception's own), and the error frame carries `key` and `args` once each, for
E_HISTORY_BLOCKED (T-182) and E_CANCELLED (T-163 Part B) alike. The live paths are asserted in
`test_history_goto.py` and `test_job_cancel.py`; these read the raw frame header."""

from __future__ import annotations

import struct

import msgspec

from coypu_kernel.cancel import Cancelled
from coypu_protocol.messages import ErrorCode
from coypu_server import app as app_module
from coypu_server import handlers
from coypu_server.errors import ProtocolError


def _header(frame: bytes) -> bytes:
    (length,) = struct.unpack_from("<I", frame, 0)
    return frame[4 : 4 + length]


def _error_of(frame: bytes) -> dict:
    return msgspec.json.decode(_header(frame))["error"]


def test_a_history_blocked_refusal_carries_its_key_and_args_once():
    args = {"label": "Imported by hand", "seq": 7}
    refusal = ProtocolError(ErrorCode.HISTORY_BLOCKED, "blocked", key=handlers.HISTORY_BLOCKED_KEY, args=args)
    assert refusal.message_args == args
    assert refusal.args == ("blocked",)
    frame = app_module._refusal_frame("g", "history.goto", refusal)
    error = _error_of(frame)
    assert set(error) == {"code", "message", "key", "args", "refs"}
    assert error["refs"] == []
    assert error["code"] == ErrorCode.HISTORY_BLOCKED
    assert error["key"] == handlers.HISTORY_BLOCKED_KEY
    assert error["args"] == refusal.message_args
    assert _header(frame).count(b'"args"') == 1
    assert _header(frame).count(b'"key"') == 1


def test_a_cancelled_job_refusal_carries_its_key_and_args_once():
    method = next(iter(sorted(app_module.JOB_METHODS)))
    refusal = app_module._job_refusal(Cancelled(f"'{method}' was cancelled"), method, None)
    assert refusal is not None
    assert refusal.code == ErrorCode.CANCELLED
    frame = app_module._refusal_frame("run", method, refusal)
    error = _error_of(frame)
    assert set(error) == {"code", "message", "key", "args", "refs"}
    assert error["refs"] == []
    assert error["code"] == ErrorCode.CANCELLED
    assert error["key"] == app_module.CANCELLED_KEY
    assert error["args"] == refusal.message_args
    assert error["args"]["method"] == method
    assert _header(frame).count(b'"args"') == 1
    assert _header(frame).count(b'"key"') == 1
