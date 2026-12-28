"""Render chapter 41 of the manual, *Walkthrough*, from the lessons of the tutorial in the app (T-323).

The words of the steps are the lessons' own (`client/addons/coypu_tour/lessons/*.json`), their Czech comes
from `client/locale/cs.po`, and a control named in square brackets is written as the control shows it. What
stands around the lessons is here. Run from backend/: `uv run python ../tools/gen_walkthrough.py`. `--check`
compares the files on disk with what the lessons say now and exits 1 on a difference. Never edit the chapter
by hand.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import textwrap
from pathlib import Path

import check_catalogue

ROOT = Path(__file__).resolve().parent.parent
LESSONS = ROOT / "client" / "addons" / "coypu_tour" / "lessons"
ORDER_SOURCE = ROOT / "client" / "addons" / "coypu_tour" / "tour_lessons.gd"
MANUAL = ROOT / "docs" / "manual"
NAME = "41-walkthrough.md"
WIDTH = 110
BANNER = "<!-- written by tools/gen_walkthrough.py from the tutorial's lessons — do not edit by hand -->"

_CONTROL = re.compile(r"\[([^\]]+)\]")
_ORDER = re.compile(r"const ORDER[^=]*=\s*\[(.*?)\]", re.S)

FRAME = {
    "en": {
        "title": "Walkthrough",
        "links": "[Contents](index.md) · [Česky](../cs/41-walkthrough.md)",
        "intro": (
            "These are the lessons of the tutorial inside the app, in the same words. In the app a small "
            "card stands beside the control that each step is about, and the tour goes on by itself once "
            "you have done the step."
        ),
        "start": (
            "**To start a lesson**, press **Tutorial** on the Start card, or open **Help ▾** at the right "
            "end of the ribbon. The menu ticks the lessons you have finished."
        ),
        "project": (
            "The first lesson works in the sample. The others work in a practice project, a short tram "
            "line, which the app makes if you do not have it. The project you have open is never touched: "
            "before leaving it, the app asks about unsaved changes."
        ),
        "stuck": (
            "**When you are stuck**, **Show me** does the step for you, **Skip this step** goes on "
            "without it, and **Back** returns. Escape hides the card, and a small button in the corner of "
            "the view brings it back."
        ),
        "minutes": "about {} minutes",
        "picture": "Lesson {}: the card of the step “{}” beside its control",
        "end": "Previous: [How accurate is it?](40-accuracy.md) · Next: [Drainage](42-drainage.md)",
    },
    "cs": {
        "title": "Průvodce",
        "links": "[Obsah](index.md) · [English](../en/41-walkthrough.md)",
        "intro": (
            "Tady jsou lekce průvodce, který je přímo v aplikaci, stejnými slovy. V aplikaci stojí malá "
            "karta vedle prvku, kterého se krok týká, a jakmile krok uděláte, průvodce sám pokračuje."
        ),
        "start": (
            "**Lekci spustíte** tlačítkem **Průvodce** na úvodní kartě nebo v nabídce **Nápověda ▾** na "
            "pravém konci pásu karet. Dokončené lekce mají v nabídce zatržítko."
        ),
        "project": (
            "První lekce pracuje v ukázce. Ostatní pracují ve cvičném projektu, krátké tramvajové trati, "
            "který aplikace vytvoří, když ho nemáte. Vašeho otevřeného projektu se průvodce nedotkne: než "
            "ho aplikace zavře, zeptá se na neuložené změny."
        ),
        "stuck": (
            "**Když si nevíte rady**, tlačítko **Ukázat** udělá krok za vás, **Přeskočit tento krok** "
            "pokračuje bez něj a **Zpět** se vrátí. Esc kartu schová a malé tlačítko v rohu pohledu ji "
            "zase ukáže."
        ),
        "minutes": "asi {} min",
        "picture": "Lekce {}: karta kroku „{}“ vedle prvku, kterého se týká",
        "end": "Předchozí: [Jak je to přesné?](40-accuracy.md) · Další: [Odvodnění](42-drainage.md)",
    },
}


def lessons() -> list[dict]:
    """The lessons in the order of the app."""
    found = _ORDER.search(ORDER_SOURCE.read_text(encoding="utf-8"))
    if found is None:
        raise SystemExit(f"gen_walkthrough: no ORDER in {ORDER_SOURCE.name}")
    ids = re.findall(r'"(\w+)"', found.group(1))
    return [json.loads((LESSONS / f"{each}.json").read_text(encoding="utf-8")) for each in ids]


def picture_of(lesson: dict) -> str:
    return f"41-{lesson['id'].replace('_', '-')}.png"


class Texts:
    """The catalogue's texts in one language."""

    def __init__(self, language: str) -> None:
        self._words: dict[tuple[str, str], str] = {}
        if language != "en":
            entries = check_catalogue.read(ROOT / "client" / "locale" / f"{language}.po")
            self._words = {entry.key: entry.forms.get(0, "") for entry in entries}
        self._language = language

    def of(self, key: str, context: str = "") -> str:
        if self._language == "en":
            return key
        text = self._words.get((context, key), "")
        if not text:
            raise SystemExit(f"gen_walkthrough: no {self._language} text for {key!r}")
        return text

    def shown(self, key: str) -> str:
        """`key` in the language, each control's name in bold as the control shows it."""

        def control(match: re.Match[str]) -> str:
            name, _, context = match.group(1).partition("|")
            return f"**{self.of(name, context).removesuffix('…')}**"

        return _CONTROL.sub(control, self.of(key))


def _wrap(text: str, head: str = "") -> str:
    return textwrap.fill(
        text,
        WIDTH,
        initial_indent=head,
        subsequent_indent=" " * len(head),
        break_long_words=False,
        break_on_hyphens=False,
    )


def render(language: str) -> str:
    frame = FRAME[language]
    texts = Texts(language)
    out = [f"# 41. {frame['title']}", BANNER, frame["links"]]
    out += [_wrap(frame[part]) for part in ("intro", "start", "project", "stuck")]
    for number, lesson in enumerate(lessons(), 1):
        out.append(f"## {number}. {texts.of(lesson['title'])}")
        minutes = frame["minutes"].format(lesson["minutes"])
        out.append(_wrap(f"{texts.shown(lesson['summary'])} ({minutes})"))
        out.append(
            "\n".join(
                _wrap(f"**{texts.of(step['title'])}.** {texts.shown(step['text'])}", f"{index}. ")
                for index, step in enumerate(lesson["steps"], 1)
            )
        )
        pictured = next(step for step in lesson["steps"] if step.get("pictured"))
        caption = frame["picture"].format(number, texts.of(pictured["title"]))
        out.append(f"![{caption}](../img/{picture_of(lesson)})")
        out.append(_wrap(texts.shown(lesson["end"])))
    out += ["---", frame["end"]]
    return "\n\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare only; exit 1 on a difference")
    check = parser.parse_args(argv).check
    stale = []
    for language in FRAME:
        path = MANUAL / language / NAME
        text = render(language)
        if not check:
            path.write_bytes(text.encode("utf-8"))
        elif not path.is_file() or path.read_text(encoding="utf-8") != text:
            stale.append(f"{language}/{NAME}")
    if stale:
        print(f"gen_walkthrough: {', '.join(stale)} is out of date: run tools/gen_walkthrough.py")
        return 1
    print(f"gen_walkthrough: {'up to date' if check else 'written'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
