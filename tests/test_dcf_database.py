"""Tests for the isolated DCF SQLite schema."""
import sqlite3

import pytest

from data.dcf_database import initialize_database, table_counts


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

    assert version == "2"
    assert "dcf_filings" in tables
    assert "dcf_raw_facts" in tables


def test_filing_requires_a_registered_issuer(tmp_path):
    database_path = tmp_path / "financial_data.sqlite"
    initialize_database(database_path)

    with pytest.raises(sqlite3.IntegrityError):
        with sqlite3.connect(database_path) as connection:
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
