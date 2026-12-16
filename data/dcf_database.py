"""SQLite persistence layer for Market Atlas' dedicated DCF data system.

The database is additive to the existing CSV pipeline. Raw filing observations
are immutable; normalized facts and selection decisions are versioned so a
change in taxonomy mapping or selection logic never destroys source evidence.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 2

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS dcf_schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dcf_issuers (
    issuer_id TEXT PRIMARY KEY,
    cik TEXT NOT NULL UNIQUE,
    legal_name TEXT NOT NULL,
    fiscal_year_end TEXT,
    reporting_basis TEXT,
    exchange TEXT,
    source_payload_hash TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dcf_ticker_history (
    ticker_id INTEGER PRIMARY KEY,
    issuer_id TEXT NOT NULL REFERENCES dcf_issuers(issuer_id),
    ticker TEXT NOT NULL,
    exchange TEXT,
    valid_from TEXT,
    valid_to TEXT,
    source_url TEXT,
    UNIQUE(issuer_id, ticker, valid_from)
);

CREATE TABLE IF NOT EXISTS dcf_filings (
    accession TEXT PRIMARY KEY,
    issuer_id TEXT NOT NULL REFERENCES dcf_issuers(issuer_id),
    form TEXT NOT NULL,
    filing_date TEXT NOT NULL,
    report_period_end TEXT,
    accepted_at TEXT,
    primary_document TEXT,
    filing_url TEXT NOT NULL,
    is_amendment INTEGER NOT NULL DEFAULT 0,
    amendment_of_accession TEXT REFERENCES dcf_filings(accession),
    retrieval_status TEXT NOT NULL DEFAULT 'discovered',
    retrieved_at TEXT,
    source_payload_hash TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dcf_filings_issuer_period
    ON dcf_filings(issuer_id, report_period_end, form);
CREATE INDEX IF NOT EXISTS idx_dcf_filings_date
    ON dcf_filings(issuer_id, filing_date);

CREATE TABLE IF NOT EXISTS dcf_filing_artifacts (
    artifact_id TEXT PRIMARY KEY,
    accession TEXT NOT NULL REFERENCES dcf_filings(accession),
    artifact_type TEXT NOT NULL,
    media_type TEXT,
    source_url TEXT NOT NULL,
    local_path TEXT,
    sha256 TEXT,
    retrieved_at TEXT NOT NULL,
    retrieval_status TEXT NOT NULL,
    UNIQUE(accession, artifact_type, sha256)
);

CREATE TABLE IF NOT EXISTS dcf_raw_facts (
    raw_fact_id TEXT PRIMARY KEY,
    issuer_id TEXT NOT NULL REFERENCES dcf_issuers(issuer_id),
    accession TEXT REFERENCES dcf_filings(accession),
    taxonomy TEXT NOT NULL,
    concept TEXT NOT NULL,
    unit TEXT NOT NULL,
    value_text TEXT NOT NULL,
    numeric_value REAL,
    context_id TEXT,
    period_start TEXT,
    period_end TEXT NOT NULL,
    filed_date TEXT,
    form TEXT,
    fiscal_year TEXT,
    fiscal_period TEXT,
    frame TEXT,
    dimensions_json TEXT NOT NULL DEFAULT '{}',
    source_kind TEXT NOT NULL,
    source_url TEXT,
    source_location TEXT,
    raw_payload_json TEXT NOT NULL,
    ingested_at TEXT NOT NULL,
    UNIQUE(issuer_id, accession, taxonomy, concept, context_id,
           period_start, period_end, unit, value_text, dimensions_json)
);
CREATE INDEX IF NOT EXISTS idx_dcf_raw_metric_lookup
    ON dcf_raw_facts(issuer_id, concept, period_end);
CREATE INDEX IF NOT EXISTS idx_dcf_raw_accession
    ON dcf_raw_facts(accession);

CREATE TABLE IF NOT EXISTS dcf_metric_concepts (
    mapping_id INTEGER PRIMARY KEY,
    canonical_metric TEXT NOT NULL,
    taxonomy TEXT NOT NULL,
    concept TEXT NOT NULL,
    issuer_id TEXT REFERENCES dcf_issuers(issuer_id),
    unit_family TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 100,
    mapping_version TEXT NOT NULL,
    valid_from TEXT,
    valid_to TEXT,
    mapping_notes TEXT,
    UNIQUE(canonical_metric, taxonomy, concept, issuer_id, mapping_version)
);

CREATE TABLE IF NOT EXISTS dcf_normalized_facts (
    normalized_fact_id TEXT PRIMARY KEY,
    raw_fact_id TEXT NOT NULL REFERENCES dcf_raw_facts(raw_fact_id),
    issuer_id TEXT NOT NULL REFERENCES dcf_issuers(issuer_id),
    canonical_metric TEXT NOT NULL,
    normalized_value REAL NOT NULL,
    normalized_unit TEXT NOT NULL,
    period_class TEXT NOT NULL,
    fiscal_year TEXT,
    fiscal_period TEXT,
    is_consolidated INTEGER NOT NULL DEFAULT 1,
    transformation TEXT NOT NULL DEFAULT 'identity',
    transformation_note TEXT,
    mapping_version TEXT NOT NULL,
    normalizer_version TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(raw_fact_id, canonical_metric, mapping_version, normalizer_version)
);
CREATE INDEX IF NOT EXISTS idx_dcf_normalized_period
    ON dcf_normalized_facts(issuer_id, canonical_metric, fiscal_year, fiscal_period);
"""


