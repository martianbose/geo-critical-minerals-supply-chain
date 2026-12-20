import pytest
from pydantic import ValidationError

from data.schemas.provenance import (
    ProvenanceKind,
    ProvenanceManifest,
    ProvenanceRecord,
)


def test_synthetic_fixture_contract_and_restrictions():
    rec = ProvenanceRecord(
        dataset_id="FIX-GEO-01",
        relative_path="data/sample/deposits_fixture.geojson",
        kind=ProvenanceKind.SYNTHETIC_FIXTURE,
        source_name="Local Test Generator",
        fixture_seed_or_tag="seed-2026-12",
    )
    assert rec.is_synthetic() is True
    assert rec.is_anchor_or_verified() is False

    with pytest.raises(ValidationError, match="fixture_seed_or_tag"):
        ProvenanceRecord(
            dataset_id="FIX-GEO-BAD",
            relative_path="data/sample/bad.geojson",
            kind=ProvenanceKind.SYNTHETIC_FIXTURE,
            source_name="Local Test Generator",
        )

    with pytest.raises(ValidationError, match="source_url or sha256_digest"):
        ProvenanceRecord(
            dataset_id="FIX-GEO-CLAIMED",
            relative_path="data/sample/claimed.geojson",
            kind=ProvenanceKind.SYNTHETIC_FIXTURE,
            source_name="Local Test Generator",
            fixture_seed_or_tag="seed-1",
            source_url="https://example.org/filing.json",
        )


def test_reference_anchor_and_verified_filing_contracts():
    anchor = ProvenanceRecord(
        dataset_id="ANC-USGS-LI",
        relative_path="data/geo/deposits_and_hubs.geojson",
        kind=ProvenanceKind.REFERENCE_ANCHOR,
        source_name="USGS Mineral Commodity Summaries",
        anchor_citation="USGS MCS Lithium Anchor (public reference)",
    )
    assert anchor.is_anchor_or_verified() is True

    filing = ProvenanceRecord(
        dataset_id="FIL-2026-01",
        relative_path="data/filings/q4_2026.json",
        kind=ProvenanceKind.VERIFIED_FILING,
        source_name="Regulatory Filing Portal",
        source_url="https://example.gov/filings/q4-2026",
        filing_date_utc="2026-12-01T00:00:00+00:00",
        sha256_digest="a" * 64,
    )
    assert filing.is_anchor_or_verified() is True

    manifest = ProvenanceManifest(records=[anchor, filing])
    assert manifest.summarize_by_kind() == {
        "SYNTHETIC_FIXTURE": 0,
        "REFERENCE_ANCHOR": 1,
        "VERIFIED_FILING": 1,
    }
    manifest.assert_reference_only()

    fixture = ProvenanceRecord(
        dataset_id="FIX-01",
        relative_path="data/sample/mock.json",
        kind=ProvenanceKind.SYNTHETIC_FIXTURE,
        source_name="Synthetic",
        fixture_seed_or_tag="v1",
    )
    mixed = ProvenanceManifest(records=[anchor, fixture])
    with pytest.raises(ValueError, match="reference-only check"):
        mixed.assert_reference_only()
