"""Tests for SEC DCF acquisition, taxonomy and period resolution."""
from data.dcf_sec_pipeline import (
    CONCEPTS, classify_period, custom_metric_candidate, expand_submission_history,
    issuer_universe, parse_inline_xbrl,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.status_code = 200
        self.text = ""

    def json(self):
        return self.payload

    def raise_for_status(self):
        return None


class FakeSession:
    def get(self, url, timeout=60, headers=None):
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



def test_custom_operating_income_extension_is_suggested_conservatively():
    assert custom_metric_candidate("company:OperatingIncome") == "operating_income"
    assert custom_metric_candidate("company:Income") is None


def test_inline_xbrl_parser_extracts_value_and_period_context():
    document = """
    <html><body>
      <xbrli:context id="FY25">
        <xbrli:entity><xbrli:identifier>1652044</xbrli:identifier></xbrli:entity>
        <xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate>
        <xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period>
      </xbrli:context>
      <xbrli:unit id="USD"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
      <ix:nonFraction name="company:OperatingIncome" contextRef="FY25"
        unitRef="USD" scale="6" sign="">129.039</ix:nonFraction>
    </body></html>
    """
    facts, contexts, units = parse_inline_xbrl(document)
    assert facts[0]["value"] == 129039000
    assert contexts["FY25"]["startdate"] == "2025-01-01"
    assert contexts["FY25"]["enddate"] == "2025-12-31"
    assert units["USD"] == "iso4217:USD"
