"""Packaged copies of two steering files (packaging fix, 2026-12-03; no spec).

A uvx or pip install of Ghost has only the `ghost`, `mcp_server` and `web` packages, not the repository's
`.kiro/steering/` folder. `ghost/data/` holds byte-identical copies of the two steering files the engine reads, and
the engine falls back to them only when the repository files are missing. No LibreOffice.
"""
from __future__ import annotations

import fnmatch
import tomllib
from pathlib import Path

import pytest

import ghost.handoff as handoff
import ghost.router.thresholds as thresholds
from ghost.router.thresholds import ThresholdError, load_thresholds

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "ghost" / "data"
STEERING = ROOT / ".kiro" / "steering"
NAMES = ("routing-thresholds.md", "excel-semantics.md")


def test_the_packaged_copies_are_byte_identical_to_the_steering_files_and_nothing_else_is_there():
    assert sorted(p.name for p in DATA.iterdir()) == sorted(NAMES)
    for name in NAMES:
        assert (DATA / name).read_bytes() == (STEERING / name).read_bytes(), name


def test_thresholds_fall_back_to_the_packaged_copy_when_the_steering_file_is_missing(tmp_path, monkeypatch):
    expected = load_thresholds(STEERING / "routing-thresholds.md")
    monkeypatch.setattr(thresholds, "default_path", lambda: tmp_path / "missing" / "routing-thresholds.md")
    assert load_thresholds() == expected


def test_thresholds_name_both_paths_when_neither_exists(tmp_path, monkeypatch):
    a = tmp_path / "a" / "routing-thresholds.md"
    b = tmp_path / "b" / "routing-thresholds.md"
    monkeypatch.setattr(thresholds, "default_path", lambda: a)
    monkeypatch.setattr(thresholds, "packaged_path", lambda: b)
    with pytest.raises(ThresholdError) as exc:
        load_thresholds()
    assert str(a) in str(exc.value) and str(b) in str(exc.value)


def test_an_explicit_thresholds_path_behaves_as_before(tmp_path):
    with pytest.raises(ThresholdError, match="cannot read"):
        load_thresholds(tmp_path / "nope.md")


def test_the_semantics_table_falls_back_to_the_packaged_copy(tmp_path, monkeypatch):
    in_checkout = handoff._semantics_text()
    assert not in_checkout.startswith("---")
    packaged = Path(handoff.__file__).resolve().parent / "data" / "excel-semantics.md"
    monkeypatch.setattr(handoff, "_semantics_candidates",
                        lambda: [tmp_path / "missing-1.md", tmp_path / "missing-2.md", packaged])
    assert handoff._semantics_text() == in_checkout


def test_the_semantics_error_is_unchanged_when_no_copy_exists(tmp_path, monkeypatch):
    monkeypatch.setattr(handoff, "_semantics_candidates", lambda: [tmp_path / "missing.md"])
    with pytest.raises(handoff.HandoffError, match="the Excel semantics table was not found in this installation"):
        handoff._semantics_text()


def test_pyproject_ships_the_data_files_with_the_ghost_package():
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    globs = cfg["tool"]["setuptools"]["package-data"]["ghost"]
    assert "data/*.md" in globs
    matched = sorted(p.name for p in (ROOT / "ghost").glob("data/*.md") if fnmatch.fnmatch(f"data/{p.name}", "data/*.md"))
    assert matched == sorted(NAMES)
