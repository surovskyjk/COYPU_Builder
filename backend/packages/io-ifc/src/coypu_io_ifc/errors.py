"""The keyed refusals of io-ifc (ADR 0019, T-222). The sentences are in `message_keys.MESSAGES`."""

from __future__ import annotations

from coypu_io_ifc.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed

__all__ = ["MESSAGES", "refuse"]


def refuse(key: str, **args: object) -> MessageError:
    """The keyed refusal of `key` with its named values."""
    return keyed(MESSAGES, key, **args)
