"""Chapter 41 of the manual says what the lessons of the tutorial say (T-323, contract 6)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import gen_walkthrough  # noqa: E402


def test_the_chapter_is_what_the_lessons_say_now(capsys: pytest.CaptureFixture[str]) -> None:
    code = gen_walkthrough.main(["--check"])
    assert code == 0, capsys.readouterr().out


@pytest.mark.parametrize("language", ["en", "cs"])
def test_every_step_is_in_the_chapter_and_every_lesson_has_its_picture(language: str) -> None:
    text = gen_walkthrough.render(language)
    lessons = gen_walkthrough.lessons()
    assert text.count("\n## ") == len(lessons)
    assert sum(line.lstrip()[:1].isdigit() and ". **" in line for line in text.splitlines()) == sum(
        len(lesson["steps"]) for lesson in lessons
    )
    assert "[" not in "".join(line for line in text.splitlines() if ". **" in line)
    for lesson in lessons:
        assert (ROOT / "docs" / "manual" / "img" / gen_walkthrough.picture_of(lesson)).is_file()


def test_a_changed_lesson_makes_the_chapter_stale(monkeypatch: pytest.MonkeyPatch) -> None:
    changed = gen_walkthrough.lessons()
    changed[0]["steps"][0]["title"] = "Tutorial"
    monkeypatch.setattr(gen_walkthrough, "lessons", lambda: changed)
    assert gen_walkthrough.main(["--check"]) == 1
