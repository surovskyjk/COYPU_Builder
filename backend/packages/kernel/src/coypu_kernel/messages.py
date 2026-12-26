"""Keyed messages (ADR 0019, T-184): a user-facing sentence is a template in a package's table,
filled with named values. The table is plain data, so every package may hold one, pure packages
included. `MessageError` carries a refusal's key, its raw values and its English to the layer that
sends it on the wire (`server`).

A key is a stable dotted name (`envelope.refuse_overwrite`). A template's `{name}` fields are its
arguments, so the arguments are named, and their values stay raw: a template formats its own number,
a client formats it through `Fmt`.
"""

from __future__ import annotations

import re
import string
from collections.abc import Mapping
from typing import Any, Final

MessageTable = Mapping[str, str]
KEY_PATTERN: Final = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")


class MessageError(ValueError):
    """A refusal whose sentence is keyed. `key` names it, `message_args` are its raw named values, and
    `message` (its `str`) is the English rendered from the template."""

    def __init__(self, key: str, args: Mapping[str, Any], message: str) -> None:
        super().__init__(message)
        self.key = key
        self.message_args = dict(args)
        self.message = message


class Sentence(str):
    """An English sentence that knows its key and its raw values, for a function that returns the reason it
    refuses instead of raising it. It reads, compares and joins as the text it is."""

    key: str
    message_args: dict[str, Any]


def said(table: MessageTable, key: str, **args: Any) -> Sentence:
    """The sentence of `key` with its named values; what `keyed` is for an error."""
    sentence = Sentence(render(table, key, args))
    sentence.key = key
    sentence.message_args = args
    return sentence


def argument_names(template: str) -> tuple[str, ...]:
    """The named fields of `template`, in order of first appearance, without repeats."""
    names: list[str] = []
    for _literal, field, _spec, _conversion in string.Formatter().parse(template):
        if field and field not in names:
            names.append(field)
    return tuple(names)


def render(table: MessageTable, key: str, args: Mapping[str, Any]) -> str:
    """The English of `key` with `args` filled in. A missing key or argument is an error, never a blank."""
    return table[key].format(**args)


def keyed(table: MessageTable, key: str, **args: Any) -> MessageError:
    """The error for `key` with its named values; `raise keyed(TABLE, "key", name=value)`."""
    return MessageError(key, args, render(table, key, args))
