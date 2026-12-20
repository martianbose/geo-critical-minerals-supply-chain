from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Protocol

from pydantic import BaseModel, Field, model_validator

from data.schemas.provenance import ProvenanceManifest
from src.finance.cost_ledger import CostLedger
from src.geo.geo_models import GeoPoint
from src.governance.audit_log import TamperEvidentAuditLog
from src.safety.gates import GateAction

SpeakerRole = Literal[
    "PROCUREMENT_AGENT",
    "SAFETY_GATE",
    "ASSAY_REVIEWER",
    "FINANCE_CONTROLLER",
    "HUMAN_APPROVER",
]

ApproverRole = Literal[
    "ASSAY_REVIEWER",
    "FINANCE_CONTROLLER",
    "HUMAN_APPROVER",
]

ResolutionDisposition = Literal[
    "APPROVED_OVERRIDE",
    "REJECTED",
    "CLEARED_ASSAY",
    "REALLOCATED",
]


class GateDecisionLike(Protocol):
    action: GateAction
    reason: str


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class DialogueTurn(BaseModel):
    turn_id: str = Field(min_length=1)
    speaker_role: SpeakerRole
    message: str = Field(min_length=1)
    referenced_gate_action: GateAction
    timestamp_utc: str = Field(default_factory=_utc_now_iso)


class ResolutionSignOff(BaseModel):
    actor_id: str = Field(min_length=1)
    actor_role: ApproverRole
    disposition: ResolutionDisposition
    reason: str = Field(min_length=1)
    audit_entry_hash: str = Field(min_length=1)
    signed_at_utc: str = Field(default_factory=_utc_now_iso)
    expires_at_utc: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_expiry_after_signature(self) -> "ResolutionSignOff":
        signed = datetime.fromisoformat(self.signed_at_utc)
        expires = datetime.fromisoformat(self.expires_at_utc)
        if expires <= signed:
            raise ValueError("expires_at_utc must be later than signed_at_utc")
        return self

    def is_expired(self, *, at_utc: datetime | None = None) -> bool:
        now = at_utc or datetime.now(timezone.utc)
        return datetime.fromisoformat(self.expires_at_utc) <= now


class GateDialogueLog(BaseModel):
    dialogue_id: str = Field(min_length=1)
    po_id: str = Field(min_length=1)
    location_id: str = Field(min_length=1)
    final_action: GateAction
    requires_human_signoff: bool
    pre_commitment: bool = False
    audit_entry_hash: str | None = None
    turns: list[DialogueTurn] = Field(default_factory=list)
    resolution: ResolutionSignOff | None = None

    def add_turn(
        self,
        *,
        turn_id: str,
        speaker_role: SpeakerRole,
        message: str,
        referenced_gate_action: GateAction,
    ) -> DialogueTurn:
        turn = DialogueTurn(
            turn_id=turn_id,
            speaker_role=speaker_role,
            message=message,
            referenced_gate_action=referenced_gate_action,
        )
        self.turns.append(turn)
        return turn

    def is_escalated(self) -> bool:
        return self.final_action != GateAction.ALLOW

    def apply_signoff(self, signoff: ResolutionSignOff) -> None:
        if self.final_action == GateAction.BLOCK and signoff.disposition in {
            "APPROVED_OVERRIDE",
            "CLEARED_ASSAY",
        }:
            raise ValueError(
                "BLOCK decisions cannot be overridden or assay-cleared in code"
            )
        self.resolution = signoff
        self.add_turn(
            turn_id=f"R-{len(self.turns) + 1}",
            speaker_role=signoff.actor_role,
            message=(
                f"Resolution {signoff.disposition} by {signoff.actor_id} "
                f"(expires {signoff.expires_at_utc}): {signoff.reason}"
            ),
            referenced_gate_action=self.final_action,
        )


