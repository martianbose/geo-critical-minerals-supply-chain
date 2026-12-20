from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, model_validator

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class ProvenanceKind(str, Enum):
    SYNTHETIC_FIXTURE = "SYNTHETIC_FIXTURE"
    REFERENCE_ANCHOR = "REFERENCE_ANCHOR"
    VERIFIED_FILING = "VERIFIED_FILING"


class ProvenanceRecord(BaseModel):
    dataset_id: str = Field(min_length=1)
    relative_path: str = Field(min_length=1)
    kind: ProvenanceKind
    source_name: str = Field(min_length=1)
    source_url: str | None = None
    anchor_citation: str | None = None
    fixture_seed_or_tag: str | None = None
    filing_date_utc: str | None = None
    sha256_digest: str | None = None
    notes: str = Field(default="")

    @model_validator(mode="after")
    def _validate_kind_contract(self) -> "ProvenanceRecord":
        if self.kind == ProvenanceKind.SYNTHETIC_FIXTURE:
            if not self.fixture_seed_or_tag:
                raise ValueError(
                    "SYNTHETIC_FIXTURE requires fixture_seed_or_tag"
                )
            if self.source_url or self.sha256_digest:
                raise ValueError(
                    "SYNTHETIC_FIXTURE must not set source_url or sha256_digest"
                )
        elif self.kind == ProvenanceKind.REFERENCE_ANCHOR:
            if not (self.source_url or self.anchor_citation):
                raise ValueError(
                    "REFERENCE_ANCHOR requires source_url or anchor_citation"
                )
        elif self.kind == ProvenanceKind.VERIFIED_FILING:
            if not self.source_url or not self.filing_date_utc:
                raise ValueError(
                    "VERIFIED_FILING requires source_url and filing_date_utc"
                )
            datetime.fromisoformat(self.filing_date_utc)
            if not self.sha256_digest or not _SHA256_RE.match(self.sha256_digest):
                raise ValueError(
                    "VERIFIED_FILING requires a 64-character hex sha256_digest"
                )
        return self

    def is_synthetic(self) -> bool:
        return self.kind == ProvenanceKind.SYNTHETIC_FIXTURE

    def is_anchor_or_verified(self) -> bool:
        return self.kind in {
            ProvenanceKind.REFERENCE_ANCHOR,
            ProvenanceKind.VERIFIED_FILING,
        }


class ProvenanceManifest(BaseModel):
    manifest_version: Literal["1.0"] = "1.0"
    records: list[ProvenanceRecord] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_unique_ids(self) -> "ProvenanceManifest":
        seen: set[str] = set()
        for rec in self.records:
            if rec.dataset_id in seen:
                raise ValueError(f"Duplicate dataset_id in manifest: {rec.dataset_id}")
            seen.add(rec.dataset_id)
        return self

    def summarize_by_kind(self) -> dict[str, int]:
        counts = {kind.value: 0 for kind in ProvenanceKind}
        for rec in self.records:
            counts[rec.kind.value] += 1
        return counts

    def assert_reference_only(self) -> None:
        synthetic = [r.dataset_id for r in self.records if r.is_synthetic()]
        if synthetic:
            raise ValueError(
                f"Manifest contains synthetic fixtures in reference-only check: {synthetic}"
            )
