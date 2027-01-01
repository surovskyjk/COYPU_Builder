"""Check a translation catalogue of the client against the template client/locale/coypu.pot (ADR 0019, T-307).

    uv run --no-sync python ../tools/check_catalogue.py            # from backend/
    uv run --no-sync python ../tools/check_catalogue.py --update   # bring cs.po in line first

It reads client/locale/cs.po and fails on an entry of the template that is missing or not translated, on
an entry left over, on plural forms that are missing, on placeholders that differ from the source's, and
on a line break or an outer space that got lost. `--update` keeps every translation whose source is
unchanged, adds the new entries with an empty translation and drops the ones left over, in the template's
order. It translates nothing: the check then names what is to be translated.

German (T-356) is translated in parts. Until it is complete, client/locale/de.po holds only the entries
that are translated, the interface shows the others in English, and the check counts them without failing.
What is there is checked as Czech is. A line `# check: ...` above an entry marks a term that a person who
works with German railway terms has still to confirm; `--update` keeps it.

The backend's keyed messages have catalogues of their own, client/locale/cs_messages.po and
de_messages.po, by key. They are checked and updated in the same run (tools/message_catalogue.py).
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCALE_DIR = REPO_ROOT / "client" / "locale"
TEMPLATE = LOCALE_DIR / "coypu.pot"
CZECH = LOCALE_DIR / "cs.po"
GERMAN = LOCALE_DIR / "de.po"
PLURAL_FORMS = 3
HEADER = (
    "# Czech texts of the COYPU Builder client. The entries follow coypu.pot;\n"
    "# tools/check_catalogue.py --update brings them in line after a change of the template.\n"
    'msgid ""\n'
    'msgstr ""\n'
    '"Project-Id-Version: COYPU Builder\\n"\n'
    '"Language: cs\\n"\n'
    '"MIME-Version: 1.0\\n"\n'
    '"Content-Type: text/plain; charset=UTF-8\\n"\n'
    '"Content-Transfer-Encoding: 8bit\\n"\n'
    '"Plural-Forms: nplurals=3; plural=(n==1) ? 0 : (n>=2 && n<=4) ? 1 : 2;\\n"\n'
)

GERMAN_FORMS = 2
GERMAN_HEADER = (
    HEADER.replace("# Czech texts", "# German texts")
    .replace("Language: cs", "Language: de")
    .replace("nplurals=3; plural=(n==1) ? 0 : (n>=2 && n<=4) ? 1 : 2;", "nplurals=2; plural=(n != 1);")
    .replace(
        'msgid ""\n',
        "# Not complete: a text that is not here shows in English.\n"
        "# A line `# check:` marks a term to confirm.\n"
        'msgid ""\n',
        1,
    )
)
CHECK_MARK = "# check: "

Key = tuple[str, str]
_ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}
_FIELD = re.compile(r'(?:(msgctxt|msgid_plural|msgid|msgstr)(?:\[(\d)\])?\s+)?"(.*)"$')
_FORMAT = re.compile(r"%(?:%|[-+0]?\d*(?:\.\d+)?[scdoxXfv])")
_NAMED = re.compile(r"\{\w+\}")


@dataclass
class Entry:
    context: str = ""
    msgid: str = ""
    plural: str | None = None
    forms: dict[int, str] = field(default_factory=dict)
    check: str = ""

    @property
    def key(self) -> Key:
        return (self.context, self.msgid)


class CatalogueError(ValueError):
    pass


def unquote(text: str) -> str:
    return re.sub(r"\\(.)", lambda match: _ESCAPES.get(match.group(1), match.group(0)), text)


def quote(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    return f'"{escaped}"'


def parse(text: str) -> list[Entry]:
    """The entries of a .po or .pot text, without its header."""
    entries: list[Entry] = []
    for block in re.split(r"\n\s*\n", text):
        entry = Entry()
        current = ""
        for line in block.splitlines():
            if line.startswith(CHECK_MARK):
                entry.check = line.removeprefix(CHECK_MARK)
            if not line.strip() or line.startswith("#"):
                continue
            match = _FIELD.match(line)
            if match is None or (match.group(1) is None and not current):
                raise CatalogueError(f"not a catalogue line: {line}")
            name, number, value = match.group(1), match.group(2), unquote(match.group(3))
            current = f"{name}{number or ''}" if name else current
            if current == "msgctxt":
                entry.context += value
            elif current == "msgid":
                entry.msgid += value
            elif current == "msgid_plural":
                entry.plural = (entry.plural or "") + value
            else:
                form = int(current.removeprefix("msgstr") or 0)
                entry.forms[form] = entry.forms.get(form, "") + value
        if entry.msgid:
            entries.append(entry)
    return entries


def placeholders(text: str) -> tuple[list[str], list[str]]:
    """The `%s` formats of `text` in their order, and its `{names}` in any order."""
    return _FORMAT.findall(text), sorted(_NAMED.findall(text))


def _outer_space(text: str) -> tuple[str, str]:
    return text[: len(text) - len(text.lstrip())], text[len(text.rstrip()) :]


def problems_of(
    template: list[Entry], catalogue: list[Entry], plural_forms: int = PLURAL_FORMS, complete: bool = True
) -> list[str]:
    """One sentence per fault of `catalogue` as a translation of `template`; a missing entry is a fault of a
    `complete` one."""
    found: list[str] = []
    translated: dict[Key, Entry] = {}
    for entry in catalogue:
        if entry.key in translated:
            found.append(f"twice: {_shown(entry)}")
        translated[entry.key] = entry
    for source in template:
        entry = translated.pop(source.key, None)
        if entry is None:
            if complete:
                found.append(f"missing: {_shown(source)}")
            continue
        if entry.plural != source.plural:
            found.append(f"another plural source: {_shown(source)}")
            continue
        count = 1 if source.plural is None else plural_forms
        if sorted(entry.forms) != list(range(count)) or not all(entry.forms.values()):
            found.append(f"not translated: {_shown(source)}")
            continue
        for form in entry.forms.values():
            if placeholders(form) != placeholders(source.msgid):
                found.append(f"other placeholders: {_shown(source)} -> {form!r}")
            if form.count("\n") != source.msgid.count("\n") or _outer_space(form) != _outer_space(
                source.msgid
            ):
                found.append(f"other line breaks or outer spaces: {_shown(source)} -> {form!r}")
    found.extend(f"left over: {_shown(entry)}" for entry in translated.values())
    return found


def _shown(entry: Entry) -> str:
    return repr(entry.msgid) + (f" ({entry.context})" if entry.context else "")


def render(
    template: list[Entry],
    catalogue: list[Entry],
    header: str = HEADER,
    plural_forms: int = PLURAL_FORMS,
    complete: bool = True,
) -> str:
    """The catalogue's text: the template's entries in its order, with the translations it has. One that is
    not `complete` leaves out the entries without a translation."""
    kept = {entry.key: entry for entry in catalogue}
    blocks = [header]
    for source in template:
        entry = kept.get(source.key)
        forms = entry.forms if entry is not None and entry.plural == source.plural else {}
        if not complete and not any(forms.values()):
            continue
        lines = [CHECK_MARK + entry.check] if entry is not None and entry.check else []
        lines += [f"msgctxt {quote(source.context)}"] if source.context else []
        lines.append(f"msgid {quote(source.msgid)}")
        if source.plural is None:
            lines.append(f"msgstr {quote(forms.get(0, ''))}")
        else:
            lines.append(f"msgid_plural {quote(source.plural)}")
            lines.extend(f"msgstr[{form}] {quote(forms.get(form, ''))}" for form in range(plural_forms))
        blocks.append("\n".join(lines) + "\n")
    return "\n".join(blocks)


def read(path: Path) -> list[Entry]:
    return parse(path.read_text(encoding="utf-8")) if path.exists() else []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--update", action="store_true", help="rewrite the catalogue in the template's order")
    args = parser.parse_args(argv)
    import message_catalogue

    template = read(TEMPLATE)
    if args.update:
        CZECH.write_bytes(render(template, read(CZECH)).encode("utf-8"))
        german = render(template, read(GERMAN), GERMAN_HEADER, GERMAN_FORMS, complete=False)
        GERMAN.write_bytes(german.encode("utf-8"))
        message_catalogue.update(message_catalogue.CZECH)
        message_catalogue.update(message_catalogue.GERMAN)
    messages = message_catalogue.tables()
    found = problems_of(template, read(CZECH))
    found += message_catalogue.problems_of(messages, message_catalogue.load())
    german = read(GERMAN)
    found += [f"German, {problem}" for problem in problems_of(template, german, GERMAN_FORMS, complete=False)]
    german_messages = message_catalogue.load(message_catalogue.GERMAN)
    faults = message_catalogue.problems_of(messages, german_messages, message_catalogue.GERMAN)
    found += [f"German, {fault}" for fault in faults]
    for problem in found:
        print(problem.encode("ascii", "backslashreplace").decode("ascii"))
    print(f"check_catalogue: {len(template)} texts and {len(messages)} messages, {len(found)} problems")
    print(f"check_catalogue: {len(german)} of {len(template)} texts are in German")
    in_german = len(messages) - len(message_catalogue.missing(messages, german_messages))
    print(f"check_catalogue: {in_german} of {len(messages)} messages are in German")
    words = [word for word in message_catalogue.load().words if word not in german_messages.words]
    print(f"check_catalogue: {len(words)} words of the messages are not in German")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