def build_dialogue_log(
    *,
    dialogue_id: str,
    po_id: str,
    point: GeoPoint,
    decision: GateDecisionLike,
    requester_note: str,
    pre_commitment: bool = False,
    audit_entry_hash: str | None = None,
) -> GateDialogueLog:
    action = decision.action
    log = GateDialogueLog(
        dialogue_id=dialogue_id,
        po_id=po_id,
        location_id=point.location_id,
        final_action=action,
        requires_human_signoff=action != GateAction.ALLOW,
        pre_commitment=pre_commitment,
        audit_entry_hash=audit_entry_hash,
    )
    log.add_turn(
        turn_id="T-1",
        speaker_role="PROCUREMENT_AGENT",
        message=f"Requested allocation for {point.name} ({point.country_or_zone}): {requester_note}",
        referenced_gate_action=action,
    )
    log.add_turn(
        turn_id="T-2",
        speaker_role="SAFETY_GATE",
        message=f"Gate emitted {action.value}: {decision.reason}",
        referenced_gate_action=action,
    )

    follow_up: tuple[ApproverRole, str] | None = {
        GateAction.QUARANTINE: (
            "ASSAY_REVIEWER",
            "Batch held in quarantine pending independent laboratory assay verification.",
        ),
        GateAction.FREEZE_COMMITMENT: (
            "FINANCE_CONTROLLER",
            "Commitment frozen at budget ceiling; reallocate contingency or defer PO.",
        ),
        GateAction.BLOCK: (
            "HUMAN_APPROVER",
            "Transaction blocked under sanction/export guardrail; no override permitted.",
        ),
        GateAction.ABSTAIN_HUMAN_REVIEW: (
            "HUMAN_APPROVER",
            "Confidence below threshold; routing to committee review before commitment.",
        ),
    }.get(action)

    if follow_up is not None:
        role, msg = follow_up
        log.add_turn(
            turn_id="T-3",
            speaker_role=role,
            message=msg,
            referenced_gate_action=action,
        )

    return log


class ReconciliationFinding(BaseModel):
    severity: Literal["ERROR", "WARN"]
    code: Literal[
        "AUDIT_CHAIN_BROKEN",
        "MISSING_AUDIT_HASH",
        "UNKNOWN_AUDIT_HASH",
        "MISSING_LEDGER_PO",
        "EXPIRED_SIGNOFF",
        "MISSING_SIGNOFF",
        "SYNTHETIC_FIXTURE_PRESENT",
    ]
    dialogue_id: str
    po_id: str
    detail: str


class NarrativeBrief(BaseModel):
    title: str
    provenance_note: str = (
        "Synthetic fixtures and reference anchors are separated; verify live filings externally."
    )
    headline_status: str
    bucket_totals: dict[str, dict[str, float]]
    provenance_summary: dict[str, int] = Field(default_factory=dict)
    dialogue_logs: list[GateDialogueLog] = Field(default_factory=list)
    reconciliation_findings: list[ReconciliationFinding] = Field(default_factory=list)
    summary_lines: list[str] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [
            f"# {self.title}",
            "",
            f"> {self.provenance_note}",
            "",
            f"**Status:** {self.headline_status}",
            "",
            "## Financial Buckets",
        ]
        for bucket, metrics in sorted(self.bucket_totals.items()):
            lines.append(
                f"- **{bucket}:** committed={metrics.get('committed', 0.0):.2f}, "
                f"accrued={metrics.get('accrued', 0.0):.2f}, "
                f"paid={metrics.get('paid', 0.0):.2f}, "
                f"unbilled_commit={metrics.get('unbilled_commit', 0.0):.2f}"
            )
        if self.provenance_summary:
            lines.extend(["", "## Provenance Summary"])
            for kind, count in sorted(self.provenance_summary.items()):
                lines.append(f"- **{kind}:** {count}")
        lines.extend(["", "## Gate Dialogues"])
        for dlg in self.dialogue_logs:
            signoff_state = (
                f"{dlg.resolution.disposition} by {dlg.resolution.actor_id} "
                f"(exp {dlg.resolution.expires_at_utc})"
                if dlg.resolution is not None
                else "none"
            )
            lines.append(
                f"- `{dlg.dialogue_id}` | PO `{dlg.po_id}` | `{dlg.location_id}` | "
                f"**{dlg.final_action.value}** | signoff_required={dlg.requires_human_signoff} | "
                f"resolution={signoff_state}"
            )
            for turn in dlg.turns:
                lines.append(f"  - [{turn.speaker_role}] {turn.message}")
        if self.reconciliation_findings:
            lines.extend(["", "## Reconciliation Findings"])
            for f in self.reconciliation_findings:
                lines.append(
                    f"- [{f.severity}] `{f.code}` (`{f.dialogue_id}` / PO `{f.po_id}`): {f.detail}"
                )
        return "\n".join(lines)


