"""Shared-memory core: versioned records, provenance, confidence, conflicts.

One store is shared by every agent. A memory is keyed (e.g.
``fix:vpn-timeout``); writing a different value for an existing key creates a
new version and runs conflict resolution instead of silently overwriting.
"""
from __future__ import annotations

import itertools
import re
import threading
import time
from dataclasses import asdict, dataclass, field

# How much each provenance class is trusted, independent of the writer's
# self-reported confidence. Verified outcomes outrank guesses.
SOURCE_TRUST = {
    "verified_outcome": 1.0,
    "human_confirmed": 0.9,
    "runbook": 0.8,
    "agent_inference": 0.5,
    "unverified_report": 0.3,
}
CONTESTED_MARGIN = 0.05


@dataclass
class MemoryRecord:
    id: int
    key: str
    value: str
    agent: str
    source: str
    confidence: float
    version: int
    status: str = "active"  # active | superseded | contested
    evidence: str = ""
    created_at: float = field(default_factory=time.time)

    @property
    def score(self) -> float:
        return round(0.7 * self.confidence + 0.3 * SOURCE_TRUST.get(self.source, 0.4), 4)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["score"] = self.score
        return d


@dataclass
class Conflict:
    key: str
    winner_id: int
    loser_id: int
    rationale: str
    contested: bool
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return asdict(self)


class SharedMemory:
    """Thread-safe in-memory store shared by all agents in the process."""

    def __init__(self) -> None:
        self._records: list[MemoryRecord] = []
        self._conflicts: list[Conflict] = []
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def write(self, *, key: str, value: str, agent: str, source: str,
              confidence: float, evidence: str = "") -> MemoryRecord:
        if not key.strip() or not value.strip():
            raise ValueError("key and value must be non-empty")
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        if source not in SOURCE_TRUST:
            raise ValueError(f"unknown source: {source}")
        with self._lock:
            siblings = [r for r in self._records if r.key == key]
            record = MemoryRecord(
                id=next(self._ids), key=key, value=value, agent=agent,
                source=source, confidence=confidence,
                version=len(siblings) + 1, evidence=evidence,
            )
            self._records.append(record)
            current = [r for r in siblings if r.status in ("active", "contested")]
            for old in current:
                if old.value.strip().lower() == value.strip().lower():
                    # Corroboration: same claim, newer record wins quietly.
                    old.status = "superseded"
                    continue
                self._resolve(old, record)
            return record

    def _resolve(self, old: MemoryRecord, new: MemoryRecord) -> None:
        margin = abs(new.score - old.score)
        contested = margin < CONTESTED_MARGIN
        if new.score >= old.score:
            winner, loser = new, old
        else:
            winner, loser = old, new
        if contested:
            # Too close to call: keep both visible, flag for the auditor.
            winner.status = loser.status = "contested"
            rationale = (
                f"scores {old.score} (v{old.version}, {old.agent}/{old.source}) vs "
                f"{new.score} (v{new.version}, {new.agent}/{new.source}) differ by "
                f"{margin:.3f} < {CONTESTED_MARGIN}; both kept as contested"
            )
        else:
            winner.status, loser.status = "active", "superseded"
            rationale = (
                f"v{winner.version} by {winner.agent} ({winner.source}, "
                f"confidence {winner.confidence}, score {winner.score}) beats "
                f"v{loser.version} by {loser.agent} ({loser.source}, "
                f"confidence {loser.confidence}, score {loser.score})"
            )
        self._conflicts.append(Conflict(
            key=new.key, winner_id=winner.id, loser_id=loser.id,
            rationale=rationale, contested=contested))

    def get(self, key: str) -> MemoryRecord | None:
        """Best current record for a key (active beats contested)."""
        with self._lock:
            candidates = [r for r in self._records
                          if r.key == key and r.status != "superseded"]
            if not candidates:
                return None
            return max(candidates, key=lambda r: (r.status == "active", r.score, r.version))

    def search(self, query: str, limit: int = 5) -> list[dict]:
        """Keyword retrieval over current records, relevance-ranked."""
        terms = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 2]
        with self._lock:
            scored = []
            for r in self._records:
                if r.status == "superseded":
                    continue
                haystack = f"{r.key} {r.value} {r.evidence}".lower()
                hits = sum(haystack.count(t) for t in terms)
                if hits:
                    relevance = hits / max(len(terms), 1)
                    scored.append((relevance + 0.25 * r.score, r))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            return [{**r.to_dict(), "relevance": round(s, 3)}
                    for s, r in scored[:limit]]

    def history(self, key: str) -> list[dict]:
        with self._lock:
            return [r.to_dict() for r in self._records if r.key == key]

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "records": [r.to_dict() for r in self._records],
                "conflicts": [c.to_dict() for c in self._conflicts],
                "stats": {
                    "total": len(self._records),
                    "active": sum(r.status == "active" for r in self._records),
                    "contested": sum(r.status == "contested" for r in self._records),
                    "superseded": sum(r.status == "superseded" for r in self._records),
                    "conflicts": len(self._conflicts),
                },
            }
