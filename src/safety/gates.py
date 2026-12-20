from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from src.geo.geo_models import GeoPoint

class GateAction(str, Enum):
    ALLOW = "ALLOW"
    BLOCK = "BLOCK"
    QUARANTINE = "QUARANTINE"
    FREEZE_COMMITMENT = "FREEZE_COMMITMENT"
    ABSTAIN_HUMAN_REVIEW = "ABSTAIN_HUMAN_REVIEW"

@dataclass(frozen=True)
class GateEvaluation:
    action: GateAction
    reason: str

def evaluate_procurement_gate(
    origin: GeoPoint,
    confidence: float,
    budget_utilization: float,
    assay_verified: bool = True,
    min_confidence: float = 0.70,
    freeze_threshold: float = 0.95,
) -> GateEvaluation:
    if origin.sanction_or_export_flag:
        return GateEvaluation(GateAction.BLOCK, f"Sanction/export flag set on {origin.location_id}")
    if not assay_verified:
        return GateEvaluation(GateAction.QUARANTINE, f"Unverified assay for {origin.location_id}")
    if budget_utilization >= freeze_threshold:
        return GateEvaluation(
            GateAction.FREEZE_COMMITMENT,
            f"Budget utilization {budget_utilization:.2f} >= {freeze_threshold:.2f}",
        )
    if confidence < min_confidence:
        return GateEvaluation(
            GateAction.ABSTAIN_HUMAN_REVIEW,
            f"Confidence {confidence:.2f} below threshold {min_confidence:.2f}",
        )
    return GateEvaluation(GateAction.ALLOW, "All safety and epistemic gates passed")