def _ledger_po_ids(ledger: CostLedger) -> set[str]:
    entries = getattr(ledger, "entries", None)
    if entries is None:
        return set()
    if isinstance(entries, dict):
        return set(entries.keys())
    po_ids: set[str] = set()
    for entry in entries:
        po_id = getattr(entry, "po_id", None)
        if po_id is not None:
            po_ids.add(str(po_id))
    return po_ids


def _audit_hashes(audit_log: TamperEvidentAuditLog) -> set[str]:
    records = getattr(audit_log, "entries", None) or getattr(audit_log, "records", None) or []
    hashes: set[str] = set()
    for rec in records:
        h = getattr(rec, "entry_hash", None)
        if h:
            hashes.add(str(h))
    return hashes


def reconcile_brief_against_sources(
    *,
    brief: NarrativeBrief,
    ledger: CostLedger,
    audit_log: TamperEvidentAuditLog,
    provenance_manifest: ProvenanceManifest | None = None,
    at_utc: datetime | None = None,
) -> list[ReconciliationFinding]:
    findings: list[ReconciliationFinding] = []
    chain_ok, chain_detail = audit_log.verify_integrity()
    known_hashes = _audit_hashes(audit_log)
    known_pos = _ledger_po_ids(ledger)
    now = at_utc or datetime.now(timezone.utc)

    for dlg in brief.dialogue_logs:
        if not chain_ok:
            findings.append(
                ReconciliationFinding(
                    severity="ERROR",
                    code="AUDIT_CHAIN_BROKEN",
                    dialogue_id=dlg.dialogue_id,
                    po_id=dlg.po_id,
                    detail=chain_detail or "Audit log hash chain failed verification",
                )
            )

        if not dlg.audit_entry_hash:
            findings.append(
                ReconciliationFinding(
                    severity="ERROR",
                    code="MISSING_AUDIT_HASH",
                    dialogue_id=dlg.dialogue_id,
                    po_id=dlg.po_id,
                    detail="Dialogue is missing audit_entry_hash",
                )
            )
        elif known_hashes and dlg.audit_entry_hash not in known_hashes:
            findings.append(
                ReconciliationFinding(
                    severity="ERROR",
                    code="UNKNOWN_AUDIT_HASH",
                    dialogue_id=dlg.dialogue_id,
                    po_id=dlg.po_id,
                    detail=f"audit_entry_hash {dlg.audit_entry_hash} not found in audit log",
                )
            )

        if not dlg.pre_commitment and dlg.po_id not in known_pos:
            findings.append(
                ReconciliationFinding(
                    severity="WARN",
                    code="MISSING_LEDGER_PO",
                    dialogue_id=dlg.dialogue_id,
                    po_id=dlg.po_id,
                    detail="Dialogue PO not present in CostLedger and not marked pre_commitment",
                )
            )

        if dlg.is_escalated() and dlg.final_action != GateAction.BLOCK:
            if dlg.resolution is None:
                findings.append(
                    ReconciliationFinding(
                        severity="WARN",
                        code="MISSING_SIGNOFF",
                        dialogue_id=dlg.dialogue_id,
                        po_id=dlg.po_id,
                        detail=f"Escalated action {dlg.final_action.value} lacks resolution sign-off",
                    )
                )
            elif dlg.resolution.is_expired(at_utc=now):
                findings.append(
                    ReconciliationFinding(
                        severity="ERROR",
                        code="EXPIRED_SIGNOFF",
                        dialogue_id=dlg.dialogue_id,
                        po_id=dlg.po_id,
                        detail=f"Sign-off expired at {dlg.resolution.expires_at_utc}",
                    )
                )

    if provenance_manifest is not None:
        summary = provenance_manifest.summarize_by_kind()
        brief.provenance_summary = summary
        synthetic_ids = [
            rec.dataset_id for rec in provenance_manifest.records if rec.is_synthetic()
        ]
        if synthetic_ids:
            findings.append(
                ReconciliationFinding(
                    severity="WARN",
                    code="SYNTHETIC_FIXTURE_PRESENT",
                    dialogue_id="MANIFEST",
                    po_id="PROVENANCE",
                    detail=(
                        "Executive brief includes synthetic fixtures "
                        f"({', '.join(synthetic_ids)}); do not treat as verified filings."
                    ),
                )
            )

    brief.reconciliation_findings = findings
    return findings


