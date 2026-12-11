"""The refusal every handler raises: a protocol error with its wire code (ADR 0003).

It lives apart from `handlers`, so that `commands` can raise it without importing the handlers (T-166 B1)."""

from __future__ import annotations

from coypu_protocol.messages import ErrorCode


class ProtocolError(Exception):
    """`key` and `args` are the message's stable key and its raw values (ADR 0019); empty while the sentence
    is not keyed."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        *,
        key: str = "",
        args: dict[str, str | int | float] | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.key = key
        self.message_args = {} if args is None else dict(args)  # `args` is Exception's own
