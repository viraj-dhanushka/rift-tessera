"""F10: turn spreadsheet rows into pool entries, and pools back into CSV.

Nothing is dropped or guessed silently. A champion, player or tier that is not recognised is
listed with its row numbers until the user says what it means or chooses to leave it out, and
the import cannot be applied before that.
"""
from __future__ import annotations

import csv
import difflib
import io
import re
from dataclasses import dataclass, replace
from typing import Iterable, Literal, Mapping, Sequence, get_args

from rifttessera.data.champions import ChampionList
from rifttessera.series.models import ROLES, PoolEntry, Team, Tier

FieldName = Literal["player", "role", "champion", "tier", "note", "games", "win_rate"]
FIELDS: tuple[FieldName, ...] = get_args(FieldName)
SKIP = "__skip__"  # a fix that leaves the value's rows out
Mode = Literal["merge", "replace"]
MODES: tuple[Mode, ...] = get_args(Mode)

HEADERS = {
    "player": ("player", "players", "name", "playername", "summoner", "summonername", "ign"),
    "role": ("role", "roles", "position", "pos", "lane"),
    "champion": ("champion", "champions", "champ", "champs", "pick", "championname"),
    "tier": ("tier", "comfort", "level", "comfortlevel", "status", "priority", "category", "confidence"),
    "note": ("note", "notes", "comment", "comments", "remark", "remarks"),
    "games": ("games", "gamesplayed", "played", "gp"),
    "win_rate": ("winrate", "wr", "winpct", "winspct", "wrpct", "winratepct", "winpercent", "winpercentage"),  # not "win": a count
}
ROLE_WORDS = {
    "top": ("top", "toplane", "toplaner"),
    "jungle": ("jungle", "jungler", "jng", "jgl", "jg"),
    "mid": ("mid", "middle", "midlane", "midlaner"),
    "bot": ("bot", "bottom", "adc", "botlane", "botlaner", "adcarry", "marksman"),
    "support": ("support", "supp", "sup"),
}


def _key(s: str) -> str:
    return "".join(ch for ch in s.casefold() if ch.isalnum())


def role_of(text: str) -> str | None:
    k = _key(text)
    return next((r for r, words in ROLE_WORDS.items() if k in words), None)


def tier_of(text: str) -> Tier | None:
    """Only the tier names themselves. "A" or "1" could mean anything, so the user is asked."""
    return next((t for t in Tier if t.value == _key(text)), None)


def guess_mapping(row: Sequence[str]) -> dict[str, int]:
    """Field -> column, from the header names. The first matching column wins."""
    out: dict[str, int] = {}
    for i, cell in enumerate(row):
        k = _key(cell.replace("%", "pct"))
        for f in FIELDS:
            if k and k in HEADERS[f] and f not in out:
                out[f] = i
                break
    return out


def guess_header(rows: Sequence[Sequence[str]], champions: ChampionList) -> int:
    """The header's row number, or 0 if the table starts with data. Titles above a header are common."""
    for n, row in enumerate(rows[:20], 1):
        if any(champions.match(c) for c in row if c):
            return 0
        # "Champions" alone in a row is a title.
        if len(guess_mapping(row)) >= 2 or ("champion" in guess_mapping(row) and sum(map(bool, row)) >= 2):
            return n
    return 0


def suggest(name: str, champions: ChampionList, n: int = 3) -> list[str]:
    """Champions the typed name probably means, best first. They are offered, never applied."""
    k = _key(name)
    if not k:
        return []
    names = sorted(champions.names)
    keys: dict[str, str] = {_key(c): c for c in names}
    out = [c for key, c in keys.items() if len(k) >= 3 and (key.startswith(k) or k in key)]
    out += [c for c in names if "".join(w[0] for w in c.replace("'", " ").split() if w[0].isalpha()).casefold() == k]
    out += [keys[x] for x in difflib.get_close_matches(k, list(keys), n=n, cutoff=0.6)]
    return list(dict.fromkeys(out))[:n]


@dataclass(frozen=True)
class Row:
    row: int
    player: str      # as typed
    champion: str
    entry: PoolEntry | None
    status: str      # ok | unresolved | skipped
    messages: tuple[str, ...] = ()


@dataclass(frozen=True)
class Issue:
    """One value the import does not understand, and every row that has it."""
    field: str       # champion | player | tier
    value: str       # "" is a blank cell
    rows: tuple[int, ...]
    options: tuple[str, ...]  # suggestions, best first
    text: str
    fix: str | None  # what the user chose, if anything


