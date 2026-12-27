"""Write client/locale/coypu.pot from every tr() and tr_n() literal in the client (ADR 0019, T-168).

The template is deterministic: entries sort by context and msgid, and references by path and line.
`--check` exits 1 when the template on disk is not what the sources give, so a new user-visible string cannot
ship without its entry. A tr() whose first argument is not a literal is an error unless
tools/strings_allow.txt lists it as a passthrough key.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
POT_PATH = REPO_ROOT / "client" / "locale" / "coypu.pot"

_spec = importlib.util.spec_from_file_location(
    "check_strings", Path(__file__).resolve().with_name("check_strings.py")
)
assert _spec is not None and _spec.loader is not None
checker = importlib.util.module_from_spec(_spec)
sys.modules["check_strings"] = checker
_spec.loader.exec_module(checker)

HEADER = (
    "# Translation template of the COYPU Builder client, written by tools/extract_strings.py.\n"
    "# Do not edit by hand.\n"
    'msgid ""\n'
    'msgstr ""\n'
    '"Project-Id-Version: COYPU Builder\\n"\n'
    '"MIME-Version: 1.0\\n"\n'
    '"Content-Type: text/plain; charset=UTF-8\\n"\n'
    '"Content-Transfer-Encoding: 8bit\\n"\n'
)

LESSONS = Path("client") / "addons" / "coypu_tour" / "lessons"
_LESSON_TEXT = re.compile(r'^\s*"(?:title|summary|text|end)": ("(?:[^"\\]|\\.)*"),?$')
_ESCAPES = {"n": "\n", "t": "\t", '"': '"', "\\": "\\"}


@dataclass
class Entry:
    context: str
    msgid: str
    plural: str | None = None
    references: set[tuple[str, int]] = field(default_factory=set)


class ExtractError(ValueError):
    pass


def decode(literal: str) -> str:
    """The text a GDScript literal holds, for the escapes the client uses."""
    return re.sub(r"\\(.)", lambda match: _ESCAPES.get(match.group(1), match.group(0)), literal)


def quote(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    return '"' + escaped + '"'


def collect(root: Path, allow: list | None = None) -> list[Entry]:
    """Every tr() and tr_n() literal under `root`/client, merged by context, msgid and plural form."""
    entries_allow = checker.load_allow_list() if allow is None else allow
    client = root / "client"
    paths = sorted(path for path in client.rglob("*.gd") if "gdUnit4" not in path.parts)
    scans = checker.scan_paths(root, paths)
    entries: dict[tuple[str, str, str | None], Entry] = {}
    problems: list[str] = []
    for scan in scans:
        for call in scan.tr_calls:
            if call.message is None:
                finding = checker.Finding(
                    call.path,
                    call.line,
                    "tr() takes a literal first argument",
                    "passthrough",
                    (call.first_source,),
                )
                if not checker.is_allowed(finding, entries_allow):
                    problems.append(
                        f"{call.path}:{call.line}: tr() takes a literal first argument, "
                        f"not {call.first_source}"
                    )
                continue
            message = decode(call.message)
            plural = decode(call.plural) if call.plural is not None else None
            context = decode(call.context) if call.context is not None else ""
            key = (context, message, plural)
            entry = entries.get(key)
            if entry is None:
                entry = Entry(context, message, plural)
                entries[key] = entry
            entry.references.add((call.path, call.line))
    for path, line, message in lesson_texts(root):
        entry = entries.setdefault(("", message, None), Entry("", message))
        entry.references.add((path, line))
    if problems:
        raise ExtractError("\n".join(problems))
    return sorted(entries.values(), key=lambda entry: (entry.context, entry.msgid, entry.plural or ""))


def lesson_texts(root: Path) -> list[tuple[str, int, str]]:
    """The texts of the tutorial's lessons (T-323), which are data: path, line and the English text."""
    found: list[tuple[str, int, str]] = []
    for path in sorted((root / LESSONS).glob("*.json")):
        relative = path.relative_to(root).as_posix()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            match = _LESSON_TEXT.match(line)
            if match:
                found.append((relative, number, json.loads(match.group(1))))
    return found


def render(entries: list[Entry]) -> str:
    lines = [HEADER]
    for entry in entries:
        lines.append("")
        lines.append("#: " + " ".join(f"{path}:{line}" for path, line in sorted(entry.references)))
        if entry.context:
            lines.append("msgctxt " + quote(entry.context))
        lines.append("msgid " + quote(entry.msgid))
        if entry.plural is None:
            lines.append('msgstr ""')
        else:
            lines.append("msgid_plural " + quote(entry.plural))
            lines.append('msgstr[0] ""')
            lines.append('msgstr[1] ""')
    return "\n".join(lines) + "\n"


def build_template(root: Path, allow: list | None = None) -> str:
    return render(collect(root, allow))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if the template on disk is out of date")
    parser.add_argument(
        "--root", type=Path, default=REPO_ROOT, help="repository root to read (tests use a copy)"
    )
    parser.add_argument(
        "--out", type=Path, default=None, help="template path (default client/locale/coypu.pot)"
    )
    args = parser.parse_args(argv)
    try:
        text = build_template(args.root)
    except ExtractError as error:
        print(f"extract_strings: {error}", file=sys.stderr)
        return 2
    out = args.out if args.out is not None else args.root / "client" / "locale" / "coypu.pot"
    if args.check:
        current = out.read_bytes().decode("utf-8") if out.exists() else ""
        if current != text:
            print(
                f"extract_strings: {out.as_posix()} is out of date: run tools/extract_strings.py",
                file=sys.stderr,
            )
            return 1
        print(f"extract_strings: {out.as_posix()} is up to date")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(text.encode("utf-8"))
    print(f"extract_strings: wrote {out.as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
