"""Tests for SEC DCF acquisition, taxonomy and period resolution."""
from data.dcf_database import dcf_database, initialize_database
from data.dcf_sec_pipeline import (
    CONCEPTS, classify_period, custom_metric_candidate, expand_submission_history,
    ingest_companyfacts, issuer_universe, parse_inline_xbrl,
    rebuild_normalizations_from_archive,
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


def test_d_and_a_standard_and_issuer_extension_concepts_are_mapped():
    assert "Depreciation" in CONCEPTS["depreciation_and_amortization"]
    assert custom_metric_candidate("msft:DepreciationAmortizationAndOther") == "depreciation_and_amortization"
    assert custom_metric_candidate("company:DepreciationExpense") is None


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



def test_unmapped_company_fact_is_preserved_and_queued(tmp_path):
    database_path = tmp_path / "financial_data.sqlite"
    initialize_database(database_path)
    accession = "0001652044-26-000001"
    with dcf_database(database_path) as connection:
        connection.execute(
            """INSERT INTO dcf_issuers
               (issuer_id, cik, legal_name, created_at, updated_at)
               VALUES ('C003', '0001652044', 'Alphabet Inc.', 'now', 'now')"""
        )
        connection.execute(
            """INSERT INTO dcf_filings
               (accession, issuer_id, form, filing_date, report_period_end,
                filing_url, created_at)
               VALUES (?, 'C003', '10-K', '2026-02-05', '2025-12-31',
                       'https://www.sec.gov/example', 'now')""",
            (accession,),
        )
        payload = {
            "facts": {
                "us-gaap": {
                    "OperatingIncomeLoss": {
                        "units": {"USD": [{
                            "accn": accession, "form": "10-K", "filed": "2026-02-05",
                            "fy": 2025, "fp": "FY", "start": "2025-01-01",
                            "end": "2025-12-31", "val": 129039000000,
                        }]}
                    },
                    "UnmappedOperatingExpenseDetail": {
                        "units": {"USD": [{
                            "accn": accession, "form": "10-K", "filed": "2026-02-05",
                            "fy": 2025, "fp": "FY", "start": "2025-01-01",
                            "end": "2025-12-31", "val": 123000000,
                        }]}
                    },
                }
            }
        }
        inserted, reviews = ingest_companyfacts(connection, "C003", "0001652044", payload)
        raw_count = connection.execute("SELECT COUNT(*) FROM dcf_raw_facts").fetchone()[0]
        review_count = connection.execute("SELECT COUNT(*) FROM dcf_review_queue").fetchone()[0]

    assert inserted == 2
    assert reviews == 1
    assert raw_count == 2
    assert review_count == 1




def test_backfill_combines_matching_depreciation_and_amortization(tmp_path):
    database_path = tmp_path / "financial_data.sqlite"
    initialize_database(database_path)
    accession = "0001652044-26-000001"
    with dcf_database(database_path) as connection:
        connection.execute(
            """INSERT INTO dcf_issuers
               (issuer_id, cik, legal_name, created_at, updated_at)
               VALUES ('C003', '0001652044', 'Alphabet Inc.', 'now', 'now')"""
        )
        connection.execute(
            """INSERT INTO dcf_filings
               (accession, issuer_id, form, filing_date, report_period_end,
                filing_url, created_at)
               VALUES (?, 'C003', '10-K', '2026-02-05', '2025-12-31',
                       'https://www.sec.gov/example', 'now')""",
            (accession,),
        )
        for fact_id, concept, value in (
            ("dep", "Depreciation", 100.0),
            ("amort", "AmortizationOfIntangibleAssets", 20.0),
        ):
            connection.execute(
                """INSERT INTO dcf_raw_facts
                   (raw_fact_id, issuer_id, accession, taxonomy, concept, unit,
                    value_text, numeric_value, context_id, period_start, period_end,
                    filed_date, form, fiscal_year, fiscal_period, dimensions_json,
                    source_kind, source_url, source_location, raw_payload_json, ingested_at)
                   VALUES (?, 'C003', ?, 'us-gaap', ?, 'USD', ?, ?, ?,
                           '2025-01-01', '2025-12-31', '2026-02-05', '10-K',
                           '2025', 'FY', '{}', 'companyfacts', 'https://www.sec.gov/example',
                           '', '{}', 'now')""",
                (fact_id, accession, concept, str(value), value, "FY2025_DEP" if concept == "Depreciation" else "FY2025_AMORT"),
            )

    result = rebuild_normalizations_from_archive(database_path)
    with dcf_database(database_path) as connection:
        normalized = connection.execute(
            """SELECT normalized_value, transformation, transformation_note
               FROM dcf_normalized_facts
               WHERE issuer_id='C003' AND canonical_metric='depreciation_and_amortization'"""
        ).fetchone()

    assert result["issuers_processed"] == 1
    assert normalized["normalized_value"] == 120.0
    assert normalized["transformation"] == "sum_components"
    assert "same SEC filing" in normalized["transformation_note"]

def test_companyfacts_comparative_observation_uses_period_end_fiscal_year(tmp_path):
    database_path = tmp_path / "financial_data.sqlite"
    initialize_database(database_path)
    with dcf_database(database_path) as connection:
        connection.execute(
            """INSERT INTO dcf_issuers
               (issuer_id, cik, legal_name, created_at, updated_at)
               VALUES ('C001', '0001045810', 'NVIDIA Corporation', 'now', 'now')"""
        )
        payload = {
            "facts": {
                "us-gaap": {
                    "PaymentsToAcquireProductiveAssets": {
                        "units": {"USD": [{
                            "accn": "0001045810-24-000001",
                            "form": "10-K",
                            "filed": "2024-02-21",
                            "fy": 2024,
                            "fp": "FY",
                            "start": "2021-02-01",
                            "end": "2022-01-30",
                            "val": 976000000,
                        }]}
                    }
                }
            }
        }
        ingest_companyfacts(connection, "C001", "0001045810", payload)
        normalized = connection.execute(
            """SELECT fiscal_year, normalized_value
               FROM dcf_normalized_facts
               WHERE issuer_id='C001' AND canonical_metric='capital_expenditures'"""
        ).fetchone()

    assert normalized["fiscal_year"] == "2022"
    assert normalized["normalized_value"] == 976000000
