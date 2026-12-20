import json
from pathlib import Path

from src.finance.cost_ledger import CostLedger, LedgerEntry
from src.geo.geo_models import GeoPoint
from src.governance.audit_log import TamperEvidentAuditLog
from src.reporting.narrative_brief import (
    build_dialogue_log,
    build_narrative_brief,
    reconcile_brief_against_sources,
)
from src.safety.gates import evaluate_procurement_gate


def _deposit_point() -> GeoPoint:
    return GeoPoint(
        location_id="DEP-CL-01",
        name="Atacama Hub",
        country_or_zone="CL",
        kind="DEPOSIT",
        lat=-23.65,
        lon=-70.39,
        sanction_or_export_flag=False,
    )


def _tamper_first_jsonl_entry(log_path: Path) -> None:
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines, "Expected at least one audit log entry to tamper with"
    payload = json.loads(lines[0])
    # Mutate a chained field without recomputing entry_hash to break SHA-256 continuity.
    if isinstance(payload.get("data"), dict):
        payload["data"]["tampered"] = True
    else:
        payload["tampered"] = True
    lines[0] = json.dumps(payload, sort_keys=True)
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_tampered_audit_log_triggers_audit_chain_broken(tmp_path: Path) -> None:
    audit_path = tmp_path / "audit.jsonl"
    audit = TamperEvidentAuditLog(audit_path)

    point = _deposit_point()
    decision = evaluate_procurement_gate(
        point, confidence=0.95, budget_utilization=0.30, assay_verified=True
    )
    entry_1 = audit.append("GATE_DECISION", {"po_id": "PO-100", "action": decision.action.value})
    audit.append("LEDGER_RECORD", {"po_id": "PO-100", "bucket": "CAPEX"})

    ok_before, _ = audit.verify_integrity()
    assert ok_before is True

    dialogue = build_dialogue_log(
        dialogue_id="DLG-100",
        po_id="PO-100",
        point=point,
        decision=decision,
        requester_note="Initial verified allocation",
        audit_entry_hash=entry_1.entry_hash,
    )

    ledger = CostLedger()
    ledger.record(LedgerEntry("PO-100", "CAPEX", 1000.0, 500.0, 250.0))

    # Mutate persisted JSONL and reload so any in-memory cache cannot mask tampering.
    _tamper_first_jsonl_entry(audit_path)
    reloaded_audit = TamperEvidentAuditLog(audit_path)

    ok_after, detail = reloaded_audit.verify_integrity()
    assert ok_after is False
    assert detail

    brief = build_narrative_brief(
        title="Tamper Detection Check",
        ledger=ledger,
        dialogues=[dialogue],
        audit_log=reloaded_audit,
    )
    assert brief.headline_status.startswith("INTEGRITY_HOLD")

    findings = reconcile_brief_against_sources(
        brief=brief,
        ledger=ledger,
        audit_log=reloaded_audit,
    )
    broken = [
        f
        for f in findings
        if f.code == "AUDIT_CHAIN_BROKEN" and f.severity == "ERROR"
    ]
    assert broken, "Expected at least one ERROR AUDIT_CHAIN_BROKEN finding"
    assert any(f.dialogue_id == "DLG-100" and f.po_id == "PO-100" for f in broken)
