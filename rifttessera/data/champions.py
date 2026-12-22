"""Versioned champion list."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

DEFAULT_PATH = Path(__file__).with_name("champions.yaml")


@dataclass(frozen=True)
class ChampionList:
    version: int
    patch: str
    source: str
    roles: dict[str, tuple[str, ...]]

    @property
    def names(self) -> frozenset[str]:
        return frozenset(self.roles)

    def __contains__(self, name: object) -> bool:
        return name in self.roles

    def for_role(self, role: str) -> list[str]:
        """Champions whose approximate roles include `role`, sorted by name."""
        return sorted(c for c, rs in self.roles.items() if role in rs)

    def match(self, name: str) -> str | None:
        """Return the canonical name for `name`, ignoring case and spacing, or None."""
        key = _norm(name)
        for c in self.roles:
            if _norm(c) == key:
                return c
        return None


def _norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def load_champions(path: Path | None = None) -> ChampionList:
    if path is None:
        return _default()
    return _load(path)


@lru_cache(maxsize=1)
def _default() -> ChampionList:
    return _load(DEFAULT_PATH)


def _load(path: Path) -> ChampionList:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    roles = {str(k): tuple(v) for k, v in raw["champions"].items()}
    return ChampionList(
        version=int(raw["version"]),
        patch=str(raw.get("patch", "not set")),
        source=str(raw.get("source", "not set")),
        roles=roles,
    )
