from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

@dataclass(frozen=True)
class AuditRecord:
    seq: int
    event_type: str
    payload: dict[str, Any]
    prev_hash: str
    entry_hash: str

class TamperEvidentAuditLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _compute_hash(seq: int, event_type: str, payload: dict[str, Any], prev_hash: str) -> str:
        canonical = json.dumps(
            {"seq": seq, "event_type": event_type, "payload": payload, "prev_hash": prev_hash},
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def append(self, event_type: str, payload: dict[str, Any]) -> AuditRecord:
        existing = self.read_records()
        seq = len(existing) + 1
        prev_hash = existing[-1].entry_hash if existing else "GENESIS"
        entry_hash = self._compute_hash(seq, event_type, payload, prev_hash)
        record = AuditRecord(
            seq=seq,
            event_type=event_type,
            payload=payload,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record.__dict__, sort_keys=True) + "\n")
        return record

    def read_records(self) -> list[AuditRecord]:
        if not self.path.exists():
            return []
        records: list[AuditRecord] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            raw = json.loads(line)
            allowed = set(getattr(AuditRecord, 'model_fields', {}) or getattr(AuditRecord, '__dataclass_fields__', {}) or raw.keys())
            extra = sorted(set(raw) - allowed)
            if extra:
                raise ValueError(f'AUDIT_CHAIN_BROKEN: unexpected fields {extra}')
            records.append(AuditRecord(**raw))
        return records

    def verify_integrity(self) -> tuple[bool, str]:
        try:
            records = self.read_records()
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            return False, f"AUDIT_CHAIN_BROKEN: {exc}"
        expected_prev = "GENESIS"
        for expected_seq, rec in enumerate(records, start=1):
            if rec.seq != expected_seq:
                return False, f"Sequence mismatch at {rec.seq}"
            if rec.prev_hash != expected_prev:
                return False, f"Broken prev_hash link at seq {rec.seq}"
            recomputed = self._compute_hash(rec.seq, rec.event_type, rec.payload, rec.prev_hash)
            if recomputed != rec.entry_hash:
                return False, f"Hash mismatch at seq {rec.seq}"
            expected_prev = rec.entry_hash
        return True, f"OK ({len(records)} records verified)"
