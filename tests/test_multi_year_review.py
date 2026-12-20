from datetime import datetime, timedelta, timezone

from src.finance.cost_ledger import CostLedger, LedgerEntry
from src.geo.geo_models import GeoPoint
from src.governance.audit_log import TamperEvidentAuditLog
from src.reporting.multi_year_review import GateDecisionLike, build_multi_year_review
from src.reporting.narrative_brief import ResolutionSignOff, build_dialogue_log
from src.safety.gates import GateAction, evaluate_procurement_gate


def _point(location_id: str, country: str, sanctioned: bool = False) -> GeoPoint:
    return GeoPoint(
        location_id=location_id,
        name=f"Node {location_id}",
        country_or_zone=country,
        kind="DEPOSIT",
        lat=-23.65,
        lon=-70.39,
        sanction_or_export_flag=sanctioned,
    )


def test_multi_year_ledger_gate_and_reconciliation_deltas(tmp_path):
    now = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)

    ledger_2025 = CostLedger()
    ledger_2025.record(LedgerEntry("PO-25-1", "CAPEX", 1000.0, 600.0, 400.0))

    ledger_2026 = CostLedger()
    ledger_2026.record(LedgerEntry("PO-26-1", "CAPEX", 1500.0, 1200.0, 900.0))
    ledger_2026.record(LedgerEntry("PO-26-2", "WORKING_CAPITAL", 500.0, 200.0, 100.0))

    audit_2025 = TamperEvidentAuditLog(tmp_path / "audit_2025.jsonl")
    audit_2026 = TamperEvidentAuditLog(tmp_path / "audit_2026.jsonl")

    pt_ok = _point("DEP-CL", "CL", sanctioned=False)
    pt_sanc = _point("DEP-XX", "XX", sanctioned=True)

    dec_25: GateDecisionLike = evaluate_procurement_gate(
        pt_ok, confidence=0.95, budget_utilization=0.30, assay_verified=False
    )
    entry_25 = audit_2025.append("GATE_DECISION", {"po_id": "PO-25-1", "action": dec_25.action.value})
    dlg_25 = build_dialogue_log(
        dialogue_id="D-25-1",
        po_id="PO-25-1",
        point=pt_ok,
        decision=dec_25,
        requester_note="2025 batch",
        audit_entry_hash=entry_25.entry_hash,
    )
    dlg_25.apply_signoff(
        ResolutionSignOff(
            actor_id="USR-ASSAY-01",
            actor_role="ASSAY_REVIEWER",
            disposition="CLEARED_ASSAY",
            reason="Expired 2025 clearance",
            audit_entry_hash=entry_25.entry_hash,
            signed_at_utc=(now - timedelta(days=90)).isoformat(),
            expires_at_utc=(now - timedelta(days=30)).isoformat(),
        )
    )

    dec_26_ok: GateDecisionLike = evaluate_procurement_gate(
        pt_ok, confidence=0.95, budget_utilization=0.40, assay_verified=True
    )
    entry_26_1 = audit_2026.append(
        "GATE_DECISION", {"po_id": "PO-26-1", "action": dec_26_ok.action.value}
    )
    dlg_26_1 = build_dialogue_log(
        dialogue_id="D-26-1",
        po_id="PO-26-1",
        point=pt_ok,
        decision=dec_26_ok,
        requester_note="2026 verified batch",
        audit_entry_hash=entry_26_1.entry_hash,
    )

    dec_26_blk: GateDecisionLike = evaluate_procurement_gate(
        pt_sanc, confidence=0.99, budget_utilization=0.10, assay_verified=True
    )
    entry_26_2 = audit_2026.append(
        "GATE_DECISION", {"po_id": "PO-26-2", "action": dec_26_blk.action.value}
    )
    dlg_26_2 = build_dialogue_log(
        dialogue_id="D-26-2",
        po_id="PO-26-2",
        point=pt_sanc,
        decision=dec_26_blk,
        requester_note="2026 sanctioned batch",
        audit_entry_hash=entry_26_2.entry_hash,
    )

    report = build_multi_year_review(
        title="YoY Critical Minerals Review",
        yearly_ledgers={2026: ledger_2026, 2025: ledger_2025},
        yearly_dialogues={2026: [dlg_26_1, dlg_26_2], 2025: [dlg_25]},
        yearly_audit_logs={2026: audit_2026, 2025: audit_2025},
        at_utc=now,
    )

    assert report.years == [2025, 2026]
    assert len(report.yoy_deltas) == 1

    g_2025, g_2026 = report.annual_gates
    assert g_2025.quarantined_count == 1
    assert g_2025.expired_signoff_count == 1
    assert g_2025.reconciliation_error_count == 1

    assert g_2026.allowed_count == 1
    assert g_2026.blocked_count == 1
    assert g_2026.expired_signoff_count == 0
    assert g_2026.reconciliation_error_count == 0

    delta = report.yoy_deltas[0]
    assert delta.from_year == 2025
    assert delta.to_year == 2026
    assert delta.committed_delta_usd == 1000.0
    assert delta.paid_delta_usd == 600.0
    assert delta.blocked_delta == 1
    assert delta.escalated_delta == 0
    assert delta.expired_signoff_delta == -1
    assert delta.reconciliation_error_delta == -1
    assert delta.reconciliation_warning_delta == 1

    md = report.to_markdown()
    assert "2025 -> 2026" in md
    assert "Expired Delta" in md
    assert "Recon Err Delta" in md
    assert "YoY Critical Minerals Review" in md
