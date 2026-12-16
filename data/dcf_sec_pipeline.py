"""SEC-first DCF financial archive and discovery pipeline.

This module is deliberately independent of the news/event acquisition pipeline.
It archives issuer filing metadata and all Company Facts observations, then
maps supported concepts into an auditable normalized financial layer. Unmapped
concepts and unresolved issuer identities are queued rather than discarded.

SEC fair-access policy: configure SEC_USER_AGENT with a real contact string.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

try:
    from .dcf_database import dcf_database, initialize_database
except ImportError:
    from dcf_database import dcf_database, initialize_database

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
ARCHIVE = DATA / "dcf" / "filings"
ENTITIES_CSV = DATA / "entities.csv"
TICKERS_CSV = DATA / "company_tickers.csv"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
ARCHIVES_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/{document}"
DATABASE_PATH = DATA / "dcf" / "financial_data.sqlite"
ANALYSIS_YEARS = 10
PIPELINE_VERSION = "1.0.0"
FINANCIAL_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "20-F/A",
                   "40-F", "40-F/A", "6-K", "6-K/A"}
TRACKED_FORMS = FINANCIAL_FORMS | {"8-K", "8-K/A", "S-1", "S-1/A", "F-1", "F-1/A"}

# Canonical metric -> standard US-GAAP concepts, ordered by preferred meaning.
CONCEPTS = {
    "revenue": ["RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
                "SalesRevenueNet", "SalesRevenueGoodsNet", "SalesRevenueServicesNet"],
    "cost_of_revenue": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "gross_profit": ["GrossProfit"],
    "operating_income": ["OperatingIncomeLoss"],
    "operating_expenses": ["OperatingExpenses"],
    "research_and_development": ["ResearchAndDevelopmentExpense"],
    "selling_general_and_administrative": ["SellingGeneralAndAdministrativeExpense"],
    "net_income": ["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAttributableToParent",
                   "NetIncomeLossAvailableToCommonStockholdersBasic"],
    "pretax_income": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                      "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "income_tax_expense": ["IncomeTaxExpenseBenefit"],
    "interest_expense": ["InterestExpenseNonOperating", "InterestAndDebtExpense"],
    "depreciation_and_amortization": ["DepreciationDepletionAndAmortization",
        "DepreciationDepletionAndAmortizationPropertyPlantAndEquipment",
        "DepreciationAmortizationAndAccretionNet"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capital_expenditures": ["PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsToAcquirePropertyPlantAndEquipmentAndIntangibleAssets"],
    "cash_and_equivalents": ["CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "short_term_investments": ["ShortTermInvestments", "AvailableForSaleSecuritiesCurrent"],
    "total_assets": ["Assets"],
    "current_assets": ["AssetsCurrent"],
    "current_liabilities": ["LiabilitiesCurrent"],
    "total_liabilities": ["Liabilities"],
    "short_term_debt": ["ShortTermBorrowings", "ShortTermDebtCurrent", "CommercialPaper"],
    "long_term_debt_current": ["LongTermDebtCurrent",
        "LongTermDebtAndFinanceLeaseObligationsCurrent"],
    "long_term_debt_noncurrent": ["LongTermDebtNoncurrent",
        "LongTermDebtAndFinanceLeaseObligationsNoncurrent"],
    "stockholders_equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "minority_interest": ["MinorityInterest"],
    "diluted_shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    "common_shares_outstanding": ["EntityCommonStockSharesOutstanding"],
    "earnings_per_share_diluted": ["EarningsPerShareDiluted"],
    "stock_based_compensation": ["ShareBasedCompensation"],
    "dividends_paid": ["PaymentsOfDividends"],
    "share_repurchases": ["PaymentsForRepurchaseOfCommonStock"],
}
TAG_TO_METRIC = {tag: metric for metric, tags in CONCEPTS.items() for tag in tags}
POINT_IN_TIME = {
    "cash_and_equivalents", "short_term_investments", "total_assets", "current_assets",
    "current_liabilities", "total_liabilities", "short_term_debt",
    "long_term_debt_current", "long_term_debt_noncurrent", "stockholders_equity",
    "minority_interest", "common_shares_outstanding",
}
SHARE_METRICS = {"diluted_shares", "common_shares_outstanding"}
PER_SHARE_METRICS = {"earnings_per_share_diluted"}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_id(*parts: Any) -> str:
    raw = "|".join("" if p is None else str(p) for p in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def read_csv(path: Path) -> list[dict[str, str]]:
    import csv
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def sec_session() -> requests.Session:
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not user_agent or "@" not in user_agent:
        raise RuntimeError(
            "Set SEC_USER_AGENT to a real contact string, e.g. "
            "'MarketAtlas Research contact@example.com'."
        )
    session = requests.Session()
    session.headers.update({
        "User-Agent": user_agent,
        "Accept-Encoding": "gzip, deflate",
        "Host": "data.sec.gov",
    })
    return session


def sec_get(session: requests.Session, url: str, *, attempts: int = 5) -> requests.Response:
    last_error = None
    for attempt in range(attempts):
        try:
            response = session.get(url, timeout=60)
            if response.status_code in {403, 404}:
                response.raise_for_status()
            if response.status_code == 429 or response.status_code >= 500:
                time.sleep(min(2 ** attempt, 20))
                continue
            response.raise_for_status()
            time.sleep(0.12)  # stay below SEC fair-access request rates
            return response
        except requests.RequestException as exc:
            last_error = exc
            if getattr(getattr(exc, "response", None), "status_code", None) in {403, 404}:
                raise
            time.sleep(min(2 ** attempt, 20))
    raise RuntimeError(f"SEC request failed after {attempts} attempts: {url}: {last_error}")


def write_json(path: Path, payload: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(encoded, encoding="utf-8")
    tmp.replace(path)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def issuer_universe() -> list[dict[str, str]]:
    entities = {
        row["entity_id"]: row for row in read_csv(ENTITIES_CSV)
        if row.get("entity_type", "").casefold() == "company"
    }
    ticker_rows = {row["entity_id"]: row for row in read_csv(TICKERS_CSV)}
    universe = []
    for entity_id, entity in entities.items():
        ticker_row = ticker_rows.get(entity_id, {})
        universe.append({
            "entity_id": entity_id,
            "name": entity.get("name", ""),
            "ticker": ticker_row.get("ticker", ""),
            "cik": re.sub(r"\D", "", ticker_row.get("cik", "") or "").zfill(10)
                   if ticker_row.get("cik", "").strip() else "",
            "enabled": ticker_row.get("enabled", "false").casefold() == "true",
        })
    return universe


def submissions_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    recent = payload.get("filings", {}).get("recent", {})
    keys = list(recent)
    rows = [{key: recent[key][i] for key in keys if i < len(recent.get(key, []))}
            for i in range(max((len(recent.get(key, [])) for key in keys), default=0))]
    for old_file in payload.get("filings", {}).get("files", []):
        name = old_file.get("name")
        if not name:
            continue
        rows.append({"_older_file": name})
    return rows


def expand_submission_history(session: requests.Session, cik: str,
                              payload: dict[str, Any]) -> list[dict[str, Any]]:
    filings = payload.get("filings", {})
    recent = filings.get("recent", {})
    fields = list(recent)
    rows = [{key: recent[key][i] for key in fields if i < len(recent.get(key, []))}
            for i in range(max((len(recent.get(key, [])) for key in fields), default=0))]
    for older in filings.get("files", []):
        name = older.get("name")
        if not name:
            continue
        old_payload = sec_get(session, f"https://data.sec.gov/submissions/{name}").json()
        old_recent = old_payload.get("filings", {}).get("recent", old_payload)
        old_fields = list(old_recent)
        rows.extend(
            {key: old_recent[key][i] for key in old_fields if i < len(old_recent.get(key, []))}
            for i in range(max((len(old_recent.get(key, [])) for key in old_fields), default=0))
        )
    unique = {}
    for row in rows:
        accession = row.get("accessionNumber")
        if accession:
            unique[accession] = row
    return sorted(unique.values(), key=lambda row: (
        str(row.get("filingDate", "")), str(row.get("accessionNumber", ""))
    ))


def classify_period(metric: str, start: str | None, end: str) -> str:
    if metric in POINT_IN_TIME:
        return "point_in_time"
    if not start:
        return "unknown_duration"
    try:
        from datetime import date
        days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    except (TypeError, ValueError):
        return "unknown_duration"
    if 80 <= days <= 100:
        return "quarter"
    if 150 <= days <= 220:
        return "six_month_ytd"
    if 240 <= days <= 310:
        return "nine_month_ytd"
    if 350 <= days <= 380:
        return "annual"
    return "other_duration"


def canonical_unit(metric: str, unit: str) -> str:
    if metric in SHARE_METRICS:
        return "shares"
    if metric in PER_SHARE_METRICS:
        return "USD/share"
    if unit in {"USD", "USD/shares"}:
        return unit
    return unit


def record_unmapped_concept(connection, issuer_id: str, accession: str | None,
                            taxonomy: str, concept: str, period_end: str,
                            value: Any, evidence: dict[str, Any]) -> bool:
    # Keep unmapped custom taxonomy observations in review rather than silently dropping them.
    now = utcnow()
    review_id = stable_id(issuer_id, accession, "unmapped_concept", taxonomy, concept, period_end)
    connection.execute(
        """INSERT OR IGNORE INTO dcf_review_queue
           (review_id, issuer_id, accession, review_type, taxonomy, concept,
            period_end, candidate_value, status, priority, reason, evidence_json,
            created_at, updated_at)
           VALUES (?, ?, ?, 'unmapped_concept', ?, ?, ?, ?, 'open', 60,
                   'Potentially relevant financial concept has no canonical mapping.',
                   ?, ?, ?)""",
        (review_id, issuer_id, accession, taxonomy, concept, period_end,
         str(value), json.dumps(evidence, sort_keys=True), now, now),
    )
    return connection.execute("SELECT changes()").fetchone()[0] > 0


def ingest_companyfacts(connection, issuer_id: str, cik: str,
                        facts_payload: dict[str, Any], analysis_years: int = ANALYSIS_YEARS) -> tuple[int, int]:
    ingested = 0
    review_count = 0
    cutoff_year = datetime.now(timezone.utc).year - analysis_years
    namespaces = facts_payload.get("facts", {})
    for taxonomy, concepts in namespaces.items():
        for concept, detail in concepts.items():
            metric = TAG_TO_METRIC.get(concept) if taxonomy == "us-gaap" else None
            units = detail.get("units", {})
            for unit, observations in units.items():
                for observation in observations:
                    accession = observation.get("accn") or None
                    end = observation.get("end")
                    if not end:
                        continue
                    form = observation.get("form", "")
                    filed = observation.get("filed", "")
                    start = observation.get("start")
                    fy = str(observation.get("fy") or end[:4])
                    fp = str(observation.get("fp") or "")
                    value = observation.get("val")
                    frame = observation.get("frame")
                    context = {
                        "fy": observation.get("fy"), "fp": fp,
                        "frame": frame, "form": form,
                        "filed": filed, "accn": accession,
                    }
                    if metric is None:
                        # Ignore non-financial DEI metadata, but queue custom
                        # company concepts and potentially relevant GAAP concepts.
                        if taxonomy != "dei" and re.search(
                            r"revenue|sales|income|profit|cash|debt|asset|liabil|expense|"
                            r"depreci|amort|capital|share|equity|tax|interest|receivable|"
                            r"inventory|goodwill|lease|dividend|repurchase|segment",
                            concept, re.I
                        ):
                            if record_unmapped_concept(
                                connection, issuer_id, accession, taxonomy, concept,
                                end, value, context
                            ):
                                review_count += 1
                        continue
                    # Preserve all observations in raw storage, including older
                    # facts; the analysis window controls normalized selections only.
                    raw_id = stable_id(cik, accession, taxonomy, concept, unit,
                                       start, end, value, context)
                    raw_payload = dict(observation)
                    connection.execute(
                        """INSERT OR IGNORE INTO dcf_raw_facts
                           (raw_fact_id, issuer_id, accession, taxonomy, concept, unit,
                            value_text, numeric_value, context_id, period_start, period_end,
                            filed_date, form, fiscal_year, fiscal_period, frame,
                            dimensions_json, source_kind, source_url, source_location,
                            raw_payload_json, ingested_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}',
                                   'companyfacts', ?, ?, ?, ?)""",
                        (raw_id, issuer_id, accession, taxonomy, concept, unit, str(value),
                         float(value) if isinstance(value, (int, float)) else None,
                         json.dumps(context, sort_keys=True), start, end, filed, form,
                         fy, fp, frame,
                         f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                         f"{(accession or '').replace('-', '')}/{''}" if accession else "",
                         concept, json.dumps(raw_payload, sort_keys=True), utcnow()),
                    )
                    ingested += connection.execute("SELECT changes()").fetchone()[0]
                    if int(end[:4]) < cutoff_year:
                        continue
                    period_class = classify_period(metric, start, end)
                    if period_class == "unknown_duration":
                        continue
                    normalized_unit = canonical_unit(metric, unit)
                    normalized_value = float(value)
                    # CapEx is commonly reported as a negative cash outflow; keep
                    # the reported sign here and let the valuation adapter interpret it.
                    norm_id = stable_id(raw_id, metric, "sec-concept-map-v1", PIPELINE_VERSION)
                    connection.execute(
                        """INSERT OR IGNORE INTO dcf_normalized_facts
                           (normalized_fact_id, raw_fact_id, issuer_id, canonical_metric,
                            normalized_value, normalized_unit, period_class, fiscal_year,
                            fiscal_period, is_consolidated, transformation,
                            transformation_note, mapping_version, normalizer_version, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'identity',
                                   'SEC Company Facts observation; original sign and unit preserved.',
                                   'sec-concept-map-v1', ?, ?)""",
                        (norm_id, raw_id, issuer_id, metric, normalized_value,
                         normalized_unit, period_class, fy, fp, PIPELINE_VERSION, utcnow()),
                    )
    return ingested, review_count


def upsert_issuer(connection, issuer: dict[str, str]) -> None:
    now = utcnow()
    connection.execute(
        """INSERT INTO dcf_issuers
           (issuer_id, cik, legal_name, reporting_basis, created_at, updated_at)
           VALUES (?, ?, ?, 'US-GAAP/SEC', ?, ?)
           ON CONFLICT(issuer_id) DO UPDATE SET cik=excluded.cik,
           legal_name=excluded.legal_name, updated_at=excluded.updated_at""",
        (issuer["entity_id"], issuer["cik"], issuer["name"], now, now),
    )
    if issuer.get("ticker"):
        connection.execute(
            """INSERT OR IGNORE INTO dcf_ticker_history
               (issuer_id, ticker, valid_from, source_url)
               VALUES (?, ?, NULL, 'data/company_tickers.csv')""",
            (issuer["entity_id"], issuer["ticker"]),
        )


def ingest_filings(connection, issuer_id: str, cik: str,
                   rows: list[dict[str, Any]]) -> int:
    inserted = 0
    for row in rows:
        form = row.get("form", "")
        if form not in TRACKED_FORMS:
            continue
        accession = row.get("accessionNumber", "")
        if not accession:
            continue
        filing_date = row.get("filingDate", "")
        report_end = row.get("reportDate") or None
        document = row.get("primaryDocument") or ""
        accession_path = accession.replace("-", "")
        url = (f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
               f"{accession_path}/{document}") if document else (
               f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession_path}/")
        now = utcnow()
        connection.execute(
            """INSERT INTO dcf_filings
               (accession, issuer_id, form, filing_date, report_period_end,
                accepted_at, primary_document, filing_url, is_amendment,
                retrieval_status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'discovered', ?)
               ON CONFLICT(accession) DO UPDATE SET
                 report_period_end=COALESCE(excluded.report_period_end, dcf_filings.report_period_end),
                 primary_document=COALESCE(excluded.primary_document, dcf_filings.primary_document),
                 filing_url=excluded.filing_url""",
            (accession, issuer_id, form, filing_date, report_end,
             row.get("acceptanceDateTime"), document, url,
             int(form.endswith("/A")), now),
        )
        inserted += connection.execute("SELECT changes()").fetchone()[0]
    return inserted


def archive_issuer(session: requests.Session, issuer: dict[str, str],
                   database_path: Path = DATABASE_PATH,
                   analysis_years: int = ANALYSIS_YEARS) -> dict[str, Any]:
    cik = issuer["cik"]
    base = ARCHIVE / cik
    submissions = sec_get(session, SUBMISSIONS_URL.format(cik=cik)).json()
    filings = expand_submission_history(session, cik, submissions)
    submissions_hash = write_json(base / "submissions.json", submissions)
    companyfacts = sec_get(session, COMPANYFACTS_URL.format(cik=cik)).json()
    facts_hash = write_json(base / "companyfacts.json", companyfacts)
    with dcf_database(database_path) as connection:
        upsert_issuer(connection, issuer)
        connection.execute(
            "UPDATE dcf_issuers SET source_payload_hash=?, updated_at=? WHERE issuer_id=?",
            (submissions_hash + ":" + facts_hash, utcnow(), issuer["entity_id"]),
        )
        filing_count = ingest_filings(connection, issuer["entity_id"], cik, filings)
        facts_count, review_count = ingest_companyfacts(
            connection, issuer["entity_id"], cik, companyfacts, analysis_years
        )
        connection.execute(
            """INSERT OR REPLACE INTO dcf_filing_artifacts
               (artifact_id, accession, artifact_type, media_type, source_url,
                local_path, sha256, retrieved_at, retrieval_status)
               VALUES (?, ?, 'submissions_json', 'application/json', ?, ?, ?, ?, 'retrieved')""",
            (stable_id(cik, "submissions"), filings[0].get("accessionNumber") if filings else None,
             SUBMISSIONS_URL.format(cik=cik), str(base / "submissions.json"),
             submissions_hash, utcnow()),
        ) if filings else None
    return {
        "entity_id": issuer["entity_id"], "company": issuer["name"], "cik": cik,
        "filings_discovered": len(filings), "filings_upserted": filing_count,
        "facts_ingested": facts_count, "review_items_created": review_count,
    }


def queue_unresolved_issuer(connection, issuer: dict[str, str]) -> None:
    now = utcnow()
    connection.execute(
        """INSERT INTO dcf_issuer_resolution_queue
           (entity_id, company_name, ticker, status, reason, created_at, updated_at)
           VALUES (?, ?, ?, 'open', ?, ?, ?)
           ON CONFLICT(entity_id) DO UPDATE SET
             company_name=excluded.company_name, ticker=excluded.ticker,
             reason=excluded.reason, updated_at=excluded.updated_at""",
        (issuer["entity_id"], issuer["name"], issuer.get("ticker", ""),
         "No verified SEC CIK in the company ticker registry; issuer identity requires resolution.",
         now, now),
    )


def refresh_all(database_path: Path = DATABASE_PATH,
                analysis_years: int = ANALYSIS_YEARS) -> dict[str, Any]:
    initialize_database(database_path)
    universe = issuer_universe()
    session = sec_session()
    run_id = str(uuid.uuid4())
    started = utcnow()
    errors: list[dict[str, str]] = []
    results = []
    with dcf_database(database_path) as connection:
        connection.execute(
            """INSERT INTO dcf_refresh_runs
               (run_id, started_at, scope, status, issuers_attempted)
               VALUES (?, ?, 'all_market_atlas_companies', 'running', ?)""",
            (run_id, started, len(universe)),
        )
        for issuer in universe:
            if not issuer["cik"]:
                queue_unresolved_issuer(connection, issuer)
                continue
            try:
                result = archive_issuer(session, issuer, database_path, analysis_years)
                results.append(result)
            except Exception as exc:  # continue other issuers; record every failure
                errors.append({"entity_id": issuer["entity_id"],
                               "company": issuer["name"], "error": str(exc)})
                connection.execute(
                    """INSERT INTO dcf_quality_checks
                       (check_id, issuer_id, check_type, status, message,
                        details_json, checked_at)
                       SELECT ?, issuer_id, 'issuer_refresh', 'error', ?, ?, ?
                       FROM dcf_issuers WHERE issuer_id=?""",
                    (stable_id(run_id, issuer["entity_id"]), str(exc),
                     json.dumps({"ticker": issuer.get("ticker"), "cik": issuer["cik"]}),
                     utcnow(), issuer["entity_id"]),
                )
        totals = {
            "filings_discovered": sum(item["filings_discovered"] for item in results),
            "facts_ingested": sum(item["facts_ingested"] for item in results),
            "review_items_created": sum(item["review_items_created"] for item in results),
        }
        connection.execute(
            """UPDATE dcf_refresh_runs SET finished_at=?, status=?,
               filings_discovered=?, facts_ingested=?, review_items_created=?,
               errors_json=? WHERE run_id=?""",
            (utcnow(), "partial" if errors else "success",
             totals["filings_discovered"], totals["facts_ingested"],
             totals["review_items_created"], json.dumps(errors), run_id),
        )
    return {
        "run_id": run_id, "companies_in_registry": len(universe),
        "companies_with_sec_cik": sum(bool(row["cik"]) for row in universe),
        "companies_needing_cik_resolution": sum(not row["cik"] for row in universe),
        "companies_refreshed": len(results), "errors": errors,
        **{key: sum(item[key] for item in results) for key in
           ("filings_discovered", "facts_ingested", "review_items_created")},
        "issuer_results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh the dedicated DCF SEC financial archive.")
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    parser.add_argument("--analysis-years", type=int, default=ANALYSIS_YEARS,
                        help="Years normalized for DCF; raw facts and filing metadata remain archived.")
    args = parser.parse_args()
    result = refresh_all(args.database, args.analysis_years)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