SCHEMA += """
CREATE TABLE IF NOT EXISTS dcf_fact_selections (
    selection_id TEXT PRIMARY KEY,
    issuer_id TEXT NOT NULL REFERENCES dcf_issuers(issuer_id),
    canonical_metric TEXT NOT NULL,
    fiscal_year TEXT NOT NULL,
    fiscal_period TEXT NOT NULL,
    normalized_fact_id TEXT NOT NULL REFERENCES dcf_normalized_facts(normalized_fact_id),
    selection_status TEXT NOT NULL,
    selection_rule TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    selected_at TEXT NOT NULL,
    UNIQUE(issuer_id, canonical_metric, fiscal_year, fiscal_period, rule_version)
);

CREATE TABLE IF NOT EXISTS dcf_fact_selection_candidates (
    candidate_id INTEGER PRIMARY KEY,
    selection_id TEXT NOT NULL REFERENCES dcf_fact_selections(selection_id),
    normalized_fact_id TEXT NOT NULL REFERENCES dcf_normalized_facts(normalized_fact_id),
    decision TEXT NOT NULL,
    reason TEXT NOT NULL,
    rank INTEGER
);

CREATE TABLE IF NOT EXISTS dcf_quality_checks (
    check_id TEXT PRIMARY KEY,
    issuer_id TEXT NOT NULL REFERENCES dcf_issuers(issuer_id),
    accession TEXT REFERENCES dcf_filings(accession),
    canonical_metric TEXT,
    fiscal_year TEXT,
    check_type TEXT NOT NULL,
    status TEXT NOT NULL,
    message TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    checked_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dcf_quality_issuer
    ON dcf_quality_checks(issuer_id, check_type, status);

CREATE TABLE IF NOT EXISTS dcf_derived_facts (
    derived_fact_id TEXT PRIMARY KEY,
    issuer_id TEXT NOT NULL REFERENCES dcf_issuers(issuer_id),
    canonical_metric TEXT NOT NULL,
    normalized_value REAL NOT NULL,
    normalized_unit TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    derivation_type TEXT NOT NULL,
    derivation_version TEXT NOT NULL,
    source_fact_ids_json TEXT NOT NULL,
    derivation_note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(issuer_id, canonical_metric, period_start, period_end,
           derivation_type, derivation_version)
);
"""


SCHEMA += """
CREATE TABLE IF NOT EXISTS dcf_review_queue (
    review_id TEXT PRIMARY KEY,
    issuer_id TEXT NOT NULL REFERENCES dcf_issuers(issuer_id),
    accession TEXT REFERENCES dcf_filings(accession),
    review_type TEXT NOT NULL,
    canonical_metric TEXT,
    taxonomy TEXT,
    concept TEXT,
    period_end TEXT,
    candidate_value TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    priority INTEGER NOT NULL DEFAULT 50,
    reason TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(issuer_id, accession, review_type, taxonomy, concept, period_end)
);

CREATE TABLE IF NOT EXISTS dcf_refresh_runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    scope TEXT NOT NULL,
    status TEXT NOT NULL,
    issuers_attempted INTEGER NOT NULL DEFAULT 0,
    filings_discovered INTEGER NOT NULL DEFAULT 0,
    facts_ingested INTEGER NOT NULL DEFAULT 0,
    review_items_created INTEGER NOT NULL DEFAULT 0,
    errors_json TEXT NOT NULL DEFAULT '[]'
);
"""


SCHEMA += """
CREATE TABLE IF NOT EXISTS dcf_issuer_resolution_queue (
    entity_id TEXT PRIMARY KEY,
    company_name TEXT NOT NULL,
    ticker TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    reason TEXT NOT NULL,
    candidate_cik TEXT,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def connect_database(path: str | Path) -> sqlite3.Connection:
    """Open a DCF database with foreign keys and a bounded busy timeout."""
    database_path = Path(path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection


@contextmanager
def dcf_database(path: str | Path) -> Iterator[sqlite3.Connection]:
    """Yield a transaction-safe connection and close it after use."""
    connection = connect_database(path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database(path: str | Path) -> None:
    """Create the DCF schema without modifying existing CSV source data."""
    with dcf_database(path) as connection:
        connection.executescript(SCHEMA)
        connection.execute(
            "INSERT INTO dcf_schema_meta(key, value) VALUES('schema_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(SCHEMA_VERSION),),
        )


def table_counts(path: str | Path) -> dict[str, int]:
    """Return row counts for the core DCF tables, useful for diagnostics."""
    tables = (
        "dcf_issuers", "dcf_filings", "dcf_filing_artifacts",
        "dcf_raw_facts", "dcf_metric_concepts", "dcf_normalized_facts",
        "dcf_fact_selections", "dcf_quality_checks", "dcf_derived_facts",
        "dcf_review_queue", "dcf_refresh_runs", "dcf_issuer_resolution_queue",
    )
    with dcf_database(path) as connection:
        return {
            table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in tables
        }


def json_payload(value: Any) -> str:
    """Serialize source payloads deterministically for stable provenance."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