@dataclass(frozen=True)
class Preview:
    rows: tuple[Row, ...]
    issues: tuple[Issue, ...]
    entries: tuple[PoolEntry, ...]

    @property
    def open_issues(self) -> int:
        """Values that still hold up a row. One that is only in rows already left out does not."""
        waiting = {r.row for r in self.rows if r.status == "unresolved"}
        return sum(1 for i in self.issues if i.fix is None and waiting.intersection(i.rows))


def _cell(row: Sequence[str], mapping: Mapping[str, int], field: str) -> str:
    i = mapping.get(field)
    text = row[i].strip() if i is not None and i < len(row) else ""
    # Undo the apostrophe that export puts before text a spreadsheet would read as a formula.
    return text[1:] if text[:1] == "'" and _formula_like(text) else text


def _games(text: str) -> int | None:
    try:
        n = float(text)
    except ValueError:
        return None
    return int(n) if 0 <= n <= 100_000 and n == int(n) else None


def _win_rate(text: str) -> float | None:
    """"62%", "0.62" and "62" all mean 62%. Without a percent sign, 1 or less is a share."""
    pct = text.endswith("%")
    try:
        x = float(text.rstrip("%").strip().replace(",", "."))
    except ValueError:
        return None
    x = x / 100 if pct or x > 1 else x
    return round(x, 4) if 0 <= x <= 1 else None


def preview_import(rows: Sequence[Sequence[str]], header: int, mapping: Mapping[str, int], team: Team,
                   champions: ChampionList, fixes: Mapping[str, Mapping[str, str]] | None = None) -> Preview:
    """What an import would do. `header` is the header's row number (0: none); rows up to it are not data.
    `fixes` is field -> typed value -> what it means (or SKIP)."""
    fixes = fixes or {}
    if "champion" not in mapping:
        raise ValueError("Choose the column that holds the champion.")
    if "player" not in mapping and "role" not in mapping:
        raise ValueError("Choose the column that holds the player or the role.")
    by_name = {_key(p.name): p.name for p in team.players}
    roster = {p.name: p.role for p in team.players}
    issues: dict[tuple[str, str], dict] = {}
    out: list[Row] = []
    seen: dict[tuple[str, str], int] = {}
    above = ("", None)  # the last player or role that was filled in, and who it turned out to be

    def ask(field: str, value: str, number: int, options: Iterable[str], text: str) -> str | None:
        """Record the unknown value; return the user's answer if there is a valid one."""
        valid = {"champion": lambda v: v in champions, "player": lambda v: v in roster,
                 "tier": lambda v: tier_of(v) is not None}[field]
        answer = fixes.get(field, {}).get(value)
        answer = answer if answer == SKIP or (answer is not None and valid(answer)) else None
        it = issues.setdefault((field, value), {"rows": [], "options": [], "text": text, "fix": answer})
        it["rows"].append(number)
        it["options"] = list(dict.fromkeys([*it["options"], *options]))
        return answer

    for n, row in enumerate(rows, 1):
        if n <= header or not any(c.strip() for c in row):
            continue
        raw = {f: _cell(row, mapping, f) for f in FIELDS}
        role = role_of(raw["role"])
        at_role = team.player_for(role).name if role and team.player_for(role) else None
        if not raw["champion"] and not raw["tier"] and not raw["note"] and not raw["games"] and not raw["win_rate"]:
            out.append(Row(n, raw["player"], "", None, "skipped", ("no champion in this row",)))
            if raw["player"] or raw["role"]:  # often a heading for the rows below
                above = (raw["player"] or raw["role"], by_name.get(_key(raw["player"])) if raw["player"] else at_role)
            continue
        messages: list[str] = []
        answers: list[str | None] = []

        champ = champions.match(raw["champion"])
        if champ is None:
            champ = ask("champion", raw["champion"], n, suggest(raw["champion"], champions),
                        f"{raw['champion']!r} is not in the champion list" if raw["champion"] else "The champion cell is blank")
            answers.append(champ)

        # Blank cells under different players, or in different roles, are separate questions.
        who = raw["player"] or (f"role: {raw['role']}" if raw["role"] else f"below: {above[0]}" if above[0] else "")
        player = by_name.get(_key(raw["player"])) if raw["player"] else at_role
        if player is None:
            near = at_role or (above[1] if not raw["player"] and not raw["role"] else None)
            player = ask("player", who, n, [near] if near else [],
                         f"{raw['player']!r} is not on {team.name}'s roster" if raw["player"] else
                         f"{raw['role']!r} is not a role on {team.name}'s roster" if raw["role"] else
                         f"The player cell is blank, below {above[0]!r}" if above[0] else "The player cell is blank")
            answers.append(player)
        elif raw["player"] and raw["role"] and role != roster[player]:
            messages.append(f"the role says {raw['role']!r}; {player} is kept as {roster[player]}")

        if raw["player"] or raw["role"]:
            above = (raw["player"] or raw["role"], player if player != SKIP else None)

        tier = tier_of(raw["tier"])
        if tier is None:
            fix = ask("tier", raw["tier"], n, [],
                      f"{raw['tier']!r} is not a tier" if raw["tier"] else "No tier given")
            answers.append(fix)
            tier = tier_of(fix) if fix and fix != SKIP else None

        if SKIP in answers:
            out.append(Row(n, raw["player"], raw["champion"], None, "skipped", ("left out by you",)))
            continue
        if None in answers:
            out.append(Row(n, raw["player"], raw["champion"], None, "unresolved", tuple(messages)))
            continue

        games = _games(raw["games"]) if raw["games"] else None
        if raw["games"] and games is None:
            messages.append(f"games {raw['games']!r} is not a whole number, so it is left out")
        wr = _win_rate(raw["win_rate"]) if raw["win_rate"] else None
        if raw["win_rate"] and wr is None:
            messages.append(f"win rate {raw['win_rate']!r} is not a percentage, so it is left out")
        elif wr is not None and not games:
            messages.append("win rate left out: it needs the number of games behind it")
            wr = None
        first = seen.get((player, champ))
        if first is not None:
            out.append(Row(n, raw["player"], raw["champion"], None, "skipped",
                           (f"{player} already has {champ} in row {first}, which is used",)))
            continue
        seen[(player, champ)] = n
        out.append(Row(n, raw["player"], raw["champion"],
                       PoolEntry(player, champ, tier, games, wr, raw["note"], "import"), "ok", tuple(messages)))

    return Preview(tuple(out),
                   tuple(Issue(f, v, tuple(i["rows"]), tuple(i["options"]), i["text"], i["fix"]) for (f, v), i in issues.items()),
                   tuple(r.entry for r in out if r.entry))


