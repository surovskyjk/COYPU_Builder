"""No prose line broken mid-sentence (F178): a docstring or comment paragraph holds no orphan, a short line of
a word or two left between two full lines when a long line was split without reflowing its paragraph.

An orphan is a line of plain words, at most 12 characters, after a prose line longer than 98 characters and
before a prose line of the same paragraph longer than 30. A paragraph's last line, a list item's last line and
a line before code are never orphans. Rewrap the whole paragraph to fix one.
"""

from __future__ import annotations

import io
import re
import tokenize
import warnings
from pathlib import Path

from test_repo_hygiene import REPO_ROOT, checked_files

SKIPPED_PREFIXES = ("client/addons/gdUnit4/",)
WORDS = re.compile(r"[A-Za-z][\w'’,.;:)]*( [\w'’,.;:()]+)?")
LIST_HEAD = re.compile(r"(- |\* |\d+\. )")
OPENER = re.compile(r"[rbuRBU]*(\"\"\"|''')")
CODE_START = ("return", "pass", "break", "continue", "else", "try", "finally")


def _comment(line: str) -> str | None:
    s = line.lstrip()
    if s.startswith("##"):
        return "##"
    return "#" if s.startswith("#") else None


def _text(line: str, comment: str | None) -> str:
    s = line.strip()
    if comment is not None:
        s = s[len(comment) :].strip()
    m = OPENER.match(s)
    return s[m.end() :] if m and comment is None else s


def _docstring_lines(source: str) -> set[int]:
    inside: set[int] = set()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        try:
            for tok in tokenize.generate_tokens(io.StringIO(source).readline):
                if tok.type == tokenize.STRING and OPENER.match(tok.string):
                    inside.update(range(tok.start[0] - 1, tok.end[0]))
        except (tokenize.TokenError, IndentationError):
            pass
    return inside


def orphans(source: str, *, python: bool) -> list[int]:
    """The 1-based numbers of the orphan lines of one source file."""
    lines = source.split("\n")
    prose = _docstring_lines(source) if python else set()
    found = []
    for i in range(1, len(lines) - 1):
        comment = _comment(lines[i])
        if comment is None and i not in prose:
            continue
        if _comment(lines[i - 1]) != comment or _comment(lines[i + 1]) != comment:
            continue
        if comment is None and (i - 1 not in prose or i + 1 not in prose):
            continue
        body = _text(lines[i], comment)
        after = _text(lines[i + 1], comment)
        if not (0 < len(body) <= 12 and WORDS.fullmatch(body) and not body.startswith(CODE_START)):
            continue
        if LIST_HEAD.match(body) or LIST_HEAD.match(after):
            continue
        above = lines[i - 1].rstrip()
        if len(above) > 98 and re.search(r"[A-Za-z]{2}", above) and len(after) > 30:
            found.append(i + 1)
    return found


def violations(root: Path = REPO_ROOT) -> list[str]:
    out = []
    for name in checked_files(root):
        if not name.endswith((".py", ".gd")) or name.startswith(SKIPPED_PREFIXES):
            continue
        path = root / name
        if not path.is_file():
            continue
        source = path.read_text(encoding="utf-8")
        out += [f"{name}:{n}" for n in orphans(source, python=name.endswith(".py"))]
    return out


def test_no_docstring_or_comment_holds_an_orphan_line():
    found = violations()
    assert found == [], "rewrap these paragraphs whole:\n" + "\n".join(found)


LONG = (
    "A long line of prose that runs on and on, until it is about as long as a wrapped line can be: " + "x" * 6
)


def test_an_orphan_in_a_docstring_is_found():
    tail = "and the paragraph goes on for another forty characters."
    source = f'def f():\n    """{LONG}\n    word\n    {tail}"""\n'
    assert orphans(source, python=True) == [3]


def test_an_orphan_in_a_comment_is_found_in_both_languages():
    source = f"# {LONG}\n# two words\n# and the paragraph goes on for another forty characters.\nx = 1\n"
    assert orphans(source, python=True) == [2]
    assert orphans(source.replace("x = 1", "var x := 1"), python=False) == [2]


def test_a_paragraph_end_a_list_item_end_and_a_line_before_code_are_not_orphans():
    item_end = f"# - {LONG}\n#   ends\n# - the next item, long enough to be a line of prose.\n"
    before_code = f"# {LONG}\n# ends\nvalue = compute(something_long_enough_to_count, and_more)\n"
    para_end = f'"""{LONG}\nends.\n\nA new paragraph, long enough to be a line of prose here."""\n'
    assert orphans(item_end, python=True) == []
    assert orphans(before_code, python=True) == []
    assert orphans(para_end, python=True) == []


def test_a_short_line_of_code_inside_a_docstring_example_is_not_an_orphan():
    source = f'"""{LONG}\n    x = 1\nthe paragraph goes on for another forty characters and more."""\n'
    assert orphans(source, python=True) == []
