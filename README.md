# Geo Critical Minerals Supply Chain

[![Safety & Supply Chain CI](https://github.com/martianbose/geo-critical-minerals-supply-chain/actions/workflows/ci.yml/badge.svg)](https://github.com/martianbose/geo-critical-minerals-supply-chain/actions/workflows/ci.yml)

Decision-support and supply-chain simulation repository for evaluating critical minerals across energy, construction, electronics, defense, medical imaging, and industrial manufacturing.

> Provenance note: Files under `data/geo/` and `data/sample/` separate synthetic fixtures from public reference anchors.

## What Is Inside

- **Geospatial Routing (`src/geo/`):** Pydantic `GeoPoint` models, Haversine distance calculation, corridor multipliers, sanction/export flags, and `matplotlib` map rendering from `data/geo/deposits_and_hubs.geojson`.
- **Finance Controls (`src/finance/cost_ledger.py`):** Four-bucket ledger (`CAPEX`, `OPEX`, `WORKING_CAPITAL`, `CONTINGENCY`) computing committed, accrued, paid, and unbilled commitments while rejecting duplicate PO IDs and `paid_usd > accrued_usd`.
- **Safety & Epistemic Gates (`src/safety/gates.py`):** Deterministic `ALLOW`, `BLOCK`, `QUARANTINE`, `FREEZE_COMMITMENT`, and `ABSTAIN_HUMAN_REVIEW` evaluations.
- **Audit Trail (`src/governance/audit_log.py`):** Append-only JSONL log with SHA-256 hash chaining and integrity verification.
- **Provenance Contract (`data/schemas/provenance.py`):** Pydantic models separating `SYNTHETIC_FIXTURE`, `REFERENCE_ANCHOR`, and `VERIFIED_FILING` datasets with manifest checks.
- **Narrative Briefs & Gate Dialogues (`src/reporting/narrative_brief.py`):** `DialogueTurn`, `GateDialogueLog`, `ResolutionSignOff` with expiry validation, hard `BLOCK` override protection, and ledger/audit/`ProvenanceManifest` reconciliation.
- **Multi-Year YoY Reviews (`src/reporting/multi_year_review.py`):** Annual ledger and gate-escalation rollups with year-over-year deltas for expired sign-offs and reconciliation errors/warnings.
- **Wrong-Cwd Guard & CI (`Makefile`, `scripts/guard_cwd.sh`, `.github/workflows/ci.yml`):** Portable `/bin/sh` root guard, `make verify` test + map pipeline, and `verification-artifacts` upload (`artifacts/network_map.png`, kept out of Git via `.gitignore`).

## Quick Start

```bash
sh scripts/guard_cwd.sh
make verify
```

## License

Released under the [MIT License](LICENSE).
