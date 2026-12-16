"""Tests for the isolated DCF SQLite schema."""
import sqlite3

import pytest

from data.dcf_database import (
    dcf_database, derive_quarterly_facts, initialize_database, load_dcf_facts,
    rebuild_fact_selections, table_counts,
)


def test_initialize_database_creates_dcf_tables(tmp_path):
    database_path = tmp_path / "dcf" / "financial_data.sqlite"
    initialize_database(database_path)

    counts = table_counts(database_path)

    assert counts["dcf_issuers"] == 0
    assert counts["dcf_filings"] == 0
    assert counts["dcf_raw_facts"] == 0
    assert counts["dcf_normalized_facts"] == 0


def test_initialize_database_is_idempotent(tmp_path):
    database_path = tmp_path / "financial_data.sqlite"
    initialize_database(database_path)
    initialize_database(database_path)

    with sqlite3.connect(database_path) as connection:
        version = connection.execute(
            "SELECT value FROM dcf_schema_meta WHERE key = 'schema_version'"
        ).fetchone()[0]
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

    assert version == "3"
    assert "dcf_filings" in tables
    assert "dcf_raw_facts" in tables
    assert "dcf_issuer_artifacts" in tables


def test_filing_requires_a_registered_issuer(tmp_path):
    database_path = tmp_path / "financial_data.sqlite"
    initialize_database(database_path)

    with pytest.raises(sqlite3.IntegrityError):
        with sqlite3.connect(database_path) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(
                """INSERT INTO dcf_filings
                   (accession, issuer_id, form, filing_date, filing_url, created_at)
                   VALUES ('0000000000-00-000001', 'missing', '10-K',
                           '2026-02-01', 'https://www.sec.gov/Archives/example', 'now')"""
            )



def test_review_queues_are_created(tmp_path):
    database_path = tmp_path / "financial_data.sqlite"
    initialize_database(database_path)
    counts = table_counts(database_path)
    assert "dcf_review_queue" in counts
    assert "dcf_issuer_resolution_queue" in counts



