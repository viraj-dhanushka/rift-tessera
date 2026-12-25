"""Print an opponent brief from generated sample data.

    python -m rifttessera.brief "Ember Tide" --us "Granite Owls"
"""
from __future__ import annotations

import argparse

from rifttessera.data.sample import TEAM_NAMES, generate
from rifttessera.forecast.simulate import run_forecast, risk_list
from rifttessera.scouting.shift import shift_map
from rifttessera.scouting.tendencies import draft_dna
from rifttessera.series.rules import builtin_ruleset


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Print an opponent brief from generated sample data.")
    ap.add_argument("opponent", choices=TEAM_NAMES)
    ap.add_argument("--us", choices=TEAM_NAMES, default=None)
    ap.add_argument("--seed", type=int, default=7, help="sample data seed")
    ap.add_argument("--min-sample", type=int, default=5)
    ap.add_argument("--sims", type=int, default=2000)
    args = ap.parse_args(argv)
    us = args.us or next(t for t in TEAM_NAMES if t != args.opponent)

    data = generate(args.seed)
    print(f"Source: GENERATED sample data (seed {args.seed}), not real matches.\n")

    dna = draft_dna(data.matches, args.opponent, min_sample=args.min_sample)
    print(f"== {args.opponent}: Draft DNA ({dna.games} games, {dna.series} series, min sample {dna.min_sample})")
    for t in dna.top:
        print(f"  - {t}")
    print("  Most banned by them: " + ", ".join(f"{s.champion} {s.overall}" for s in dna.bans_by[:5]))
    print("  First-rotation picks: " + ", ".join(f"{s.champion} {s.overall}" for s in dna.first_rotation_picks[:5]))
    if dna.flex:
        print("  Flex picks: " + ", ".join(f"{f.champion} ({'/'.join(r for r, _ in f.roles)})" for f in dna.flex))

    sm = shift_map(data.matches, args.opponent, min_sample=args.min_sample)
    print(f"\n== {args.opponent}: Fearless Shift Map ({sm.series} Fearless series)")
    for c in sm.columns:
        flag = " LOW SAMPLE" if c.low_sample else ""
        top = ", ".join(f"{name} {r.count}/{r.total}" for name, r in c.picks[:4])
        print(f"  Game {c.number} ({c.games} game{'' if c.games == 1 else 's'}{flag}): {top}")
    print(f"  Saved for later = {sm.saved_rule}")
    for line in sm.summary:
        print(f"  - {line}")

    fc = run_forecast((data.team(us), data.team(args.opponent)), data.pools, builtin_ruleset("hard_fearless"),
                      "bo5", seed=1, n_sims=args.sims)
    print(f"\n== Pool forecast, {us} vs {args.opponent}, Bo5 hard Fearless ({fc.label}, {fc.n_sims} runs, seed {fc.seed})")
    for team in (args.opponent, us):
        risks = risk_list(fc, team)
        print(f"  {team}:" + ("" if risks else " no player falls under the threshold"))
        for r in risks:
            print(f"    - {r.text}")


if __name__ == "__main__":
    main()
