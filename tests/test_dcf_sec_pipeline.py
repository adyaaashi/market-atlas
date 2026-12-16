"""Tests for SEC DCF acquisition, taxonomy and period resolution."""
from data.dcf_sec_pipeline import (
    CONCEPTS, classify_period, expand_submission_history, issuer_universe,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


class FakeSession:
    def get(self, url, timeout=60):
        assert url.endswith("old-submissions.json")
        return FakeResponse({
            "accessionNumber": ["0000000000-20-000001"],
            "filingDate": ["2020-02-01"],
            "form": ["10-K"],
            "reportDate": ["2019-12-31"],
            "primaryDocument": ["annual.htm"],
        })


def test_standard_operating_income_concept_is_mapped():
    assert "OperatingIncomeLoss" in CONCEPTS["operating_income"]


def test_annual_quarter_and_point_in_time_period_classification():
    assert classify_period("operating_income", "2025-01-01", "2025-12-31") == "annual"
    assert classify_period("revenue", "2025-10-01", "2025-12-31") == "quarter"
    assert classify_period("cash_and_equivalents", None, "2025-12-31") == "point_in_time"


def test_submission_history_expands_older_sec_files():
    payload = {
        "filings": {
            "recent": {
                "accessionNumber": ["0000000000-26-000001"],
                "filingDate": ["2026-02-01"],
                "form": ["10-K"],
                "reportDate": ["2025-12-31"],
                "primaryDocument": ["new.htm"],
            },
            "files": [{"name": "old-submissions.json"}],
        }
    }
    rows = expand_submission_history(FakeSession(), "0000000000", payload)
    assert {row["accessionNumber"] for row in rows} == {
        "0000000000-20-000001", "0000000000-26-000001"
    }


def test_issuer_universe_includes_companies_without_sec_cik_for_resolution():
    universe = issuer_universe()
    assert universe
    assert all("entity_id" in row and "cik" in row for row in universe)
