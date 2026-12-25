"""Rule set loading. Missing values stay "not set"; no defaults are applied."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Union

import yaml

from .models import Phase, Side

NOT_SET = "not set"
FEARLESS_MODES = ("hard_fearless", "soft_fearless", "standard")
RULESET_DIR = Path(__file__).with_name("rulesets")
FIELDS = ("name", "fearless_mode", "phase_order", "bans_carry_over", "source", "effective_date")

Step = tuple[Phase, Side]


class RuleSetError(ValueError):
    pass


@dataclass(frozen=True)
class RuleSet:
    name: str
    fearless_mode: str
    phase_order: Union[tuple[Step, ...], str]
    bans_carry_over: Union[bool, str]
    source: str
    effective_date: str
    description: str = ""

    def missing_fields(self) -> list[str]:
        return [f for f in FIELDS if getattr(self, f) == NOT_SET]

    def require(self, field_name: str):
        value = getattr(self, field_name)
        if value == NOT_SET:
            raise RuleSetError(f"rule set {self.name!r}: {field_name} is not set")
        return value

    @property
    def steps(self) -> tuple[Step, ...]:
        return self.require("phase_order")

    def steps_for(self, first: Side) -> tuple[Step, ...]:
        """The draft order when `first` starts: the rule set's order, with sides swapped if needed."""
        steps = self.steps
        if not steps or steps[0][1] is first:
            return steps
        return tuple((phase, side.other) for phase, side in steps)

    @property
    def is_fearless(self) -> bool:
        return self.fearless_mode in ("hard_fearless", "soft_fearless")


def parse_ruleset(raw: dict) -> RuleSet:
    if not isinstance(raw, dict):
        raise RuleSetError("rule set must be a mapping")

    def get(key: str):
        v = raw.get(key, NOT_SET)
        return NOT_SET if v is None else v

    mode = get("fearless_mode")
    if mode != NOT_SET and mode not in FEARLESS_MODES:
        raise RuleSetError(f"unknown fearless_mode {mode!r}; expected one of {', '.join(FEARLESS_MODES)}")

    order = get("phase_order")
    if order != NOT_SET:
        steps = []
        for i, step in enumerate(order):
            try:
                phase, side = step
                steps.append((Phase(phase), Side(side)))
            except (TypeError, ValueError) as e:
                raise RuleSetError(f"phase_order step {i + 1} is invalid: {step!r}") from e
        order = tuple(steps)

    carry = get("bans_carry_over")
    if carry != NOT_SET and not isinstance(carry, bool):
        raise RuleSetError(f"bans_carry_over must be true or false, got {carry!r}")

    return RuleSet(
        name=str(get("name")),
        fearless_mode=mode,
        phase_order=order,
        bans_carry_over=carry,
        source=str(get("source")),
        effective_date=str(get("effective_date")),
        description=str(raw.get("description") or ""),
    )


def load_ruleset(path: Path | str) -> RuleSet:
    path = Path(path)
    if not path.suffix:
        path = RULESET_DIR / f"{path}.yaml"
    return parse_ruleset(yaml.safe_load(path.read_text(encoding="utf-8")))


@lru_cache(maxsize=None)
def builtin_ruleset(name: str) -> RuleSet:
    path = RULESET_DIR / f"{name}.yaml"
    if not name.isidentifier() or not path.exists():  # a plain name only: this cache is shared and never emptied
        raise RuleSetError(f"no built-in rule set named {name!r}")
    return load_ruleset(path)
