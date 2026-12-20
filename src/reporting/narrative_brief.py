from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from src.finance.cost_ledger import CostLedger
from src.geo.geo_models import GeoPoint
from typing import Protocol
from src.safety.gates import GateAction


class GateDecisionLike(Protocol):
    action: GateAction
    reason: str

SpeakerRole = Literal[
    "PROCUREMENT_AGENT",
    "SAFETY_GATE",
    "ASSAY_REVIEWER",
    "FINANCE_CONTROLLER",
    "HUMAN_APPROVER",
]


class DialogueTurn(BaseModel):
    turn_id: str = Field(min_length=1)
    speaker_role: SpeakerRole
    message: str = Field(min_length=1)
    referenced_gate_action: GateAction
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class GateDialogueLog(BaseModel):
    dialogue_id: str = Field(min_length=1)
    po_id: str = Field(min_length=1)
    location_id: str = Field(min_length=1)
    final_action: GateAction
    requires_human_signoff: bool
    audit_entry_hash: str | None = None
    turns: list[DialogueTurn] = Field(default_factory=list)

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


def build_dialogue_log(
    *,
    dialogue_id: str,
    po_id: str,
    point: GeoPoint,
    decision: GateDecisionLike,
    requester_note: str,
    audit_entry_hash: str | None = None,
) -> GateDialogueLog:
    action = decision.action
    log = GateDialogueLog(
        dialogue_id=dialogue_id,
        po_id=po_id,
        location_id=point.location_id,
        final_action=action,
        requires_human_signoff=action != GateAction.ALLOW,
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

    follow_up: tuple[SpeakerRole, str] | None = {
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


class NarrativeBrief(BaseModel):
    title: str
    provenance_note: str = (
        "Synthetic fixtures and reference anchors are separated; verify live filings externally."
    )
    headline_status: str
    bucket_totals: dict[str, dict[str, float]]
    dialogue_logs: list[GateDialogueLog] = Field(default_factory=list)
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
        lines.extend(["", "## Gate Dialogues"])
        for dlg in self.dialogue_logs:
            lines.append(
                f"- `{dlg.dialogue_id}` | PO `{dlg.po_id}` | `{dlg.location_id}` | "
                f"**{dlg.final_action.value}** | signoff={dlg.requires_human_signoff}"
            )
            for turn in dlg.turns:
                lines.append(f"  - [{turn.speaker_role}] {turn.message}")
        return "\n".join(lines)


def build_narrative_brief(
    *,
    title: str,
    ledger: CostLedger,
    dialogues: list[GateDialogueLog],
) -> NarrativeBrief:
    buckets = ledger.summary_by_bucket()
    escalated_count = sum(1 for d in dialogues if d.is_escalated())
    blocked_count = sum(1 for d in dialogues if d.final_action == GateAction.BLOCK)

    if blocked_count:
        status = f"BLOCKED ({blocked_count} hard block, {escalated_count} escalated)"
    elif escalated_count:
        status = f"ESCALATED ({escalated_count} items awaiting review)"
    else:
        status = "CLEAR (all evaluated POs allowed)"

    return NarrativeBrief(
        title=title,
        headline_status=status,
        bucket_totals=buckets,
        dialogue_logs=list(dialogues),
        summary_lines=[
            f"Evaluated {len(dialogues)} procurement dialogues ({escalated_count} escalated).",
            f"Tracked {len(buckets)} ledger buckets.",
        ],
    )
