from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

from src.finance.cost_ledger import CostLedger
from src.governance.audit_log import TamperEvidentAuditLog
from src.reporting.narrative_brief import (
    GateDecisionLike,
    GateDialogueLog,
    NarrativeBrief,
    reconcile_brief_against_sources,
)
from src.safety.gates import GateAction

__all__ = [
    "AnnualBucketMetrics",
    "AnnualGateMetrics",
    "GateDecisionLike",
    "MultiYearReviewReport",
    "YearOverYearDelta",
    "build_multi_year_review",
]


class AnnualBucketMetrics(BaseModel):
    fiscal_year: int = Field(ge=1900, le=2200)
    committed_usd: float = Field(ge=0.0)
    accrued_usd: float = Field(ge=0.0)
    paid_usd: float = Field(ge=0.0)
    unbilled_commit_usd: float = Field(ge=0.0)
    po_count: int = Field(ge=0)


class AnnualGateMetrics(BaseModel):
    fiscal_year: int = Field(ge=1900, le=2200)
    total_dialogues: int = Field(ge=0)
    allowed_count: int = Field(ge=0)
    escalated_count: int = Field(ge=0)
    blocked_count: int = Field(ge=0)
    quarantined_count: int = Field(ge=0)
    frozen_count: int = Field(ge=0)
    abstained_count: int = Field(ge=0)
    signoff_required_count: int = Field(ge=0)
    expired_signoff_count: int = Field(ge=0)
    reconciliation_error_count: int = Field(ge=0)
    reconciliation_warning_count: int = Field(ge=0)


class YearOverYearDelta(BaseModel):
    from_year: int
    to_year: int
    committed_delta_usd: float
    paid_delta_usd: float
    unbilled_commit_delta_usd: float
    escalated_delta: int
    blocked_delta: int
    expired_signoff_delta: int
    reconciliation_error_delta: int
    reconciliation_warning_delta: int


