"""The match data the app runs on: GRID matches when the local store exists, else the generated sample.

    RIFT_DATA=auto    GRID if data/grid/rift.duckdb exists, else sample (default)
    RIFT_DATA=grid    GRID only; fail if the store is missing
    RIFT_DATA=sample  generated sample data (the tests use this; the public demo uses RIFT_PUBLIC=1)
"""
from __future__ import annotations

import os
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rifttessera.model.win import HistoryRule
from rifttessera.pools.derive import DEFAULT_RULE, PoolRule, derive_entries
from rifttessera.series.models import ROLES, EarlyGames, MatchRecord, Player, PoolEntry, Team

from . import sample
from .champions import ChampionList, load_champions, with_observed_roles

LINEUP_GAMES = 10  # a team's current lineup is its most used player per role over this many recent games


@dataclass(frozen=True)
class Dataset:
    source: str  # "generated" or "GRID"
    text: str    # what the banner says about it
    teams: tuple[Team, ...]
    pools: dict[str, tuple[PoolEntry, ...]]
    matches: tuple[MatchRecord, ...]
    champions: ChampionList
    demo_teams: tuple[str, str]  # (us, them)
    seed: int | None = None      # generated data only
    demo_match: str | None = None  # replay this series in the demo; None picks a suitable one
    events: dict[str, str] = field(default_factory=dict, repr=False)  # series id -> event and stage
    history: HistoryRule | None = None  # set for real matches: train only on what came before
    early: EarlyGames = field(default_factory=dict, repr=False)  # how each team's early games went (F8)
    own_copy: bool = False  # public demo: each visitor has a private copy, and the banner says so

    def team(self, name: str) -> Team:
        return next(t for t in self.teams if t.name == name)

    def info(self) -> dict[str, Any]:
        return {"label": self.source, "seed": self.seed, "text": self.text, **({"own_copy": True} if self.own_copy else {})}


def sample_dataset(seed: int = 7) -> Dataset:
    d = sample.generate(seed)
    return Dataset(d.source, "Generated sample data. Not real match data.", d.teams, dict(d.pools), d.matches,
                   load_champions(), ("Granite Owls", "Ember Tide"), seed=seed, early=d.early)


def current_teams(matches: tuple[MatchRecord, ...]) -> tuple[Team, ...]:
    """Each team with its most used player per role over its latest games. `matches` is in date order."""
    lineups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for m in matches:
        for g in m.games:
            for team in m.team_names:
                lineups[team].append({a.role: a.player for a in g.picks(team) if a.role and a.player})
    out = []
    for team, games in sorted(lineups.items(), key=lambda x: x[0].lower()):
        players = []
        for role in ROLES:
            # Latest first, so a tie goes to the player seen most recently.
            c = Counter(g[role] for g in reversed(games[-LINEUP_GAMES:]) if role in g)
            if c:
                players.append(Player(c.most_common(1)[0][0], role))
        out.append(Team(team, tuple(players)))
    return tuple(out)


def derived_pools(matches: tuple[MatchRecord, ...], teams: tuple[Team, ...],
                  rule: PoolRule = DEFAULT_RULE) -> dict[str, tuple[PoolEntry, ...]]:
    """Pools for each current lineup from every game its players played, for any team."""
    picks: dict[str, list[tuple[str, bool]]] = defaultdict(list)
    for m in matches:
        for g in m.games:
            for a in g.picks():
                if a.player:
                    picks[a.player].append((a.champion, g.team_on(a.side) == g.winner))
    return {t.name: tuple(e for p in t.players for e in derive_entries(p.name, picks[p.name], rule)) for t in teams}


def grid_dataset(path: Path | None = None) -> Dataset:
    from . import grid
    matches, events, info, early = grid.load_store(path or grid.STORE)
    teams = current_teams(matches)
    text = (f"Official GRID match data, {info['first_date']} to {info['last_date']}: {info['series']} series, "
            f"{info['games']} games. Licensed for the hackathon only.")
    return Dataset(grid.SOURCE, text, teams, derived_pools(matches, teams), matches,
                   with_observed_roles(load_champions(), matches), ("Cloud9 Kia", "LYON"),
                   demo_match="3000378", events=events, history=HistoryRule(), early=early)


def load_dataset(choice: str | None = None) -> Dataset:
    choice = choice or os.environ.get("RIFT_DATA", "auto")
    if choice not in ("auto", "grid", "sample"):
        raise ValueError(f"RIFT_DATA must be auto, grid or sample, not {choice!r}")
    from . import grid
    if choice == "grid" or (choice == "auto" and grid.STORE.exists()):
        return grid_dataset()
    return sample_dataset()