# ---------- changing a pool ----------

def ordered(entries: Iterable[PoolEntry], team: Team) -> tuple[PoolEntry, ...]:
    """Roster order, then tier, then champion, so equal pools are equal however they were typed."""
    role = {p.name: ROLES.index(p.role) for p in team.players}
    tiers = list(Tier)
    return tuple(sorted(entries, key=lambda e: (role.get(e.player, len(ROLES)), e.player, tiers.index(e.tier), e.champion)))


def merge_entries(current: Sequence[PoolEntry], new: Sequence[PoolEntry], mode: str, team: Team) -> tuple[PoolEntry, ...]:
    """merge: add the new entries and update the ones already there. replace: the players in `new` get
    exactly the new entries. Players who are not in `new` keep their pool either way."""
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}")
    players = {e.player for e in new}
    old = {(e.player, e.champion): e for e in current}
    out = {k: e for k, e in old.items() if mode == "merge" or e.player not in players}
    for e in new:
        k = (e.player, e.champion)
        if mode == "merge" and k in old:  # a cell the file leaves blank does not erase what is known
            was = old[k]
            if e.games is None or (e.games == was.games and e.win_rate is None):
                e = replace(e, games=was.games, win_rate=was.win_rate)
            # A derived note states a game count, so it goes when the count changes.
            if not e.note and (e.games == was.games or not re.fullmatch(rf"{was.games} of the last \d+ games", was.note)):
                e = replace(e, note=was.note)
        if k in old and replace(e, source=old[k].source) == old[k]:
            e = old[k]  # nothing new, so it keeps saying where it came from
        out[k] = e
    return ordered(out.values(), team)


def changes(before: Sequence[PoolEntry], after: Sequence[PoolEntry]) -> dict[str, int]:
    a, b = ({(e.player, e.champion): e for e in x} for x in (before, after))
    strip = lambda e: replace(e, source="")  # noqa: E731
    return {"added": len(b.keys() - a.keys()), "removed": len(a.keys() - b.keys()),
            "updated": sum(1 for k in a.keys() & b.keys() if strip(a[k]) != strip(b[k]))}


# ---------- export ----------

def export_csv(entries: Sequence[PoolEntry], team: Team) -> str:
    """The import format, plus where each entry came from. Importing it again gives the same pool."""
    role = {p.name: p.role for p in team.players}
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow([*FIELDS, "source"])
    for e in ordered(entries, team):
        w.writerow([_safe(x) for x in (e.player, role.get(e.player, ""), e.champion, e.tier.value, e.note,
                                       "" if e.games is None else str(e.games),
                                       "" if e.win_rate is None or not e.games else f"{round(e.win_rate * 100, 2):g}%", e.source)])
    return buf.getvalue()


def _formula_like(text: str) -> bool:
    return text.lstrip("'")[:1] in tuple("=+-@")


def _safe(text: str) -> str:
    """Spreadsheets run a cell that starts like a formula, so mark it as text."""
    return "'" + text if _formula_like(text) else text
