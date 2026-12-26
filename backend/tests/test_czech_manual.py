"""The Czech manual names commands as the Czech interface shows them, and its links lead somewhere (T-316)."""

from __future__ import annotations

import functools
import re
from pathlib import Path

import pytest

from test_czech_catalogue import CHECK, REPO

MANUAL = REPO / "docs" / "manual" / "cs"
BOLD = re.compile(r"\*\*([^*]+(?:\*[^*]+)*?)\*\*", re.S)
FENCE = re.compile(r"^[ >]*```.*?^[ >]*```", re.S | re.M)
LINK = re.compile(r"\]\(([^)\s]+)\)")
# The names between the menu arrows of a path such as "IFC ▾ › Exportovat IFC…".
PATH_ARROW = re.compile(r"\s*[›▸]\s+")
# Marks around a name that the manual may leave out or add: a menu's arrow, an ellipsis, a full stop.
MARKS = " …▾▸:."

# Bold texts that are an English text of the interface and right in the Czech manual all the same, because the
# Czech interface shows them so. Each has its reason.
ALLOWED = {"connecting": "a state of the backend: the status bar shows it untranslated"}


def prose(markdown: str) -> str:
    return FENCE.sub("", markdown)


def names(text: str) -> set[str]:
    """A catalogue text and the name in its first line: a tooltip repeats the command's name there."""
    return {" ".join(part.split()).strip(MARKS) for part in (text, text.split("\n", 1)[0])}


@functools.cache
def interface_texts() -> tuple[set[str], set[str]]:
    english = {n for entry in CHECK.read(CHECK.TEMPLATE) for n in names(entry.msgid)}
    english |= {n for entry in CHECK.read(CHECK.TEMPLATE) if entry.plural for n in names(entry.plural)}
    czech = {n for entry in CHECK.read(CHECK.CZECH) for form in entry.forms.values() for n in names(form)}
    return english - {""}, czech


def english_bolds(markdown: str, english: set[str], czech: set[str]) -> list[str]:
    """The bold texts with a step of a menu path that is an English interface text and no Czech one."""
    found = []
    for match in BOLD.finditer(prose(markdown)):
        shown = " ".join(match[1].split())
        for step in PATH_ARROW.split(shown):
            name = step.strip(MARKS)
            if name in english and name not in czech and name not in ALLOWED:
                found.append(shown)
                break
    return found


def anchors(markdown: str) -> set[str]:
    """The anchors of a page as GitHub writes them, a repeated heading with its number."""
    found: set[str] = set(re.findall(r'id="([^"]+)"', markdown))
    seen: dict[str, int] = {}
    for heading in re.findall(r"^#+ (.*)$", prose(markdown), re.M):
        plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", re.sub(r"[`*]", "", heading)).strip().lower()
        slug = re.sub(r"[^\w\- ]", "", plain).replace(" ", "-")
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        found.add(f"{slug}-{count}" if count else slug)
    return found


def dead_links(page: Path) -> list[str]:
    dead = []
    for url in LINK.findall(prose(page.read_text(encoding="utf-8"))):
        if re.match(r"[a-z]+:", url):
            continue
        name, _, anchor = url.partition("#")
        target = (page.parent / name).resolve() if name else page
        if not target.exists() or (
            anchor and target.suffix == ".md" and anchor not in anchors(target.read_text(encoding="utf-8"))
        ):
            dead.append(url)
    return dead


CHAPTERS = sorted(MANUAL.glob("*.md"))


@pytest.mark.parametrize("chapter", CHAPTERS, ids=lambda p: p.stem)
def test_no_bold_text_is_an_english_name_of_the_interface(chapter: Path) -> None:
    english, czech = interface_texts()
    assert english_bolds(chapter.read_text(encoding="utf-8"), english, czech) == []


@pytest.mark.parametrize("chapter", CHAPTERS, ids=lambda p: p.stem)
def test_every_link_leads_to_a_page_and_a_heading(chapter: Path) -> None:
    assert dead_links(chapter) == []


def test_every_allowed_exception_is_still_used() -> None:
    bolds = {" ".join(b.split()).strip(MARKS) for p in CHAPTERS for b in BOLD.findall(p.read_text("utf-8"))}
    assert set(ALLOWED) <= bolds


def test_the_check_sees_an_english_name() -> None:
    english = {"Save", "Import pack", "Export IFC", "Model", "Run checks"}
    czech = {"Uložit", "Importovat balíček", "Model", "Spustit kontroly"}
    planted = "**Save**, pak **Import\npack…** a **IFC ▾ › Export IFC…** na kartě **Model** (**Run checks**)."
    assert english_bolds(planted, english, czech) == [
        "Save",
        "Import pack…",
        "IFC ▾ › Export IFC…",
        "Run checks",
    ]
    fixed = "Stiskněte **Uložit** na kartě **Model**, *Save* a `Run checks`.\n\n```\n**Save**\n```\n"
    assert english_bolds(fixed, english, czech) == []


def test_the_check_sees_a_dead_link(tmp_path: Path) -> None:
    page = tmp_path / "a.md"
    (tmp_path / "b.md").write_bytes("# B\n\n## Karta Časová osa\n\n## Dvě\n\n## Dvě\n".encode())
    links = "[1](b.md#karta-časová-osa) [2](b.md#dvě-1) [3](#a) [4](c.md) [5](b.md#karta-timeline)"
    page.write_bytes(f"{links}\n\n## A\n".encode())
    assert dead_links(page) == ["c.md", "b.md#karta-timeline"]
