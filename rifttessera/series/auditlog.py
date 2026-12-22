"""Append-only series log (F12)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Callable

Clock = Callable[[], str]


def utc_clock() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class LogEntry:
    seq: int
    series_id: str
    action: str
    detail: str
    actor: str
    at: str
    reason: str | None = None


class AuditLog:
    def __init__(self, clock: Clock = utc_clock) -> None:
        self._entries: list[LogEntry] = []
        self._clock = clock

    def append(self, series_id: str, action: str, detail: str, actor: str, reason: str | None = None) -> LogEntry:
        entry = LogEntry(len(self._entries) + 1, series_id, action, detail, actor, self._clock(), reason)
        self._entries.append(entry)
        return entry

    def entries(self, series_id: str | None = None) -> tuple[LogEntry, ...]:
        return tuple(e for e in self._entries if series_id is None or e.series_id == series_id)

    def export_jsonl(self, series_id: str | None = None) -> str:
        return "".join(json.dumps(asdict(e), sort_keys=True) + "\n" for e in self.entries(series_id))

    @staticmethod
    def parse_jsonl(text: str) -> list[LogEntry]:
        return [LogEntry(**json.loads(line)) for line in text.splitlines() if line.strip()]
