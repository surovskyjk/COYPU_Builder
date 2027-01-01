"""The translations of the backend's keyed messages, client/locale/cs_messages.po and de_messages.po
(ADR 0019, T-315, T-358).

`tools/check_catalogue.py` runs this check beside its own, and its `--update` brings both files in line. An
entry's msgid is the message key, and the comment above it is the English of the backend's table, so that a
key added or reworded in a table shows up here by its name:

- a new key gets an entry with an empty msgstr, to be written;
- a key whose English changed is marked `#, fuzzy`: check its Czech, then delete the mark;
- an entry whose key is gone is dropped.

The entries after the keys, with the context `word`, are the words that a message's value may be
(`{kind:word}`). They are written by hand and `--update` keeps them. How a template writes its fields
stands in `client/addons/coypu_core/core/messages.gd`.

Czech is complete: a key without it fails. German may miss a key, which then shows in English: `--update`
leaves it out, and a key whose English changed counts as missing until its `#, fuzzy` is deleted, because
Godot skips such an entry. The check counts both without failing. What is there is checked as Czech is.
"""

from __future__ import annotations

import re
import string
from dataclasses import dataclass, field
from pathlib import Path

from check_catalogue import CHECK_MARK, GERMAN_HEADER, HEADER, LOCALE_DIR, Entry, parse, quote

CZECH_MESSAGES = LOCALE_DIR / "cs_messages.po"
WORD = "word"
ALTERNATIVES = " || "
FUZZY = "#, fuzzy"
_INTRO = (
    "# {language} of the backend's keyed messages, by key: the tables of docs/protocol/messages.md.\n"
    "# tools/check_catalogue.py --update brings them in line after a change of a table.\n"
    "# How a field is written: client/addons/coypu_core/core/messages.gd.\n"
)


@dataclass(frozen=True)
class Language:
    """One translation of the messages. In one that is not `complete` a missing message is no fault."""

    name: str
    path: Path
    header: str
    complete: bool


def _header(name: str, catalogue_header: str) -> str:
    return _INTRO.format(language=name) + catalogue_header[catalogue_header.index('msgid ""') :]


CZECH = Language("Czech", CZECH_MESSAGES, _header("Czech", HEADER), True)
GERMAN = Language("German", LOCALE_DIR / "de_messages.po", _header("German", GERMAN_HEADER), False)
_FIELD = re.compile(r"\{([A-Za-z_]\w*)([:|?][^{}]*)?\}")
_NUMERIC = re.compile(r":(?:\.\d+f|g|,)")


@dataclass
class Catalogue:
    messages: dict[str, str] = field(default_factory=dict)
    english: dict[str, str] = field(default_factory=dict)
    fuzzy: set[str] = field(default_factory=set)
    words: dict[str, str] = field(default_factory=dict)
    checks: dict[tuple[str, str], str] = field(default_factory=dict)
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
        if entry.check:
            found.checks[entry.key] = entry.check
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


def _mark(held: Catalogue, key: tuple[str, str]) -> list[str]:
    return [CHECK_MARK + held.checks[key]] if key in held.checks else []


def render(source: dict[str, str], held: Catalogue, language: Language = CZECH) -> str:
    """The catalogue's text: each key with its English and the translation it has, then the words."""
    blocks = [language.header]
    for key in sorted(source):
        english, text = _comment(source[key]), held.messages.get(key, "")
        if not text and not language.complete:
            continue
        lines = [*_mark(held, ("", key)), f"#. {english}"]
        if text and (key in held.fuzzy or held.english.get(key) != english):
            lines.append(FUZZY)
        blocks.append("\n".join([*lines, f"msgid {quote(key)}", f"msgstr {quote(text)}"]) + "\n")
    for word in sorted(held.words):
        lines = [
            *_mark(held, (WORD, word)),
            f"msgctxt {quote(WORD)}",
            f"msgid {quote(word)}",
            f"msgstr {quote(held.words[word])}",
        ]
        blocks.append("\n".join(lines) + "\n")
    return "\n".join(blocks)


def _english_fields(template: str) -> dict[str, str]:
    """The fields of an English template, each with its number format or an empty text."""
    fields: dict[str, str] = {}
    for _literal, name, spec, _conversion in string.Formatter().parse(template):
        if name:
            fields[name] = f":{spec}" if spec else fields.get(name, "")
    return fields


def template_problems(english: str, text: str, language: str = "Czech") -> list[str]:
    """What is wrong with one translated template: its number of variants, a field, a number's format."""
    sources, targets = english.split(ALTERNATIVES), text.split(ALTERNATIVES)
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
            found.append(f"{language} writes „ and “, and – for a dash")
    return found


def missing(source: dict[str, str], held: Catalogue) -> list[str]:
    """The keys that show in English: without a translation, or marked because their English changed."""
    return [key for key in sorted(source) if not held.messages.get(key) or key in held.fuzzy]


def problems_of(source: dict[str, str], held: Catalogue, language: Language = CZECH) -> list[str]:
    """One sentence per fault, naming the key and what to do."""
    found = list(held.problems)
    name, file = language.name, f"client/locale/{language.path.name}"
    for key, english in sorted(source.items()):
        text = held.messages.get(key)
        if not text:
            if language.complete:
                found.append(
                    f"message key without {name}: {key} = {english!r}. Run tools/check_catalogue.py "
                    f"--update and write its msgstr in {file}"
                )
            continue
        marked = key in held.fuzzy
        if held.english.get(key) != _comment(english) or (marked and language.complete):
            found.append(
                f"the English of the message key {key} changed to {english!r}. Run tools/check_catalogue.py "
                f"--update, check its {name} and delete the line '{FUZZY}' above it"
            )
        if marked and not language.complete:
            continue
        found += [
            f"the {name} of the message key {key}: {fault}"
            for fault in template_problems(english, text, name)
        ]
    found += [f"a message key that no table has: {key}" for key in sorted(held.messages) if key not in source]
    found += [f"a word without {name}: {word}" for word in sorted(held.words) if not held.words[word]]
    return found


def load(language: Language = CZECH) -> Catalogue:
    path = language.path
    return read(path.read_bytes().decode("utf-8")) if path.exists() else Catalogue()


def update(language: Language = CZECH) -> None:
    language.path.write_bytes(render(tables(), load(language), language).encode("utf-8"))
