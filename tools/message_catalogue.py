"""The Czech of the backend's keyed messages, client/locale/cs_messages.po (ADR 0019, T-315).

`tools/check_catalogue.py` runs this check beside its own, and its `--update` brings both files in line. An
entry's msgid is the message key, and the comment above it is the English of the backend's table, so that a
key added or reworded in a table shows up here by its name:

- a new key gets an entry with an empty msgstr, to be written;
- a key whose English changed is marked `#, fuzzy`: check its Czech, then delete the mark;
- an entry whose key is gone is dropped.

The entries after the keys, with the context `word`, are the words that a message's value may be
(`{kind:word}`). They are written by hand and `--update` keeps them. How a template writes its fields
stands in `client/addons/coypu_core/core/messages.gd`.
"""

from __future__ import annotations

import re
import string
from dataclasses import dataclass, field
from pathlib import Path

from check_catalogue import HEADER, LOCALE_DIR, Entry, parse, quote

CZECH_MESSAGES = LOCALE_DIR / "cs_messages.po"
WORD = "word"
ALTERNATIVES = " || "
FUZZY = "#, fuzzy"
INTRO = (
    "# Czech of the backend's keyed messages, by key: the tables of docs/protocol/messages.md.\n"
    "# tools/check_catalogue.py --update brings them in line after a change of a table.\n"
    "# How a field is written: client/addons/coypu_core/core/messages.gd.\n"
)
_FIELD = re.compile(r"\{([A-Za-z_]\w*)([:|?][^{}]*)?\}")
_NUMERIC = re.compile(r":(?:\.\d+f|g|,)")


@dataclass
class Catalogue:
    messages: dict[str, str] = field(default_factory=dict)
    english: dict[str, str] = field(default_factory=dict)
    fuzzy: set[str] = field(default_factory=set)
    words: dict[str, str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


def tables() -> dict[str, str]:
    """Every message key the backend can send, with its English template."""
    import gen_messages_doc

    return {
        key: template for _package, table in gen_messages_doc._tables() for key, template in table.items()
    }


def read(text: str) -> Catalogue:
    found = Catalogue()
    for block in re.split(r"\n\s*\n", text):
        entries: list[Entry] = parse(block)
        if not entries:
            continue
        entry = entries[0]
        if entry.context == WORD:
            found.words[entry.msgid] = entry.forms.get(0, "")
            continue
        if entry.msgid in found.messages:
            found.problems.append(f"message key twice: {entry.msgid}")
        found.messages[entry.msgid] = entry.forms.get(0, "")
        lines = block.splitlines()
        found.english[entry.msgid] = "".join(line[3:] for line in lines if line.startswith("#. "))
        if FUZZY in lines:
            found.fuzzy.add(entry.msgid)
    return found


def _comment(english: str) -> str:
    return english.replace("\n", "\\n")


def render(source: dict[str, str], held: Catalogue) -> str:
    """The catalogue's text: each key with its English and the Czech it has, then the words."""
    blocks = [INTRO + HEADER.split("\n", 2)[2]]
    for key in sorted(source):
        english, czech = _comment(source[key]), held.messages.get(key, "")
        lines = [f"#. {english}"]
        if czech and (key in held.fuzzy or held.english.get(key) != english):
            lines.append(FUZZY)
        blocks.append("\n".join([*lines, f"msgid {quote(key)}", f"msgstr {quote(czech)}"]) + "\n")
    for word in sorted(held.words):
        lines = [f"msgctxt {quote(WORD)}", f"msgid {quote(word)}", f"msgstr {quote(held.words[word])}"]
        blocks.append("\n".join(lines) + "\n")
    return "\n".join(blocks)


def _english_fields(template: str) -> dict[str, str]:
    """The fields of an English template, each with its number format or an empty text."""
    fields: dict[str, str] = {}
    for _literal, name, spec, _conversion in string.Formatter().parse(template):
        if name:
            fields[name] = f":{spec}" if spec else fields.get(name, "")
    return fields


def template_problems(english: str, czech: str) -> list[str]:
    """What is wrong with one Czech template: its number of variants, a field, a number's format."""
    sources, targets = english.split(ALTERNATIVES), czech.split(ALTERNATIVES)
    if len(sources) != len(targets):
        return [f"{len(targets)} variants for {len(sources)}"]
    found: list[str] = []
    for source, target in zip(sources, targets, strict=True):
        wanted = _english_fields(source)
        written: dict[str, set[str]] = {}
        for name, rest in _FIELD.findall(target):
            written.setdefault(name, set()).add(rest)
        found += [f"the field {{{name}}} is missing" for name in wanted if name not in written]
        found += [f"the field {{{name}}} is not in the English" for name in written if name not in wanted]
        for name, spec in wanted.items():
            if _NUMERIC.fullmatch(spec) and name in written and not written[name] & {spec, ":km"}:
                found.append(f"the field {{{name}}} needs its format {{{name}{spec}}} or {{{name}:km}}")
        if target.count("„") != target.count("“") or re.search(r'["”’—]', target):
            found.append("Czech writes „ and “, and – for a dash")
    return found


def problems_of(source: dict[str, str], held: Catalogue) -> list[str]:
    """One sentence per fault, naming the key and what to do."""
    found = list(held.problems)
    for key, english in sorted(source.items()):
        czech = held.messages.get(key)
        if not czech:
            found.append(
                f"message key without Czech: {key} = {english!r}. Run tools/check_catalogue.py --update and "
                f"write its msgstr in client/locale/{CZECH_MESSAGES.name}"
            )
            continue
        if key in held.fuzzy or held.english.get(key) != _comment(english):
            found.append(
                f"the English of the message key {key} changed to {english!r}. Run tools/check_catalogue.py "
                f"--update, check its Czech and delete the line '{FUZZY}' above it"
            )
        found += [
            f"the Czech of the message key {key}: {fault}" for fault in template_problems(english, czech)
        ]
    found += [f"a message key that no table has: {key}" for key in sorted(held.messages) if key not in source]
    found += [f"a word without Czech: {word}" for word in sorted(held.words) if not held.words[word]]
    return found


def load(path: Path = CZECH_MESSAGES) -> Catalogue:
    return read(path.read_bytes().decode("utf-8")) if path.exists() else Catalogue()


def update(path: Path = CZECH_MESSAGES) -> None:
    path.write_bytes(render(tables(), load(path)).encode("utf-8"))
