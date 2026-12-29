"""F2 style changes: do a team's later Fearless picks play differently from its first ones?

Styles come from a versioned file (`data/champion_styles.yaml`) and are a judgement, not match data.
Later games change for every team, because the usual champions are gone, so the same change over all
teams is shown beside it.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Mapping, Sequence

import yaml

from rifttessera.series.models import MatchRecord

from .common import DEFAULT_MIN_SAMPLE, Filter, Rate, team_games
from .macro import CLEAR, chance_of_gap
from .shift import is_fearless

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "data" / "champion_styles.yaml"


@dataclass(frozen=True)
class StyleList:
    version: int
    source: str
    names: Mapping[str, str]     # style -> name on screen
    meanings: Mapping[str, str]
    champions: Mapping[str, tuple[str, ...]]


@dataclass(frozen=True)
class StyleRow:
    style: str
    name: str
    meaning: str
    games: tuple[Rate, ...]  # picks with this style in Games 1 to 5, out of picks with a listed champion
    early: Rate              # Games 1 and 2
    late: Rate               # Games 3 to 5
    all_early: Rate          # the same over all teams
    all_late: Rate
    clear: bool              # a change this big would rarely happen by chance


@dataclass(frozen=True)
class StyleShift:
    version: int
    source: str
    rows: tuple[StyleRow, ...]
    unlisted: tuple[str, ...]  # champions this team picked that the file does not cover
    summary: str


def load_styles(path: Path = DEFAULT_PATH) -> StyleList:
    return _load(path)


@lru_cache(maxsize=4)
def _load(path: Path) -> StyleList:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    styles, champions = raw["styles"], {str(c): tuple(s) for c, s in raw["champions"].items()}
    unknown = {s for tags in champions.values() for s in tags} - set(styles)
    if unknown:
        raise ValueError(f"{path.name} uses styles it does not define: {', '.join(sorted(unknown))}")
    return StyleList(int(raw["version"]), str(raw["source"]), {k: v["name"] for k, v in styles.items()},
                     {k: v["what"] for k, v in styles.items()}, champions)


Picks = Mapping[int, Sequence[str]]  # game number -> champions picked


def fearless_picks(matches: Iterable[MatchRecord], team: str | None, flt: Filter | None = None) -> dict[int, list[str]]:
    """Picks by game number in Fearless series, for one team or for all of them."""
    flt = flt or Filter()
    out: dict[int, list[str]] = {n: [] for n in range(1, 6)}
    kept = [m for m in matches if is_fearless(m.ruleset_name)]
    if team is None:
        for m in kept:
            if flt.keep(m):
                for g in m.games:
                    out[g.number] += [a.champion for a in g.picks()]
    else:
        for tg in team_games(kept, team, flt):
            out[tg.game.number] += [a.champion for a in tg.game.picks(team)]
    return out


def _count(picks: Picks, numbers: Iterable[int], style: str, styles: StyleList) -> Rate:
    known = [c for n in numbers for c in picks[n] if c in styles.champions]
    return Rate(sum(style in styles.champions[c] for c in known), len(known), "picks")


def style_shift(matches: Iterable[MatchRecord], team: str, flt: Filter | None = None,
                min_sample: int = DEFAULT_MIN_SAMPLE, styles: StyleList | None = None) -> StyleShift:
    styles = styles or load_styles()
    matches = list(matches)
    ours, everyone = fearless_picks(matches, team, flt), fearless_picks(matches, None, flt)
    enough = all(sum(len(ours[n]) for n in part) >= 5 * min_sample for part in ((1, 2), (3, 4, 5)))
    rows = []
    for s, name in styles.names.items():
        early, late = _count(ours, (1, 2), s, styles), _count(ours, (3, 4, 5), s, styles)
        # Three styles are compared, so the chance of a false alarm is shared between them.
        clear = enough and chance_of_gap(early, late) < CLEAR / len(styles.names)
        rows.append(StyleRow(s, name, styles.meanings[s], tuple(_count(ours, (n,), s, styles) for n in range(1, 6)),
                             early, late, _count(everyone, (1, 2), s, styles), _count(everyone, (3, 4, 5), s, styles), clear))
    unlisted = tuple(sorted({c for cs in ours.values() for c in cs} - set(styles.champions)))
    return StyleShift(styles.version, styles.source, tuple(rows), unlisted, _summary(rows, enough, min_sample))


def _summary(rows: Sequence[StyleRow], enough: bool, min_sample: int) -> str:
    if not enough:
        return f"Too few games to compare: it needs at least {min_sample} early and {min_sample} later games."
    found = [r for r in rows if r.clear]
    if not found:
        return "No clear change in style between Games 1-2 and Games 3-5."
    parts = []
    for r in found:
        more = (r.late.value or 0) > (r.early.value or 0)
        same_way = ((r.all_late.value or 0) > (r.all_early.value or 0)) == more
        parts.append(f"{'More' if more else 'Less'} {r.name.lower()} in Games 3-5: {r.late}, against {r.early} in Games 1-2"
                     + (" (teams overall move the same way)" if same_way else " (teams overall do not)"))
    return ". ".join(parts) + "."
