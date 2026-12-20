from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Bucket = Literal["CAPEX", "OPEX", "WORKING_CAPITAL", "CONTINGENCY"]

@dataclass(frozen=True)
class LedgerEntry:
    po_id: str
    bucket: Bucket
    committed_usd: float
    accrued_usd: float
    paid_usd: float
    safety_ring_fenced: bool = False

class CostLedger:
    def __init__(self) -> None:
        self._entries: dict[str, LedgerEntry] = {}

    def record(self, entry: LedgerEntry) -> None:
        if entry.po_id in self._entries:
            raise ValueError(f"Duplicate PO ID in ledger: {entry.po_id}")
        if entry.paid_usd > entry.accrued_usd + 1e-9:
            raise ValueError(f"Paid exceeds accrued for PO {entry.po_id}")
        self._entries[entry.po_id] = entry

    def summary_by_bucket(self) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for entry in self._entries.values():
            slot = out.setdefault(
                entry.bucket,
                {"committed": 0.0, "accrued": 0.0, "paid": 0.0, "unbilled_commit": 0.0},
            )
            slot["committed"] += entry.committed_usd
            slot["accrued"] += entry.accrued_usd
            slot["paid"] += entry.paid_usd
            slot["unbilled_commit"] += max(0.0, entry.committed_usd - entry.accrued_usd)
        return {k: {m: round(v, 2) for m, v in d.items()} for k, d in out.items()}
