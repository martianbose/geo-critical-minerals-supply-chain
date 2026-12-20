from datetime import datetime, timedelta, timezone

import pytest

from data.schemas.provenance import (
    ProvenanceKind,
    ProvenanceManifest,
    ProvenanceRecord,
)
from src.finance.cost_ledger import CostLedger, LedgerEntry
from src.geo.geo_models import GeoPoint
from src.governance.audit_log import TamperEvidentAuditLog
from src.reporting.narrative_brief import (
    ResolutionSignOff,
    build_dialogue_log,
    build_narrative_brief,
    reconcile_brief_against_sources,
)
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


def test_dialogue_logs_signoff_expiry_and_reconciliation(tmp_path):
    audit = TamperEvidentAuditLog(tmp_path / "audit.jsonl")
    now = datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc)

    cases = [
        ("PO-ALLOW", _point("DEP-1", "CL", False), 0.95, 0.30, True, GateAction.ALLOW, False),
        ("PO-QUAR", _point("DEP-2", "CL", False), 0.95, 0.30, False, GateAction.QUARANTINE, True),
        ("PO-FREEZE", _point("DEP-3", "CL", False), 0.95, 0.97, True, GateAction.FREEZE_COMMITMENT, True),
        ("PO-ABSTAIN", _point("DEP-4", "CL", False), 0.40, 0.30, True, GateAction.ABSTAIN_HUMAN_REVIEW, True),
        ("PO-BLOCK", _point("DEP-5", "XX", True), 0.99, 0.10, True, GateAction.BLOCK, True),
    ]

    dialogues = []
    for idx, (po_id, pt, conf, util, assay_ok, expected_action, expected_signoff) in enumerate(
        cases, start=1
    ):
        decision = evaluate_procurement_gate(
            pt, confidence=conf, budget_utilization=util, assay_verified=assay_ok
        )
        assert decision.action == expected_action
        entry = audit.append("GATE_DECISION", {"po_id": po_id, "action": decision.action.value})
        dlg = build_dialogue_log(
            dialogue_id=f"DLG-{idx}",
            po_id=po_id,
            point=pt,
            decision=decision,
            requester_note="Initial batch allocation",
            audit_entry_hash=entry.entry_hash,
        )
        assert dlg.final_action == expected_action
        assert dlg.requires_human_signoff is expected_signoff
        assert dlg.is_escalated() is expected_signoff
        dialogues.append(dlg)

    quar_dlg = dialogues[1]
    quar_dlg.apply_signoff(
        ResolutionSignOff(
            actor_id="USR-ASSAY-01",
            actor_role="ASSAY_REVIEWER",
            disposition="CLEARED_ASSAY",
            reason="Independent lab certificate verified",
            audit_entry_hash=quar_dlg.audit_entry_hash or "",
            signed_at_utc=now.isoformat(),
            expires_at_utc=(now + timedelta(hours=24)).isoformat(),
        )
    )
    assert quar_dlg.resolution is not None
    assert quar_dlg.resolution.is_expired(at_utc=now + timedelta(hours=1)) is False

    block_dlg = dialogues[4]
    with pytest.raises(ValueError, match="cannot be overridden"):
        block_dlg.apply_signoff(
            ResolutionSignOff(
                actor_id="USR-EXEC-01",
                actor_role="HUMAN_APPROVER",
                disposition="APPROVED_OVERRIDE",
                reason="Attempting bypass",
                audit_entry_hash=block_dlg.audit_entry_hash or "",
                signed_at_utc=now.isoformat(),
                expires_at_utc=(now + timedelta(hours=12)).isoformat(),
            )
        )

    ledger = CostLedger()
    ledger.record(LedgerEntry("PO-ALLOW", "CAPEX", 1000.0, 500.0, 250.0))
    ledger.record(LedgerEntry("PO-QUAR", "WORKING_CAPITAL", 600.0, 200.0, 0.0))

    for dlg in dialogues[2:]:
        dlg.pre_commitment = True

    anchor_manifest = ProvenanceManifest(
        records=[
            ProvenanceRecord(
                dataset_id="ANC-USGS-LI",
                relative_path="data/geo/deposits_and_hubs.geojson",
                kind=ProvenanceKind.REFERENCE_ANCHOR,
                source_name="USGS MCS",
                anchor_citation="Public reference anchor",
            )
        ]
    )

    brief = build_narrative_brief(
        title="Critical Minerals Gate Review",
        ledger=ledger,
        dialogues=dialogues,
        audit_log=audit,
        provenance_manifest=anchor_manifest,
        at_utc=now + timedelta(hours=1),
    )
    assert brief.headline_status.startswith("BLOCKED")
    assert [(f.severity, f.code, f.dialogue_id) for f in brief.reconciliation_findings] == [
        ("WARN", "MISSING_LEDGER_PO", "DLG-1"),
        ("WARN", "MISSING_LEDGER_PO", "DLG-2"),
        ("WARN", "MISSING_SIGNOFF", "DLG-3"),
        ("WARN", "MISSING_SIGNOFF", "DLG-4"),
    ]
    assert brief.provenance_summary["SYNTHETIC_FIXTURE"] == 0

    mixed_manifest = ProvenanceManifest(
        records=[
            anchor_manifest.records[0],
            ProvenanceRecord(
                dataset_id="FIX-MOCK-01",
                relative_path="data/sample/mock.json",
                kind=ProvenanceKind.SYNTHETIC_FIXTURE,
                source_name="Local Generator",
                fixture_seed_or_tag="seed-42",
            ),
        ]
    )
    findings = reconcile_brief_against_sources(
        brief=brief,
        ledger=ledger,
        audit_log=audit,
        provenance_manifest=mixed_manifest,
        at_utc=now + timedelta(hours=1),
    )
    assert any(
        f.code == "SYNTHETIC_FIXTURE_PRESENT" and f.severity == "WARN" for f in findings
    )
    md = brief.to_markdown()
    assert "## Provenance Summary" in md
    assert "SYNTHETIC_FIXTURE_PRESENT" in md
    assert "FIX-MOCK-01" in md
