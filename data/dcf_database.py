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

SCHEMA_VERSION = 3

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


SCHEMA += """
CREATE TABLE IF NOT EXISTS dcf_issuer_artifacts (
    artifact_id TEXT PRIMARY KEY,
    issuer_id TEXT NOT NULL REFERENCES dcf_issuers(issuer_id),
    artifact_type TEXT NOT NULL,
    media_type TEXT,
    source_url TEXT NOT NULL,
    local_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    retrieval_status TEXT NOT NULL,
    UNIQUE(issuer_id, artifact_type, sha256)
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
        # Additive migration for databases initialized by the first schema draft.
        issuer_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(dcf_issuers)")
        }
        if "source_payload_hash" not in issuer_columns:
            connection.execute("ALTER TABLE dcf_issuers ADD COLUMN source_payload_hash TEXT")
        connection.execute(
            "INSERT INTO dcf_schema_meta(key, value) VALUES('schema_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(SCHEMA_VERSION),),
        )


def table_counts(path: str | Path) -> dict[str, int]:
    """Return row counts for the core DCF tables, useful for diagnostics."""
    tables = (
        "dcf_issuers", "dcf_issuer_artifacts", "dcf_filings", "dcf_filing_artifacts",
        "dcf_raw_facts", "dcf_metric_concepts", "dcf_normalized_facts",
        "dcf_fact_selections", "dcf_quality_checks", "dcf_derived_facts",
        "dcf_review_queue", "dcf_refresh_runs", "dcf_issuer_resolution_queue",
    )
    with dcf_database(path) as connection:
        return {
            table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in tables
        }


def rebuild_fact_selections(path: str | Path, issuer_id: str, rule_version: str = "selection-v2") -> int:
    """Select one traceable annual/instant observation per metric and fiscal year.

    All alternatives remain in dcf_normalized_facts and are linked to the
    selection with explicit accepted/rejected reasons.
    """
    import hashlib
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc).isoformat()
    with dcf_database(path) as connection:
        rows = connection.execute(
            """SELECT n.normalized_fact_id, n.canonical_metric, n.normalized_value,
                      n.normalized_unit, n.period_class, n.fiscal_year, n.fiscal_period,
                      n.is_consolidated, r.period_start, r.period_end, r.filed_date,
                      r.form, r.taxonomy, r.concept, r.source_kind, r.source_url,
                      r.accession,
                      COALESCE((SELECT MIN(m.priority) FROM dcf_metric_concepts m
                                WHERE m.canonical_metric=n.canonical_metric
                                  AND m.taxonomy=r.taxonomy AND m.concept=r.concept
                                  AND (m.issuer_id=r.issuer_id OR m.issuer_id IS NULL)), 1000)
                        AS concept_priority
               FROM dcf_normalized_facts n
               JOIN dcf_raw_facts r USING (raw_fact_id)
               WHERE n.issuer_id=? AND n.period_class IN ('annual','point_in_time')
               ORDER BY n.canonical_metric, r.period_end, r.filed_date""",
            (issuer_id,),
        ).fetchall()
        groups = {}
        for row in rows:
            period = "FY" if row["period_class"] == "annual" else "INSTANT"
            # SEC Company Facts' fy describes the filing year. Comparative
            # observations can carry a later fy than their actual financial period.
            # The period end is the reliable fiscal-year label for annual/instant facts.
            year = str(row["period_end"] or "")[:4]
            if len(year) != 4 or not year.isdigit():
                continue
            key = (row["canonical_metric"], year, period)
            groups.setdefault(key, []).append(dict(row))
        selected_count = 0
        for (metric, year, period), candidates in groups.items():
            def rank(candidate):
                form = str(candidate.get("form") or "")
                form_rank = 100 if form in {"10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"} else 80 if form in {"10-Q", "10-Q/A"} else 60 if form.startswith("6-K") else 20
                source_rank = 10 if candidate.get("source_kind") == "inline_xbrl" else 5
                consolidated_rank = 10 if candidate.get("is_consolidated") else 0
                return (consolidated_rank, form_rank, source_rank,
                        -int(candidate.get("concept_priority") or 1000),
                        str(candidate.get("filed_date") or ""),
                        str(candidate.get("period_end") or ""))
            ordered = sorted(candidates, key=rank, reverse=True)
            chosen = ordered[0]
            selection_id = hashlib.sha256(
                "|".join((issuer_id, metric, year, period, rule_version)).encode()
            ).hexdigest()[:24]
            connection.execute(
                """INSERT INTO dcf_fact_selections
                   (selection_id, issuer_id, canonical_metric, fiscal_year, fiscal_period,
                    normalized_fact_id, selection_status, selection_rule, rule_version, selected_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'selected',
                           'consolidated; annual/instant period; audited filing priority; latest filing',
                           ?, ?)
                   ON CONFLICT(issuer_id, canonical_metric, fiscal_year, fiscal_period, rule_version)
                   DO UPDATE SET normalized_fact_id=excluded.normalized_fact_id,
                     selection_status='selected', selection_rule=excluded.selection_rule,
                     selected_at=excluded.selected_at""",
                (selection_id, issuer_id, metric, year, period,
                 chosen["normalized_fact_id"], rule_version, now),
            )
            connection.execute(
                "DELETE FROM dcf_fact_selection_candidates WHERE selection_id=?",
                (selection_id,),
            )
            for index, candidate in enumerate(ordered):
                accepted = candidate["normalized_fact_id"] == chosen["normalized_fact_id"]
                reason = (
                    "Selected by deterministic source/form/context ranking."
                    if accepted else
                    "Alternative retained; lower priority than selected observation."
                )
                connection.execute(
                    """INSERT INTO dcf_fact_selection_candidates
                       (selection_id, normalized_fact_id, decision, reason, rank)
                       VALUES (?, ?, ?, ?, ?)""",
                    (selection_id, candidate["normalized_fact_id"],
                     "selected" if accepted else "rejected", reason, index + 1),
                )
            selected_count += 1
        queue_missing_annual_metrics(connection, issuer_id)
        return selected_count


def derive_quarterly_facts(path: str | Path, issuer_id: str,
                           derivation_version: str = "ytd-quarter-v1") -> int:
    """Derive standalone Q2/Q3/Q4 values from compatible cumulative SEC facts."""
    import hashlib
    import json
    from datetime import date, timedelta, datetime, timezone

    now = datetime.now(timezone.utc).isoformat()
    with dcf_database(path) as connection:
        rows = connection.execute(
            """SELECT n.normalized_fact_id, n.canonical_metric, n.normalized_value,
                      n.normalized_unit, n.period_class,
                      r.period_start, r.period_end
               FROM dcf_normalized_facts n
               JOIN dcf_raw_facts r USING (raw_fact_id)
               WHERE n.issuer_id=? AND n.period_class IN
                     ('quarter','six_month_ytd','nine_month_ytd','annual')
               ORDER BY n.canonical_metric, r.period_end""",
            (issuer_id,),
        ).fetchall()
        # Derived quarter rows are reproducible from the preserved normalized
        # observations, so replace the issuer's prior materialization on rebuild.
        connection.execute("DELETE FROM dcf_derived_facts WHERE issuer_id=?", (issuer_id,))
        groups = {}
        reported_quarters = set()
        for row in rows:
            # As with annual selections, use the observation's period end rather
            # than SEC Company Facts' filing-year metadata.
            fiscal_year = str(row["period_end"] or "")[:4]
            if row["period_class"] == "quarter":
                reported_quarters.add((
                    row["canonical_metric"], row["normalized_unit"], fiscal_year,
                    row["period_start"], row["period_end"],
                ))
            key = (row["canonical_metric"], row["normalized_unit"], fiscal_year,
                   row["period_start"])
            groups.setdefault(key, []).append(dict(row))
        created = 0
        for (metric, unit, fiscal_year, fiscal_start), observations in groups.items():
            cumulative = [row for row in observations
                          if row["period_class"] in {"six_month_ytd", "nine_month_ytd", "annual"}]
            predecessors = [row for row in observations
                            if row["period_class"] in {"quarter", "six_month_ytd", "nine_month_ytd"}]
            for current in cumulative:
                try:
                    current_end = date.fromisoformat(current["period_end"])
                    candidates = [
                        row for row in predecessors
                        if row["normalized_fact_id"] != current["normalized_fact_id"]
                        and row["period_end"] < current["period_end"]
                    ]
                    if not candidates:
                        continue
                    previous = max(candidates, key=lambda row: row["period_end"])
                    previous_end = date.fromisoformat(previous["period_end"])
                    quarter_start = previous_end + timedelta(days=1)
                    days = (current_end - quarter_start).days + 1
                    if not 80 <= days <= 100:
                        continue
                    if (metric, unit, fiscal_year, quarter_start.isoformat(),
                            current_end.isoformat()) in reported_quarters:
                        continue
                    amount = float(current["normalized_value"]) - float(previous["normalized_value"])
                except (TypeError, ValueError):
                    continue
                derived_id = hashlib.sha256(
                    "|".join((issuer_id, metric, unit, str(fiscal_year),
                              quarter_start.isoformat(), current_end.isoformat(),
                              previous["normalized_fact_id"], current["normalized_fact_id"],
                              derivation_version)).encode()
                ).hexdigest()[:24]
                note = (
                    f"Standalone quarter derived as cumulative {current['period_class']} "
                    f"value less prior cumulative/quarter value; both source facts retained."
                )
                connection.execute(
                    """INSERT OR REPLACE INTO dcf_derived_facts
                       (derived_fact_id, issuer_id, canonical_metric, normalized_value,
                        normalized_unit, period_start, period_end, derivation_type,
                        derivation_version, source_fact_ids_json, derivation_note, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 'standalone_quarter', ?, ?, ?, ?)""",
                    (derived_id, issuer_id, metric, amount, unit,
                     quarter_start.isoformat(), current_end.isoformat(),
                     derivation_version,
                     json.dumps([previous["normalized_fact_id"], current["normalized_fact_id"]]),
                     note, now),
                )
                created += 1
        return created


def queue_missing_annual_metrics(connection: sqlite3.Connection, issuer_id: str) -> int:
    """Create review items for core DCF metrics absent from revenue fiscal years."""
    import hashlib
    from datetime import datetime, timezone

    required = (
        "operating_income", "net_income", "depreciation_and_amortization",
        "capital_expenditures", "operating_cash_flow",
    )
    years = connection.execute(
        """SELECT DISTINCT fiscal_year FROM dcf_fact_selections
           WHERE issuer_id=? AND canonical_metric='revenue' AND fiscal_period='FY'""",
        (issuer_id,),
    ).fetchall()
    now = datetime.now(timezone.utc).isoformat()
    created = 0
    for year_row in years:
        year = str(year_row["fiscal_year"])
        present = {
            row["canonical_metric"] for row in connection.execute(
                """SELECT canonical_metric FROM dcf_fact_selections
                   WHERE issuer_id=? AND fiscal_year=? AND fiscal_period='FY'
                     AND selection_status='selected'""",
                (issuer_id, year),
            ).fetchall()
        }
        for metric in required:
            review_id = hashlib.sha256(
                "|".join((issuer_id, "missing_annual_metric", metric, year)).encode()
            ).hexdigest()[:24]
            if metric in present:
                connection.execute(
                    "UPDATE dcf_review_queue SET status='resolved', updated_at=? WHERE review_id=?",
                    (now, review_id),
                )
                continue
            connection.execute(
                """INSERT OR IGNORE INTO dcf_review_queue
                   (review_id, issuer_id, review_type, canonical_metric, period_end,
                    status, priority, reason, evidence_json, created_at, updated_at)
                   VALUES (?, ?, 'missing_annual_metric', ?, ?, 'open', 30,
                           'No selected consolidated annual fact found for a fiscal year with revenue. Check alternate concepts, filing contexts and extraction status.',
                           '{}', ?, ?)""",
                (review_id, issuer_id, metric, year, now, now),
            )
            created += connection.execute("SELECT changes()").fetchone()[0]
    return created


def load_dcf_facts(path: str | Path, issuer_id: str) -> list[dict[str, Any]]:
    """Return DCF-engine-compatible rows from selected SQLite facts."""
    with dcf_database(path) as connection:
        rows = connection.execute(
            """SELECT n.normalized_fact_id AS fact_id,
                      n.canonical_metric AS metric,
                      n.normalized_value, n.normalized_unit,
                      n.transformation_note AS normalization_note,
                      n.period_class, r.period_start, r.period_end,
                      r.filed_date AS filed, r.form, r.accession,
                      r.concept AS taxonomy_tag, r.source_url,
                      r.value_text AS reported_value,
                      'reported' AS observation_type,
                      'true' AS selected_for_analysis,
                      'true' AS analysis_eligible,
                      'selected' AS data_quality_status
               FROM dcf_fact_selections s
               JOIN dcf_normalized_facts n
                 ON n.normalized_fact_id=s.normalized_fact_id
               JOIN dcf_raw_facts r ON r.raw_fact_id=n.raw_fact_id
               WHERE s.issuer_id=? AND s.selection_status='selected'
                 AND s.rule_version='selection-v2'
               ORDER BY r.period_end, n.canonical_metric""",
            (issuer_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def json_payload(value: Any) -> str:
    """Serialize source payloads deterministically for stable provenance."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