def test_fact_selection_retains_provenance_and_loads_dcf_rows(tmp_path):
    database_path = tmp_path / "financial_data.sqlite"
    initialize_database(database_path)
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
               VALUES ('0001652044-26-000001', 'C003', '10-K', '2026-02-05',
                       '2025-12-31', 'https://www.sec.gov/example', 'now')"""
        )
        connection.execute(
            """INSERT INTO dcf_raw_facts
               (raw_fact_id, issuer_id, accession, taxonomy, concept, unit,
                value_text, numeric_value, period_start, period_end, filed_date,
                form, fiscal_year, fiscal_period, dimensions_json, source_kind,
                source_url, source_location, raw_payload_json, ingested_at)
               VALUES ('raw1', 'C003', '0001652044-26-000001', 'us-gaap',
                       'OperatingIncomeLoss', 'USD', '129039000000', 129039000000,
                       '2025-01-01', '2025-12-31', '2026-02-05', '10-K',
                       '2025', 'FY', '{}', 'companyfacts',
                       'https://www.sec.gov/example', 'OperatingIncomeLoss', '{}', 'now')"""
        )
        connection.execute(
            """INSERT INTO dcf_normalized_facts
               (normalized_fact_id, raw_fact_id, issuer_id, canonical_metric,
                normalized_value, normalized_unit, period_class, fiscal_year,
                fiscal_period, is_consolidated, transformation, mapping_version,
                normalizer_version, created_at)
               VALUES ('norm1', 'raw1', 'C003', 'operating_income', 129039000000,
                       'USD', 'annual', '2025', 'FY', 1, 'identity',
                       'test-map', 'test-normalizer', 'now')"""
        )

    assert rebuild_fact_selections(database_path, "C003") == 1
    rows = load_dcf_facts(database_path, "C003")
    assert len(rows) == 1
    assert rows[0]["metric"] == "operating_income"
    assert rows[0]["normalized_value"] == 129039000000
    assert rows[0]["source_url"] == "https://www.sec.gov/example"



def test_ytd_facts_derive_source_linked_standalone_quarters(tmp_path):
    database_path = tmp_path / "financial_data.sqlite"
    initialize_database(database_path)
    observations = [
        ("Q1", "2025-01-01", "2025-03-31", 100.0, "quarter"),
        ("H1", "2025-01-01", "2025-06-30", 230.0, "six_month_ytd"),
        ("Q3YTD", "2025-01-01", "2025-09-30", 390.0, "nine_month_ytd"),
        ("FY", "2025-01-01", "2025-12-31", 600.0, "annual"),
    ]
    with dcf_database(database_path) as connection:
        connection.execute(
            """INSERT INTO dcf_issuers
               (issuer_id, cik, legal_name, created_at, updated_at)
               VALUES ('C003', '0001652044', 'Alphabet Inc.', 'now', 'now')"""
        )
        for accession_suffix, start, end, value, period_class in observations:
            accession = f"0001652044-26-{accession_suffix:0>6}"
            connection.execute(
                """INSERT INTO dcf_filings
                   (accession, issuer_id, form, filing_date, report_period_end,
                    filing_url, created_at)
                   VALUES (?, 'C003', '10-Q', '2026-02-05', ?, 'https://www.sec.gov/example', 'now')""",
                (accession, end),
            )
            raw_id = f"raw-{accession_suffix}"
            normalized_id = f"norm-{accession_suffix}"
            connection.execute(
                """INSERT INTO dcf_raw_facts
                   (raw_fact_id, issuer_id, accession, taxonomy, concept, unit,
                    value_text, numeric_value, period_start, period_end, filed_date,
                    form, fiscal_year, fiscal_period, dimensions_json, source_kind,
                    source_url, source_location, raw_payload_json, ingested_at)
                   VALUES (?, 'C003', ?, 'us-gaap', 'RevenueFromContractWithCustomerExcludingAssessedTax',
                           'USD', ?, ?, ?, ?, '2026-02-05', '10-Q', '2025', ?, '{}',
                           'companyfacts', 'https://www.sec.gov/example', 'Revenue', '{}', 'now')""",
                (raw_id, accession, str(value), value, start, end, period_class),
            )
            connection.execute(
                """INSERT INTO dcf_normalized_facts
                   (normalized_fact_id, raw_fact_id, issuer_id, canonical_metric,
                    normalized_value, normalized_unit, period_class, fiscal_year,
                    fiscal_period, is_consolidated, transformation, mapping_version,
                    normalizer_version, created_at)
                   VALUES (?, ?, 'C003', 'revenue', ?, 'USD', ?, '2025', ?, 1,
                           'identity', 'test-map', 'test-normalizer', 'now')""",
                (normalized_id, raw_id, value, period_class, period_class),
            )

    assert derive_quarterly_facts(database_path, "C003") == 3
    with dcf_database(database_path) as connection:
        derived = connection.execute(
            """SELECT normalized_value, period_start, period_end, source_fact_ids_json
               FROM dcf_derived_facts ORDER BY period_end"""
        ).fetchall()
    assert [row["normalized_value"] for row in derived] == [130.0, 160.0, 210.0]
    assert all(len(row["source_fact_ids_json"]) > 2 for row in derived)



def test_fact_selection_uses_period_end_year_not_sec_filing_fy(tmp_path):
    database_path = tmp_path / "financial_data.sqlite"
    initialize_database(database_path)
    with dcf_database(database_path) as connection:
        connection.execute(
            """INSERT INTO dcf_issuers
               (issuer_id, cik, legal_name, created_at, updated_at)
               VALUES ('C001', '0001045810', 'NVIDIA Corporation', 'now', 'now')"""
        )
        connection.execute(
            """INSERT INTO dcf_filings
               (accession, issuer_id, form, filing_date, report_period_end,
                filing_url, created_at)
               VALUES ('0001045810-24-000001', 'C001', '10-K', '2024-02-21',
                       '2024-01-28', 'https://www.sec.gov/example', 'now')"""
        )
        connection.execute(
            """INSERT INTO dcf_raw_facts
               (raw_fact_id, issuer_id, accession, taxonomy, concept, unit,
                value_text, numeric_value, period_start, period_end, filed_date,
                form, fiscal_year, fiscal_period, dimensions_json, source_kind,
                source_url, source_location, raw_payload_json, ingested_at)
               VALUES ('raw-capex', 'C001', '0001045810-24-000001', 'us-gaap',
                       'PaymentsToAcquireProductiveAssets', 'USD', '976000000',
                       976000000, '2021-02-01', '2022-01-30', '2024-02-21',
                       '10-K', '2024', 'FY', '{}', 'companyfacts',
                       'https://www.sec.gov/example', 'PaymentsToAcquireProductiveAssets',
                       '{}', 'now')"""
        )
        connection.execute(
            """INSERT INTO dcf_normalized_facts
               (normalized_fact_id, raw_fact_id, issuer_id, canonical_metric,
                normalized_value, normalized_unit, period_class, fiscal_year,
                fiscal_period, is_consolidated, transformation, mapping_version,
                normalizer_version, created_at)
               VALUES ('norm-capex', 'raw-capex', 'C001', 'capital_expenditures',
                       976000000, 'USD', 'annual', '2024', 'FY', 1, 'identity',
                       'test-map', 'test-normalizer', 'now')"""
        )

    assert rebuild_fact_selections(database_path, "C001") == 1
    with dcf_database(database_path) as connection:
        selection = connection.execute(
            """SELECT fiscal_year, rule_version FROM dcf_fact_selections
               WHERE issuer_id='C001' AND canonical_metric='capital_expenditures'
                 AND selection_status='selected'"""
        ).fetchone()

    assert selection["fiscal_year"] == "2022"
    assert selection["rule_version"] == "selection-v2"
