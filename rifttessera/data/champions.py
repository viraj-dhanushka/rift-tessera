"""Versioned champion list."""
from __future__ import annotations

from collections import Counter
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


def with_observed_roles(base: ChampionList, matches, min_share: float = 0.1) -> ChampionList:
    """`base` with each champion's roles replaced by the ones seen in `matches`, most common first,
    keeping roles with at least `min_share` of its picks. Champions never picked keep their listed
    roles; champions missing from the list are added."""
    seen: dict[str, Counter] = {}
    for m in matches:
        for g in m.games:
            for a in g.actions:
                c = seen.setdefault(a.champion, Counter())
                if a.role:
                    c[a.role] += 1
    roles = dict(base.roles)
    for champ, c in seen.items():
        n = sum(c.values())
        kept = tuple(r for r, k in sorted(c.items(), key=lambda x: (-x[1], x[0])) if k >= min_share * n)
        if kept:
            roles[champ] = kept
        else:
            roles.setdefault(champ, ())
    return ChampionList(base.version, base.patch, f"{base.source} Roles replaced by those observed in the match data.", roles)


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
