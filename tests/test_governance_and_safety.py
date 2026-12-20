from pathlib import Path
import pytest

from src.finance.cost_ledger import CostLedger, LedgerEntry
from src.geo.geo_models import GeoPoint
from src.governance.audit_log import TamperEvidentAuditLog
from src.safety.gates import GateAction, evaluate_procurement_gate


def test_cost_ledger_buckets_and_duplicate_po():
    ledger = CostLedger()
    ledger.record(LedgerEntry("PO-1", "CAPEX", 1000.0, 600.0, 500.0))
    ledger.record(LedgerEntry("PO-2", "OPEX", 400.0, 400.0, 400.0))
    summary = ledger.summary_by_bucket()
    assert summary["CAPEX"]["unbilled_commit"] == 400.0
    assert summary["OPEX"]["paid"] == 400.0

    with pytest.raises(ValueError, match="Duplicate PO ID"):
        ledger.record(LedgerEntry("PO-1", "CAPEX", 100.0, 100.0, 100.0))


def test_cost_ledger_rejects_paid_exceeding_accrued():
    ledger = CostLedger()
    with pytest.raises(ValueError, match="Paid exceeds accrued"):
        ledger.record(LedgerEntry("PO-BAD", "WORKING_CAPITAL", 500.0, 200.0, 250.0))


def test_audit_log_tamper_detection(tmp_path: Path):
    log = TamperEvidentAuditLog(tmp_path / "audit.jsonl")
    log.append("GATE_CHECK", {"po_id": "PO-1", "action": "ALLOW"})
    log.append("COMMIT", {"po_id": "PO-1", "amount": 1000.0})
    ok, _ = log.verify_integrity()
    assert ok is True

    lines = log.path.read_text(encoding="utf-8").splitlines()
    lines[0] = lines[0].replace("ALLOW", "BLOCK")
    log.path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok_after, msg = log.verify_integrity()
    assert ok_after is False
    assert "Hash mismatch" in msg


def test_safety_and_epistemic_gates():
    sanctioned = GeoPoint(
        location_id="DEP-SANC-01",
        name="Restricted Mine",
        country_or_zone="XX",
        kind="DEPOSIT",
        lat=10.0,
        lon=20.0,
        sanction_or_export_flag=True,
    )
    res_block = evaluate_procurement_gate(sanctioned, confidence=0.99, budget_utilization=0.2)
    assert res_block.action == GateAction.BLOCK

    clear = GeoPoint(
        location_id="DEP-CL-01",
        name="Clear Mine",
        country_or_zone="CL",
        kind="DEPOSIT",
        lat=-23.65,
        lon=-70.39,
        sanction_or_export_flag=False,
    )
    res_quarantine = evaluate_procurement_gate(
        clear, confidence=0.95, budget_utilization=0.3, assay_verified=False
    )
    assert res_quarantine.action == GateAction.QUARANTINE

    res_freeze = evaluate_procurement_gate(
        clear, confidence=0.95, budget_utilization=0.97, assay_verified=True
    )
    assert res_freeze.action == GateAction.FREEZE_COMMITMENT

    res_abstain = evaluate_procurement_gate(clear, confidence=0.45, budget_utilization=0.4)
    assert res_abstain.action == GateAction.ABSTAIN_HUMAN_REVIEW
