"""Checks that every user-visible string in the client is translatable (ADR 0019, T-168).

A string literal that reaches a control goes through `tr()`, or `tr_n()` for a count. The check reads the
GDScript of `client/addons/coypu_*` and `client/scene`, and reports a literal in one of these positions:

- the right-hand side of an assignment to `text`, `tooltip_text`, `title`, `dialog_text` or
  `placeholder_text`;
- an argument of `add_item`, `set_text`, `set_tab_title`, `add_tab`, `set_item_text` or `set_tooltip_text`;
- the `label`, `tip`, `full` or `short` value of a ribbon entry;
- a sentence passed to `status_message.emit`, or a literal joined with `+` to a translated text;
- a `const` or `var` with literal text whose name feeds one of those positions: it must become `tr()` at use.

It also reports a `%` applied inside `tr()`, and a first argument of `tr()` that is not a literal. A literal
or a pass-through that matches `tools/strings_allow.txt` is not reported. Text that is data, a unit after a
number or a technical identifier is listed there, by pattern, with the reason.

Usage, from backend/:  uv run --no-sync python ../tools/check_strings.py [--root DIR]
Exit 0 when clean. Otherwise exit 1 and print one `file:line: message` line per violation.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ALLOW_LIST = REPO_ROOT / "tools" / "strings_allow.txt"
SCANNED_ADDON_PREFIX = "coypu_"
SCANNED_DIRS = ("scene",)

USER_PROPERTIES = frozenset(
    {
        "text",
        "tooltip_text",
        "title",
        "dialog_text",
        "placeholder_text",
        "ok_button_text",
        "cancel_button_text",
    }
)
USER_CALLS = frozenset(
    {
        "add_button",
        "add_item",
        "set_text",
        "set_tab_title",
        "add_tab",
        "set_item_text",
        "set_tooltip_text",
        # the import dialog and the inspector build their rows, captions and notes through these helpers
        "_row",
        "_add_pair",
        "_add_row",
        "_note",
        "_hint_label",
        "_text_or_default",
        "_caption",
        "_wrapped_label",
        "_band_row",
        "status_message.emit",
    }
)
RIBBON_KEYS = frozenset({"label", "tip", "full", "short"})
TRANSLATE_CALLS = frozenset({"tr", "tr_n"})
# In a static function, which has no instance, `tr()` is written as the TranslationServer call it wraps.
TRANSLATION_SERVER_CALLS = {"translate": "tr", "translate_plural": "tr_n"}
ASSIGN_OPS = frozenset({"=", ":=", "+="})
KEYWORDS = frozenset(
    {
        "and", "or", "not", "in", "is", "as", "if", "elif", "else", "for", "while", "return", "match",
        "await",
        "func", "var", "const", "class", "enum", "signal", "static", "assert", "pass", "break", "continue",
        "when",
    }
)  # fmt: skip
TWO_CHAR_OPS = frozenset(
    {"==", "!=", "<=", ">=", "+=", "-=", "*=", "/=", "%=", ":=", "->", "&&", "||", "<<", ">>"}
)
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "'": "'", "\\": "\\", "a": "\a", "b": "\b", "f": "\f"}


@dataclass(frozen=True)
class Token:
    kind: str  # name, number, string, op or newline
    text: str
    line: int
    start: int
    end: int
    enc: int  # the innermost bracket around the token; for a closer, the bracket it closes; -1 at top level
    opens: int = -1  # the bracket this token opens
    prefix: str = ""  # "&" or "^" before a string


@dataclass
class Bracket:
    open: str
    callee: str
    is_call: bool
    parent: int
    is_func: bool
    open_index: int
    close_index: int = -1


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    message: str
    section: str  # "literal" or "passthrough": which allow-list section may excuse it
    subjects: tuple[
        str, ...
    ] = ()  # every value the allow-list must match to excuse the finding; () never excused


@dataclass(frozen=True)
class TrCall:
    path: str
    line: int
    message: str | None  # the literal msgid, or None when the first argument is not a literal
    plural: str | None
    context: str | None
    first_source: str


@dataclass(frozen=True)
class Declaration:
    path: str
    line: int
    name: str
    values: tuple[str, ...]


@dataclass
class FileScan:
    path: str
    findings: list[Finding] = field(default_factory=list)
    declarations: list[Declaration] = field(default_factory=list)
    feeds: set[str] = field(default_factory=set)  # names that reach a user-visible position in this file
    qualified_feeds: set[str] = field(default_factory=set)  # Class.NAME that does, read by every file
    tr_calls: list[TrCall] = field(default_factory=list)


@dataclass(frozen=True)
class AllowEntry:
    section: str
    glob: str
    pattern: re.Pattern[str]


class TokenError(ValueError):
    """A GDScript construct the tokenizer does not read: the file is reported, not silently skipped."""


def _scan_string(source: str, quote_at: int, line: int) -> tuple[str, int]:
    quote = source[quote_at]
    marker = quote * 3 if source.startswith(quote * 3, quote_at) else quote
    pos = quote_at + len(marker)
    out: list[str] = []
    while True:
        if pos >= len(source):
            raise TokenError(f"line {line}: unterminated string")
        if source.startswith(marker, pos):
            return "".join(out), pos + len(marker)
        char = source[pos]
        if char == "\\" and pos + 1 < len(source):
            escaped = source[pos + 1]
            hexdigits = source[pos + 2 : pos + 6]
            if (
                escaped == "u"
                and len(hexdigits) == 4
                and all(c in "0123456789abcdefABCDEF" for c in hexdigits)
            ):
                out.append(chr(int(hexdigits, 16)))
                pos += 6
                continue
            out.append(ESCAPES.get(escaped, "\\" + escaped))
            pos += 2
            continue
        out.append(char)
        pos += 1


def tokenize(source: str) -> tuple[list[Token], list[Bracket]]:
    tokens: list[Token] = []
    brackets: list[Bracket] = []
    stack: list[int] = []
    line = 1
    pos = 0
    length = len(source)

    def enclosing() -> int:
        return stack[-1] if stack else -1

    while pos < length:
        char = source[pos]
        if char == "#":
            newline = source.find("\n", pos)
            pos = length if newline < 0 else newline
        elif char in " \t\r\ufeff":
            pos += 1
        elif char == "\n":
            if not stack:
                tokens.append(Token("newline", "\n", line, pos, pos + 1, -1))
            line += 1
            pos += 1
        elif char == "\\" and source.startswith("\n", pos + 1):
            line += 1
            pos += 2
        elif char in "\"'" or (char in "&^" and source[pos + 1 : pos + 2] in ('"', "'")):
            prefix = "" if char in "\"'" else char
            quote_at = pos + len(prefix)
            value, end = _scan_string(source, quote_at, line)
            tokens.append(Token("string", value, line, pos, end, enclosing(), prefix=prefix))
            line += source.count("\n", pos, end)
            pos = end
        elif char.isalpha() or char == "_":
            end = pos + 1
            while end < length and (source[end].isalnum() or source[end] == "_"):
                end += 1
            tokens.append(Token("name", source[pos:end], line, pos, end, enclosing()))
            pos = end
        elif char.isdigit():
            end = pos + 1
            while end < length and (source[end].isalnum() or source[end] in "._"):
                end += 1
            tokens.append(Token("number", source[pos:end], line, pos, end, enclosing()))
            pos = end
        else:
            width = 2 if source[pos : pos + 2] in TWO_CHAR_OPS else 1
            text = source[pos : pos + width]
            if text in ("(", "[", "{"):
                is_call = False
                callee = ""
                is_func = False
                if text == "(" and tokens:
                    previous = tokens[-1]
                    if previous.kind == "name" and previous.text not in KEYWORDS:
                        is_call, callee = True, _canonical_callee(tokens, len(tokens) - 1)
                        is_func = len(tokens) >= 2 and tokens[-2].kind == "name" and tokens[-2].text == "func"
                    elif previous.kind == "op" and previous.text in (")", "]"):
                        is_call = True
                index = len(brackets)
                brackets.append(Bracket(text, callee, is_call, enclosing(), is_func, len(tokens)))
                tokens.append(Token("op", text, line, pos, pos + 1, enclosing(), opens=index))
                stack.append(index)
            elif text in (")", "]", "}"):
                index = stack.pop() if stack else -1
                if index != -1:
                    brackets[index].close_index = len(tokens)
                tokens.append(Token("op", text, line, pos, pos + 1, index))
            else:
                tokens.append(Token("op", text, line, pos, pos + width, enclosing()))
            pos += width
    for bracket in brackets:
        if bracket.close_index == -1:
            raise TokenError(f"token {bracket.open_index}: a bracket is never closed")
    return tokens, brackets


def _statements(tokens: list[Token]) -> list[list[int]]:
    out: list[list[int]] = []
    current: list[int] = []
    for index, token in enumerate(tokens):
        if token.kind == "newline":
            if current:
                out.append(current)
                current = []
        else:
            current.append(index)
    if current:
        out.append(current)
    return out


def _chain(tokens: list[Token], brackets: list[Bracket], index: int) -> list[int]:
    out: list[int] = []
    bracket = tokens[index].enc
    while bracket != -1:
        out.append(bracket)
        bracket = brackets[bracket].parent
    return out


def _canonical_callee(tokens: list[Token], index: int) -> str:
    """The name of the call at `index`, as the rules know it: `TranslationServer.translate` is `tr`."""
    name = tokens[index].text
    if name in TRANSLATION_SERVER_CALLS and index >= 2:
        if tokens[index - 1].text == "." and tokens[index - 2].text == "TranslationServer":
            return TRANSLATION_SERVER_CALLS[name]
    if name == "emit" and index >= 2 and tokens[index - 2].text == "status_message":
        return "status_message.emit"  # the line of the status bar; another signal's text is data
    return name


def _in_translation(brackets: list[Bracket], chain: Iterable[int]) -> bool:
    return any(brackets[b].is_call and brackets[b].callee in TRANSLATE_CALLS for b in chain)


def _innermost_call(brackets: list[Bracket], chain: Iterable[int]) -> int:
    for bracket in chain:
        if brackets[bracket].is_call:
            return bracket
    return -1


def _joined_to_translation(tokens: list[Token], brackets: list[Bracket], index: int) -> bool:
    """Whether the literal at `index` is joined with `+` to a translated text."""
    after, before = index + 1, index - 1
    if after + 1 < len(tokens) and _is_op(tokens[after], "+") and tokens[after + 1].kind == "name":
        name = after + 1
        while name + 2 < len(tokens) and _is_op(tokens[name + 1], "."):
            name += 2
        if _canonical_callee(tokens, name) in TRANSLATE_CALLS:
            return True
    if before < 1 or not _is_op(tokens[before], "+") or not _is_op(tokens[before - 1], ")"):
        return False
    return any(b.close_index == before - 1 and b.is_call and b.callee in TRANSLATE_CALLS for b in brackets)


def _is_op(token: Token, text: str) -> bool:
    return token.kind == "op" and token.text == text


def _arguments(tokens: list[Token], bracket: int, brackets: list[Bracket]) -> list[tuple[int, int]]:
    """The direct arguments of a call, as [start, end) token ranges."""
    info = brackets[bracket]
    ranges: list[tuple[int, int]] = []
    start = info.open_index + 1
    for index in range(info.open_index + 1, info.close_index):
        token = tokens[index]
        if token.enc == bracket and _is_op(token, ","):
            ranges.append((start, index))
            start = index + 1
    if start < info.close_index:
        ranges.append((start, info.close_index))
    return ranges


def _value_end(tokens: list[Token], start: int, enclosing: int) -> int:
    for index in range(start, len(tokens)):
        token = tokens[index]
        if token.enc == enclosing and token.kind == "op" and token.text in (",", ")", "]", "}"):
            return index
    return len(tokens)


def _subscript_key(tokens: list[Token], index: int) -> bool:
    """A string that is the key of a subscript, as in `row["caption"]`: it names a field, it is not text."""
    if index < 2 or index + 1 >= len(tokens):
        return False
    if not (_is_op(tokens[index - 1], "[") and _is_op(tokens[index + 1], "]")):
        return False
    before = tokens[index - 2]
    return before.kind == "name" or _is_op(before, "]") or _is_op(before, ")")


def _is_candidate(tokens: list[Token], index: int, value: str) -> bool:
    """A literal is user text when it has a letter, or when it is the left side of a format."""
    if not value or _subscript_key(tokens, index):
        return False
    if any(char.isalpha() for char in value):
        return True
    return index + 1 < len(tokens) and _is_op(tokens[index + 1], "%")


FORMAT_TAIL = re.compile(r"[-+ #0-9.]*[diouxXeEfFgGcrs]")


def _is_declared_text(tokens: list[Token], brackets: list[Bracket], index: int) -> bool:
    """A literal that a constant or variable holds as text: not a key, a path argument or a format of data."""
    token = tokens[index]
    if token.kind != "string" or token.prefix or _subscript_key(tokens, index):
        return False
    chain = _chain(tokens, brackets, index)
    if _in_translation(brackets, chain) or _innermost_call(brackets, chain) != -1:
        return False
    neighbours = [tokens[i] for i in (index - 1, index + 1) if 0 <= i < len(tokens)]
    if any(_is_op(t, ":") or _is_op(t, "==") or _is_op(t, "!=") for t in neighbours):
        return False
    if FORMAT_TAIL.fullmatch(token.text):
        return False
    return any(char.isalpha() for char in token.text)


def _declared_names(tokens: list[Token], brackets: list[Bracket]) -> set[str]:
    declared: set[str] = set()
    for index, token in enumerate(tokens):
        if token.kind != "name":
            continue
        if (
            index > 0
            and tokens[index - 1].kind == "name"
            and tokens[index - 1].text in ("var", "const", "for")
        ):
            declared.add(token.text)
        if token.enc != -1 and brackets[token.enc].is_func:
            declared.add(token.text)
    return declared


def scan_source(path: str, source: str) -> FileScan:
    tokens, brackets = tokenize(source)
    scan = FileScan(path)
    declared = _declared_names(tokens, brackets)
    assign_ranges: list[tuple[int, int]] = []
    ribbon_ranges: list[tuple[int, int]] = []
    user_ranges: list[tuple[int, int]] = []

    for statement in _statements(tokens):
        for position, index in enumerate(statement):
            token = tokens[index]
            if token.kind != "op" or token.text not in ASSIGN_OPS or token.enc != -1 or position < 1:
                continue
            target = tokens[statement[position - 1]]
            if target.kind != "name":
                continue
            rhs = statement[position + 1 :]
            if not rhs:
                continue
            if any(
                tokens[earlier].kind == "name" and tokens[earlier].text in ("var", "const")
                for earlier in statement[:position]
            ):
                values = tuple(tokens[i].text for i in rhs if _is_declared_text(tokens, brackets, i))
                if values:
                    scan.declarations.append(Declaration(path, target.line, target.text, values))
                continue
            member = position >= 2 and _is_op(tokens[statement[position - 2]], ".")
            if target.text in USER_PROPERTIES and (member or target.text not in declared):
                assign_ranges.append((rhs[0], rhs[-1] + 1))

    for index, token in enumerate(tokens):
        if token.kind == "string" and not token.prefix and token.text in RIBBON_KEYS and token.enc != -1:
            following = tokens[index + 1] if index + 1 < len(tokens) else None
            if following is not None and _is_op(following, ":") and brackets[token.enc].open == "{":
                ribbon_ranges.append((index + 2, _value_end(tokens, index + 2, token.enc)))
        if token.kind == "name" and token.text in USER_CALLS and index + 1 < len(tokens):
            opener = tokens[index + 1]
            if opener.kind == "op" and opener.text == "(" and opener.opens != -1:
                bracket = brackets[opener.opens]
                user_ranges.append((bracket.open_index + 1, bracket.close_index))

    for index, token in enumerate(tokens):
        if (
            token.kind == "name"
            and _canonical_callee(tokens, index) in TRANSLATE_CALLS
            and index + 1 < len(tokens)
        ):
            opener = tokens[index + 1]
            if opener.kind == "op" and opener.text == "(" and opener.opens != -1:
                _check_translation(scan, tokens, brackets, source, index, opener.opens)

    for index, token in enumerate(tokens):
        if token.kind != "string" or token.prefix:
            continue
        chain = _chain(tokens, brackets, index)
        if _in_translation(brackets, chain):
            continue
        inner = _innermost_call(brackets, chain)
        in_user_call = inner != -1 and brackets[inner].callee in USER_CALLS
        in_position = inner == -1 and (
            any(start <= index < end for start, end in assign_ranges)
            or any(start <= index < end for start, end in ribbon_ranges)
        )
        joined = any(map(str.isalpha, token.text)) and _joined_to_translation(tokens, brackets, index)
        if joined or ((in_user_call or in_position) and _is_candidate(tokens, index, token.text)):
            scan.findings.append(
                Finding(
                    path,
                    token.line,
                    f"untranslated text {ascii(token.text)} reaches a control: wrap it in tr()",
                    "literal",
                    (token.text,),
                )
            )

    for start, end in (*assign_ranges, *ribbon_ranges, *user_ranges):
        for index in range(start, end):
            token = tokens[index]
            following = tokens[index + 1] if index + 1 < len(tokens) else None
            if token.kind != "name" or token.text in KEYWORDS:
                continue
            if following is not None and _is_op(following, "("):
                continue
            if not _in_translation(brackets, _chain(tokens, brackets, index)):
                if index > 0 and _is_op(tokens[index - 1], "."):
                    scan.qualified_feeds.add(token.text)
                else:
                    scan.feeds.add(token.text)

    return scan


def _check_translation(
    scan: FileScan, tokens: list[Token], brackets: list[Bracket], source: str, name_index: int, bracket: int
) -> None:
    name = tokens[name_index]
    callee = _canonical_callee(tokens, name_index)
    info = brackets[bracket]
    arguments = _arguments(tokens, bracket, brackets)
    first = arguments[0] if arguments else (info.open_index + 1, info.open_index + 1)
    literal = first[1] - first[0] == 1 and tokens[first[0]].kind == "string" and not tokens[first[0]].prefix
    first_source = source[tokens[first[0]].start : tokens[first[1] - 1].end] if first[1] > first[0] else ""
    if literal:
        plural = None
        context = None
        if callee == "tr_n" and len(arguments) >= 2:
            plural = _literal_at(tokens, arguments[1])
        if callee == "tr" and len(arguments) >= 2:
            context = _literal_at(tokens, arguments[1])
        if callee == "tr_n" and len(arguments) >= 4:
            context = _literal_at(tokens, arguments[3])
        scan.tr_calls.append(
            TrCall(scan.path, name.line, tokens[first[0]].text, plural, context, first_source)
        )
    else:
        scan.tr_calls.append(TrCall(scan.path, name.line, None, None, None, first_source))
        scan.findings.append(
            Finding(
                scan.path,
                name.line,
                f"{callee}() takes a literal first argument, not {ascii(first_source)}: "
                "write the literal, or list the key in [passthrough] of tools/strings_allow.txt",
                "passthrough",
                (first_source,),
            )
        )
    for index in range(info.open_index + 1, info.close_index):
        if tokens[index].enc == bracket and _is_op(tokens[index], "%"):
            scan.findings.append(
                Finding(
                    scan.path,
                    tokens[index].line,
                    f"'%' inside {callee}(): translate the format, then fill it: {callee}(\"...\") % value",
                    "literal",
                )
            )


def _literal_at(tokens: list[Token], argument: tuple[int, int]) -> str | None:
    start, end = argument
    if end - start == 1 and tokens[start].kind == "string" and not tokens[start].prefix:
        return tokens[start].text
    return None


def load_allow_list(path: Path = ALLOW_LIST) -> list[AllowEntry]:
    entries: list[AllowEntry] = []
    section = "literal"
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            if section not in ("literal", "passthrough"):
                raise ValueError(f"{path}:{number}: unknown section {section!r}")
            continue
        glob, separator, pattern = line.partition("\t")
        if not separator:
            raise ValueError(f"{path}:{number}: an entry is '<file glob>', a tab, then a regular expression")
        entries.append(AllowEntry(section, glob.strip(), re.compile(pattern)))
    return entries


def is_allowed(finding: Finding, entries: list[AllowEntry]) -> bool:
    if not finding.subjects:
        return False
    return all(
        any(
            entry.section == finding.section
            and fnmatch.fnmatchcase(finding.path, entry.glob)
            and entry.pattern.fullmatch(subject) is not None
            for entry in entries
        )
        for subject in finding.subjects
    )


def scanned_sources(root: Path) -> list[Path]:
    client = root / "client"
    paths: list[Path] = []
    for addon in sorted((client / "addons").glob(f"{SCANNED_ADDON_PREFIX}*")):
        paths.extend(sorted(addon.rglob("*.gd")))
    for directory in SCANNED_DIRS:
        paths.extend(sorted((client / directory).rglob("*.gd")))
    return paths


def scan_paths(root: Path, paths: list[Path]) -> list[FileScan]:
    scans: list[FileScan] = []
    for path in paths:
        relative = path.relative_to(root).as_posix()
        try:
            scans.append(scan_source(relative, path.read_text(encoding="utf-8")))
        except TokenError as error:
            raise TokenError(f"{relative}: {error}") from error
    return scans


def check_root(root: Path, allow: list[AllowEntry] | None = None) -> list[str]:
    entries = load_allow_list() if allow is None else allow
    scans = scan_paths(root, scanned_sources(root))
    qualified: set[str] = set().union(*(scan.qualified_feeds for scan in scans)) if scans else set()
    findings: list[Finding] = []
    for scan in scans:
        findings.extend(scan.findings)
        for declaration in scan.declarations:
            if declaration.name in scan.feeds or declaration.name in qualified:
                findings.append(
                    Finding(
                        declaration.path,
                        declaration.line,
                        f"{declaration.name} holds untranslated text and feeds a user-visible position: "
                        "use tr() at the point of use",
                        "literal",
                        declaration.values,
                    )
                )
    problems = [
        f"{finding.path}:{finding.line}: {finding.message}"
        for finding in findings
        if not is_allowed(finding, entries)
    ]
    return sorted(set(problems))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check that client user-visible strings go through tr().")
    parser.add_argument(
        "--root", type=Path, default=REPO_ROOT, help="the repository root (default: this one)"
    )
    arguments = parser.parse_args(argv)
    problems = check_root(arguments.root.resolve())
    for problem in problems:
        print(problem)
    if problems:
        print(f"check_strings: {len(problems)} violation(s)")
        return 1
    print("check_strings: every user-visible string is translatable")
    return 0


if __name__ == "__main__":
    sys.exit(main())
