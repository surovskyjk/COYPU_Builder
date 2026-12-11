"""The refusal every handler raises: a protocol error with its wire code (ADR 0003).

It lives apart from `handlers`, so that `commands` can raise it without importing the handlers (T-166 B1)."""

from __future__ import annotations

from coypu_protocol.messages import ErrorCode


class ProtocolError(Exception):
    def __init__(self, code: ErrorCode, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
