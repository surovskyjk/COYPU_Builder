"""T-254 contract 8 (F278): `section_by_ref` parses a project's copy of a section once per text. The memo is
keyed by the SHA-256 of the text, so an edited section with the same name is parsed anew; it belongs to one
project, so another session's project parses for itself; and it holds at most its limit."""

from __future__ import annotations

import pytest

from coypu_document.definitions import record_of
from coypu_server import sections
from coypu_server.section_memo import MEMO_LIMIT, SectionMemo, text_key
from coypu_server.session import ProjectState


@pytest.fixture
def parses(monkeypatch) -> list[str]:
    """The texts `sections._load` parses, in order (the built-in catalogue is read before)."""
    sections.builtin_sections()
    seen: list[str] = []
    real = sections._load

    def counted(name: str, source: str, text: str):
        seen.append(text)
        return real(name, source, text)

    monkeypatch.setattr(sections, "_load", counted)
    return seen


def _text() -> str:
    (first, *_rest) = [item for item in sections.builtin_sections() if item.section is not None]
    assert first.text is not None
    return first.text


def _held(project: ProjectState, text: str, name: str = "mine") -> str:
    record = record_of(sections.SECTION_KIND, name, None, text)
    project.definitions[record.sha256] = record
    return record.sha256


def test_a_project_copy_is_parsed_once_for_many_reads(parses):
    project = ProjectState("p")
    digest = _held(project, _text())
    first = sections.section_by_ref(project, digest)
    for _ in range(5):
        assert sections.section_by_ref(project, digest) is first
    assert parses == [_text()]
    assert first.sha256 == digest


def test_an_edited_section_with_the_same_name_is_parsed_from_its_new_text(parses):
    project = ProjectState("p")
    text = _text()
    edited = text + "\n# edited\n"
    old = sections.section_by_ref(project, _held(project, text, "same"))
    new = sections.section_by_ref(project, _held(project, edited, "same"))
    assert (old.sha256, new.sha256) == (text_key(text), text_key(edited))
    assert parses == [text, edited]
    assert sections.section_by_ref(project, text_key(text)) is old


def test_each_project_keeps_its_own_parses(parses):
    one, other = ProjectState("one"), ProjectState("other")
    text = _text()
    sections.section_by_ref(one, _held(one, text))
    sections.section_by_ref(other, _held(other, text))
    assert parses == [text, text]
    assert len(one.section_parses) == len(other.section_parses) == 1


def test_the_memo_holds_at_most_its_limit_and_drops_the_least_recently_used():
    memo: SectionMemo[str] = SectionMemo(limit=2)
    made: list[str] = []

    def parse(text: str) -> str:
        made.append(text)
        return text.upper()

    assert memo.parsed("a", parse) == "A"
    assert memo.parsed("b", parse) == "B"
    assert memo.parsed("a", parse) == "A"
    assert memo.parsed("c", parse) == "C"
    assert len(memo) == 2
    assert memo.parsed("a", parse) == "A"
    assert memo.parsed("b", parse) == "B"
    assert made == ["a", "b", "c", "b"]
    assert MEMO_LIMIT >= 16
