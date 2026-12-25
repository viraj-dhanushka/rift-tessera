"""Beginner help: every marked word has an explanation, and pages use everyday wording."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "app/web/src"
PAGES = {"index": "draft", "budget": "budget", "scout": "scout", "pools": "pools", "prep": "prep"}
SCRIPT = {"index": "draftroom"}


def _terms() -> set[str]:
    block = re.search(r"const TERMS = \{(.*?)\n\} as const", (SRC / "help.ts").read_text(), re.S)[1]
    return set(re.findall(r"^  (\w+): \[", block, re.M))


@pytest.mark.parametrize("page", PAGES)
def test_each_page_has_help_and_only_known_words(page):
    html = (ROOT / f"app/static/{page}.html").read_text()
    script = (SRC / f"{SCRIPT.get(page, page)}.ts").read_text()
    assert f'initHelp("{PAGES[page]}")' in script
    marked = set(re.findall(r'data-term="(\w+)"', html))
    assert marked <= _terms()


@pytest.mark.parametrize("page", PAGES)
def test_pages_do_not_show_internal_names(page):
    html = (ROOT / f"app/static/{page}.html").read_text()
    text = re.sub(r"<[^>]+>", " ", html)
    assert not re.search(r"\w_\w|\b[FQ]\d+\b", text)


def test_every_explanation_is_used_and_short():
    source = (SRC / "help.ts").read_text()
    for name, meaning in re.findall(r'^  \w+: \["(.*?)", "(.*?)"\],$', source, re.M):
        assert name and 20 <= len(meaning) <= 260, name
    assert len(re.findall(r'^  \w+: \["(.*?)", "(.*?)"\],$', source, re.M)) == len(_terms())