class MultiYearReviewReport(BaseModel):
    title: str
    provenance_note: str = (
        "Synthetic fixtures and reference anchors are separated; verify live filings externally."
    )
    years: list[int] = Field(default_factory=list)
    annual_ledger: list[AnnualBucketMetrics] = Field(default_factory=list)
    annual_gates: list[AnnualGateMetrics] = Field(default_factory=list)
    yoy_deltas: list[YearOverYearDelta] = Field(default_factory=list)

    def to_markdown(self) -> str:
        lines = [
            f"# {self.title}",
            "",
            f"> {self.provenance_note}",
            "",
            "## Annual Ledger Rollup",
            "| Year | POs | Committed | Accrued | Paid | Unbilled Commit |",
            "|---:|---:|---:|---:|---:|---:|",
        ]
        for row in self.annual_ledger:
            lines.append(
                f"| {row.fiscal_year} | {row.po_count} | {row.committed_usd:.2f} | "
                f"{row.accrued_usd:.2f} | {row.paid_usd:.2f} | {row.unbilled_commit_usd:.2f} |"
            )

        lines.extend(
            [
                "",
                "## Annual Gate Escalations",
                "| Year | Dialogues | Allow | Escalated | Block | Quarantine | Freeze | Abstain | Signoff | Expired | Recon Err | Recon Warn |",
                "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for g in self.annual_gates:
            lines.append(
                f"| {g.fiscal_year} | {g.total_dialogues} | {g.allowed_count} | "
                f"{g.escalated_count} | {g.blocked_count} | {g.quarantined_count} | "
                f"{g.frozen_count} | {g.abstained_count} | {g.signoff_required_count} | "
                f"{g.expired_signoff_count} | {g.reconciliation_error_count} | "
                f"{g.reconciliation_warning_count} |"
            )

        if self.yoy_deltas:
            lines.extend(
                [
                    "",
                    "## YoY Deltas",
                    "| Transition | Committed Delta | Paid Delta | Unbilled Delta | Escalated Delta | Blocked Delta | Expired Delta | Recon Err Delta | Recon Warn Delta |",
                    "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
                ]
            )
            for d in self.yoy_deltas:
                lines.append(
                    f"| {d.from_year} -> {d.to_year} | {d.committed_delta_usd:+.2f} | "
                    f"{d.paid_delta_usd:+.2f} | {d.unbilled_commit_delta_usd:+.2f} | "
                    f"{d.escalated_delta:+d} | {d.blocked_delta:+d} | "
                    f"{d.expired_signoff_delta:+d} | {d.reconciliation_error_delta:+d} | "
                    f"{d.reconciliation_warning_delta:+d} |"
                )

        return "\n".join(lines)


def _aggregate_ledger_year(fiscal_year: int, ledger: CostLedger) -> AnnualBucketMetrics:
    summary = ledger.summary_by_bucket()
    committed = sum(v.get("committed", 0.0) for v in summary.values())
    accrued = sum(v.get("accrued", 0.0) for v in summary.values())
    paid = sum(v.get("paid", 0.0) for v in summary.values())
    unbilled = sum(v.get("unbilled_commit", 0.0) for v in summary.values())
    entries = getattr(ledger, "entries", None)
    if entries is None:
        po_count = 0
    elif isinstance(entries, dict):
        po_count = len(entries)
    else:
        po_count = len(entries)
    return AnnualBucketMetrics(
        fiscal_year=fiscal_year,
        committed_usd=round(committed, 2),
        accrued_usd=round(accrued, 2),
        paid_usd=round(paid, 2),
        unbilled_commit_usd=round(unbilled, 2),
        po_count=po_count,
    )


def _aggregate_gate_year(
    fiscal_year: int,
    dialogues: list[GateDialogueLog],
    *,
    ledger: CostLedger,
    audit_log: TamperEvidentAuditLog | None = None,
    at_utc: datetime,
) -> AnnualGateMetrics:
    allowed = sum(1 for d in dialogues if d.final_action == GateAction.ALLOW)
    blocked = sum(1 for d in dialogues if d.final_action == GateAction.BLOCK)
    quarantined = sum(1 for d in dialogues if d.final_action == GateAction.QUARANTINE)
    frozen = sum(1 for d in dialogues if d.final_action == GateAction.FREEZE_COMMITMENT)
    abstained = sum(1 for d in dialogues if d.final_action == GateAction.ABSTAIN_HUMAN_REVIEW)
    escalated = sum(1 for d in dialogues if d.is_escalated())
    signoff = sum(1 for d in dialogues if d.requires_human_signoff)

    if audit_log is not None:
        brief = NarrativeBrief(
            title=f"FY{fiscal_year} Reconciliation",
            headline_status="PENDING",
            bucket_totals=ledger.summary_by_bucket(),
            dialogue_logs=list(dialogues),
        )
        findings = reconcile_brief_against_sources(
            brief=brief,
            ledger=ledger,
            audit_log=audit_log,
            at_utc=at_utc,
        )
        expired_signoffs = sum(1 for f in findings if f.code == "EXPIRED_SIGNOFF")
        recon_errors = sum(1 for f in findings if f.severity == "ERROR")
        recon_warnings = sum(1 for f in findings if f.severity == "WARN")
    else:
        expired_signoffs = sum(
            1
            for d in dialogues
            if d.resolution is not None and d.resolution.is_expired(at_utc=at_utc)
        )
        recon_errors = 0
        recon_warnings = 0

    return AnnualGateMetrics(
        fiscal_year=fiscal_year,
        total_dialogues=len(dialogues),
        allowed_count=allowed,
        escalated_count=escalated,
        blocked_count=blocked,
        quarantined_count=quarantined,
        frozen_count=frozen,
        abstained_count=abstained,
        signoff_required_count=signoff,
        expired_signoff_count=expired_signoffs,
        reconciliation_error_count=recon_errors,
        reconciliation_warning_count=recon_warnings,
    )


def build_multi_year_review(
    *,
    title: str,
    yearly_ledgers: dict[int, CostLedger],
    yearly_dialogues: dict[int, list[GateDialogueLog]],
    yearly_audit_logs: dict[int, TamperEvidentAuditLog] | None = None,
    at_utc: datetime | None = None,
) -> MultiYearReviewReport:
    audit_map = yearly_audit_logs or {}
    eval_time = at_utc or datetime.now(timezone.utc)
    years = sorted(
        set(yearly_ledgers.keys()) | set(yearly_dialogues.keys()) | set(audit_map.keys())
    )
    empty_ledger = CostLedger()

    annual_ledger = [
        _aggregate_ledger_year(yr, yearly_ledgers.get(yr, empty_ledger)) for yr in years
    ]
    annual_gates = [
        _aggregate_gate_year(
            yr,
            yearly_dialogues.get(yr, []),
            ledger=yearly_ledgers.get(yr, empty_ledger),
            audit_log=audit_map.get(yr),
            at_utc=eval_time,
        )
        for yr in years
    ]

    ledger_by_year = {row.fiscal_year: row for row in annual_ledger}
    gate_by_year = {row.fiscal_year: row for row in annual_gates}

    yoy_deltas: list[YearOverYearDelta] = []
    for prev_yr, curr_yr in zip(years, years[1:]):
        prev_l = ledger_by_year[prev_yr]
        curr_l = ledger_by_year[curr_yr]
        prev_g = gate_by_year[prev_yr]
        curr_g = gate_by_year[curr_yr]
        yoy_deltas.append(
            YearOverYearDelta(
                from_year=prev_yr,
                to_year=curr_yr,
                committed_delta_usd=round(curr_l.committed_usd - prev_l.committed_usd, 2),
                paid_delta_usd=round(curr_l.paid_usd - prev_l.paid_usd, 2),
                unbilled_commit_delta_usd=round(
                    curr_l.unbilled_commit_usd - prev_l.unbilled_commit_usd, 2
                ),
                escalated_delta=curr_g.escalated_count - prev_g.escalated_count,
                blocked_delta=curr_g.blocked_count - prev_g.blocked_count,
                expired_signoff_delta=(
                    curr_g.expired_signoff_count - prev_g.expired_signoff_count
                ),
                reconciliation_error_delta=(
                    curr_g.reconciliation_error_count - prev_g.reconciliation_error_count
                ),
                reconciliation_warning_delta=(
                    curr_g.reconciliation_warning_count - prev_g.reconciliation_warning_count
                ),
            )
        )

    return MultiYearReviewReport(
        title=title,
        years=years,
        annual_ledger=annual_ledger,
        annual_gates=annual_gates,
        yoy_deltas=yoy_deltas,
    )