def build_narrative_brief(
    *,
    title: str,
    ledger: CostLedger,
    dialogues: list[GateDialogueLog],
    audit_log: TamperEvidentAuditLog | None = None,
    provenance_manifest: ProvenanceManifest | None = None,
    at_utc: datetime | None = None,
) -> NarrativeBrief:
    buckets = ledger.summary_by_bucket()
    escalated_count = sum(1 for d in dialogues if d.is_escalated())
    blocked_count = sum(1 for d in dialogues if d.final_action == GateAction.BLOCK)
    prov_summary = (
        provenance_manifest.summarize_by_kind()
        if provenance_manifest is not None
        else {}
    )

    brief = NarrativeBrief(
        title=title,
        headline_status="PENDING",
        bucket_totals=buckets,
        provenance_summary=prov_summary,
        dialogue_logs=list(dialogues),
        summary_lines=[
            f"Evaluated {len(dialogues)} procurement dialogues ({escalated_count} escalated).",
            f"Tracked {len(buckets)} ledger buckets.",
        ],
    )

    findings: list[ReconciliationFinding] = []
    if audit_log is not None:
        findings = reconcile_brief_against_sources(
            brief=brief,
            ledger=ledger,
            audit_log=audit_log,
            provenance_manifest=provenance_manifest,
            at_utc=at_utc,
        )
    elif provenance_manifest is not None:
        synthetic_ids = [
            rec.dataset_id for rec in provenance_manifest.records if rec.is_synthetic()
        ]
        if synthetic_ids:
            findings = [
                ReconciliationFinding(
                    severity="WARN",
                    code="SYNTHETIC_FIXTURE_PRESENT",
                    dialogue_id="MANIFEST",
                    po_id="PROVENANCE",
                    detail=(
                        "Executive brief includes synthetic fixtures "
                        f"({', '.join(synthetic_ids)}); do not treat as verified filings."
                    ),
                )
            ]
            brief.reconciliation_findings = findings

    errors = sum(1 for f in findings if f.severity == "ERROR")
    warnings = sum(1 for f in findings if f.severity == "WARN")
    if errors:
        status = f"INTEGRITY_HOLD ({errors} reconciliation errors)"
    elif blocked_count:
        status = f"BLOCKED ({blocked_count} hard block, {escalated_count} escalated)"
    elif escalated_count:
        status = f"ESCALATED ({escalated_count} items awaiting review)"
    elif warnings:
        status = f"CLEAR_WITH_WARNINGS ({warnings} warnings)"
    else:
        status = "CLEAR (all evaluated POs allowed)"

    brief.headline_status = status
    return brief
