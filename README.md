# Geo Critical Minerals Supply Chain

[![Safety & Supply Chain CI](https://github.com/martianbose/geo-critical-minerals-supply-chain/actions/workflows/ci.yml/badge.svg)](https://github.com/martianbose/geo-critical-minerals-supply-chain/actions/workflows/ci.yml)

Decision-support and supply-chain simulation repository for evaluating critical minerals across energy, construction, electronics, defense, medical imaging, and industrial manufacturing.

> Provenance note: Files under `data/geo/` and `data/sample/` separate synthetic fixtures from public reference anchors.

## Overview

`geo-critical-minerals-supply-chain` is a decision-support and supply-chain simulation repository for modeling critical minerals procurement, routing, financial controls, and governance across **energy, construction, electronics, defense, medical imaging, and industrial manufacturing**. Rather than treating routing or ledger math as isolated scripts, the repository pairs deterministic procurement gates (`ALLOW`, `BLOCK`, `QUARANTINE`, `FREEZE_COMMITMENT`, `ABSTAIN_HUMAN_REVIEW`) with a SHA-256 hash-chained audit trail, actor-attributed escalation dialogues, year-over-year (YoY) reviews, and explicit dataset provenance boundaries.

> Provenance note: Files under `data/geo/` and `data/sample/` separate synthetic fixtures from public reference anchors and verified filings. Do not treat `SYNTHETIC_FIXTURE` records as live regulatory or financial disclosures.

## What Is Inside

- **Geospatial Routing (`src/geo/`):** Pydantic `GeoPoint` models, Haversine distance calculations, corridor multipliers, sanction/export flags, and `matplotlib` map rendering from `data/geo/deposits_and_hubs.geojson` to `artifacts/network_map.png`.
- **Finance Controls (`src/finance/cost_ledger.py`):** Four-bucket ledger (`CAPEX`, `OPEX`, `WORKING_CAPITAL`, `CONTINGENCY`) computing committed, accrued, paid, and unbilled commitments while rejecting duplicate PO IDs and `paid_usd > accrued_usd`.
- **Safety & Epistemic Gates (`src/safety/gates.py`):** Deterministic gate evaluations (`ALLOW`, `BLOCK`, `QUARANTINE`, `FREEZE_COMMITMENT`, `ABSTAIN_HUMAN_REVIEW`) compatible with the `GateDecisionLike` protocol.
- **Audit Trail (`src/governance/audit_log.py`):** Append-only JSONL log with SHA-256 hash chaining (`verify_integrity()`) to detect silent edits or broken chains (`AUDIT_CHAIN_BROKEN`).
- **Provenance Contract (`data/schemas/provenance.py`):** Pydantic models (`ProvenanceKind`, `ProvenanceRecord`, `ProvenanceManifest`) separating `SYNTHETIC_FIXTURE`, `REFERENCE_ANCHOR`, and `VERIFIED_FILING` datasets and flagging synthetic fixtures in executive briefs (`SYNTHETIC_FIXTURE_PRESENT`).
- **Narrative Briefs & Gate Dialogues (`src/reporting/narrative_brief.py`):** Structured `DialogueTurn` and `GateDialogueLog` transcripts, `ResolutionSignOff` with expiry validation, hard `BLOCK` override protection, and ledger/audit/manifest reconciliation.
- **Multi-Year YoY Reviews (`src/reporting/multi_year_review.py`):** Annual ledger and gate-escalation rollups with year-over-year deltas covering committed/paid/unbilled shifts, escalations, blocks, expired sign-offs, and reconciliation errors/warnings.
- **Guardrails & CI (`Makefile`, `scripts/guard_cwd.sh`, `.github/workflows/ci.yml`):** Portable `/bin/sh` root guard, `make verify` test + map pipeline, and `verification-artifacts` upload (`artifacts/network_map.png`, excluded from Git via `.gitignore`).

## Quick Start

```bash
sh scripts/guard_cwd.sh
make verify
```

## License

Released under the [MIT License](LICENSE).
