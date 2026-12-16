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
from decimal import Decimal
import time
import uuid
from html.parser import HTMLParser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

try:
    from .dcf_database import (
        dcf_database, initialize_database, rebuild_fact_selections, derive_quarterly_facts,
    )
except ImportError:
    from dcf_database import (
        dcf_database, initialize_database, rebuild_fact_selections, derive_quarterly_facts,
    )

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
PIPELINE_VERSION = "1.1.0"
FINANCIAL_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "20-F/A",
                   "40-F", "40-F/A", "6-K", "6-K/A", "10-KT", "10-KT/A",
                   "10-QT", "10-QT/A"}
TRACKED_FORMS = FINANCIAL_FORMS | {
    "8-K", "8-K/A", "S-1", "S-1/A", "F-1", "F-1/A",
    "10-KT", "10-KT/A", "10-QT", "10-QT/A", "NT 10-K", "NT 10-Q",
    "NT 20-F", "POS AM", "424B2", "424B3", "424B4", "424B5",
}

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
        "DepreciationAmortizationAndAccretionNet", "Depreciation"],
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
    })
    return session


def sec_get(session: requests.Session, url: str, *, attempts: int = 5) -> requests.Response:
    last_error = None
    for attempt in range(attempts):
        try:
            host_header = {"Host": "data.sec.gov"} if "data.sec.gov" in url else {}
            response = session.get(url, timeout=60, headers=host_header)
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
    unit_text = str(unit or "").casefold()
    if metric in SHARE_METRICS or unit_text.endswith(":shares") or unit_text == "shares":
        return "shares"
    if metric in PER_SHARE_METRICS or unit_text.endswith(":usd/shares"):
        return "USD/share"
    if unit_text == "usd" or unit_text.endswith(":usd"):
        return "USD"
    return unit


class InlineXbrlParser(HTMLParser):
    """Small dependency-free Inline XBRL reader for filing-level custom facts."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.contexts: dict[str, dict[str, Any]] = {}
        self.units: dict[str, str] = {}
        self.facts: list[dict[str, Any]] = []
        self._context_id = None
        self._unit_id = None
        self._context_leaf = None
        self._fact = None
        self._stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self._stack.append(tag)
        if tag.endswith(":context") or tag == "context":
            self._context_id = attrs.get("id")
            if self._context_id:
                self.contexts[self._context_id] = {"dimensions": {}}
        elif tag.endswith(":unit") or tag == "unit":
            self._unit_id = attrs.get("id")
        elif tag.endswith(":instant") or tag.endswith(":startdate") or tag.endswith(":enddate"):
            self._context_leaf = tag.split(":")[-1]
        elif tag.endswith(":explicitmember"):
            dimension = attrs.get("dimension", "")
            self._context_leaf = ("dimension", dimension)
        elif tag.endswith(":typedmember"):
            dimension = attrs.get("dimension", "typed_dimension")
            if self._context_id:
                self.contexts[self._context_id]["dimensions"][dimension] = "typed-member-present"
        elif tag.endswith(":segment") or tag.endswith(":scenario"):
            if self._context_id:
                self.contexts[self._context_id]["dimensions"]["__nonconsolidated_context__"] = "present"
        elif tag.endswith(":measure"):
            self._context_leaf = "measure"
        elif tag in {"ix:nonfraction", "ix:fraction", "ix:nonnumeric"}:
            self._fact = {
                "name": attrs.get("name", ""),
                "contextRef": attrs.get("contextref", ""),
                "unitRef": attrs.get("unitref", ""),
                "scale": attrs.get("scale", "0"),
                "sign": attrs.get("sign", ""),
                "decimals": attrs.get("decimals", ""),
                "format": attrs.get("format", ""),
                "continuedAt": attrs.get("continuedat", ""),
                "text": "",
                "fact_type": tag.split(":")[-1],
            }

    def handle_data(self, data):
        if self._fact is not None:
            self._fact["text"] += data
        elif self._unit_id and self._context_leaf == "measure":
            text = data.strip()
            if text:
                self.units[self._unit_id] = text
        elif self._context_id and self._context_leaf:
            text = data.strip()
            if text:
                context = self.contexts[self._context_id]
                if isinstance(self._context_leaf, tuple):
                    context["dimensions"][self._context_leaf[1]] = text
                else:
                    context[self._context_leaf] = text

    def handle_endtag(self, tag):
        if self._fact is not None and tag in {"ix:nonfraction", "ix:fraction", "ix:nonnumeric"}:
            raw_text = re.sub(r"\\s+", "", self._fact.pop("text", ""))
            self._fact["raw_text"] = raw_text
            if self._fact["fact_type"] == "nonfraction" and raw_text:
                try:
                    negative_parentheses = raw_text.startswith("(") and raw_text.endswith(")")
                    numeric_text = raw_text.strip("()").replace(",", "")
                    # Decimal avoids binary-float drift in scaled SEC values
                    # (e.g. 129.039 × 10^6 must remain exactly 129039000).
                    value = Decimal(numeric_text)
                    scale = int(self._fact.get("scale") or 0)
                    value *= Decimal(10) ** scale
                    if self._fact.get("sign") == "-" or negative_parentheses:
                        value = -abs(value)
                    self._fact["value"] = (
                        int(value) if value == value.to_integral_value() else float(value)
                    )
                except (ValueError, OverflowError):
                    self._fact["value"] = None
            self.facts.append(self._fact)
            self._fact = None
        if tag.endswith(":context") or tag == "context":
            self._context_id = None
            self._context_leaf = None
        elif tag.endswith(":unit") or tag == "unit":
            self._unit_id = None
            self._context_leaf = None
        elif tag.endswith(":instant") or tag.endswith(":startdate") or tag.endswith(":enddate") or tag.endswith(":measure") or tag.endswith(":explicitmember"):
            self._context_leaf = None
        if self._stack:
            self._stack.pop()


def parse_inline_xbrl(document: str) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, str]]:
    parser = InlineXbrlParser()
    parser.feed(document)
    return parser.facts, parser.contexts, parser.units


def custom_metric_candidate(concept: str) -> str | None:
    """Conservative exact-pattern mapping for common issuer extension names."""
    token = re.sub(r"[^a-z]", "", concept.split(":")[-1].casefold())
    patterns = {
        "operating_income": (r"operating(income|profit|loss)", r"income(loss)?fromoperations", r"operatingprofitloss"),
        "revenue": (r"(total)?revenue", r"netsales", r"salesrevenue"),
        "net_income": (r"net(income|profit|loss)", r"profitloss"),
        "depreciation_and_amortization": (r"depreciation.*amortization(?:andother)?", r"amortization.*depreciation(?:andother)?", r"depreciation.*amortisation(?:andother)?", r"amortisation.*depreciation(?:andother)?"),
        "operating_cash_flow": (r"netcash.*operatingactivities", r"cashflowfromoperations"),
        "capital_expenditures": (r"(capitalexpenditure|capex)", r"paymentstoacquire.*(property|equipment)", r"purchaseofpropertyplantandequipment"),
        "cash_and_equivalents": (r"cashandcashequivalents", r"cashandequivalents"),
        "pretax_income": (r"(income|earnings)before(income)?tax",),
        "income_tax_expense": (r"incometax(expense|benefit)",),
        "interest_expense": (r"interestexpense",),
        "total_assets": (r"totalassets",),
        "current_assets": (r"currentassets",),
        "current_liabilities": (r"currentliabilities",),
        "long_term_debt_noncurrent": (r"(longtermdebt|longtermborrowings)(noncurrent)?",),
        "stockholders_equity": (r"(stockholders|shareholders)equity",),
    }
    matches = [metric for metric, regexes in patterns.items()
               if any(re.fullmatch(pattern, token) for pattern in regexes)]
    return matches[0] if len(matches) == 1 else None


def ingest_inline_filing(connection, issuer_id: str, accession: str, filing_url: str,
                         facts: list[dict[str, Any]], contexts: dict[str, Any],
                         units: dict[str, str], filing_date: str, form: str) -> tuple[int, int]:
    ingested = 0
    review_count = 0
    for fact in facts:
        name = fact.get("name", "")
        if not name or fact.get("value") is None:
            continue
        taxonomy, _, concept = name.partition(":")
        metric = TAG_TO_METRIC.get(concept) if taxonomy == "us-gaap" else custom_metric_candidate(name)
        context = contexts.get(fact.get("contextRef"), {})
        end = context.get("enddate") or context.get("instant")
        start = context.get("startdate")
        if not end:
            continue
        unit = units.get(fact.get("unitRef"), "pure")
        dims = context.get("dimensions", {})
        consolidated = not bool(dims)
        raw_id = stable_id(issuer_id, accession, name, fact.get("contextRef"),
                           start, end, fact["value"], unit)
        connection.execute(
            """INSERT OR IGNORE INTO dcf_raw_facts
               (raw_fact_id, issuer_id, accession, taxonomy, concept, unit, value_text,
                numeric_value, context_id, period_start, period_end, filed_date, form,
                fiscal_year, fiscal_period, frame, dimensions_json, source_kind,
                source_url, source_location, raw_payload_json, ingested_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'inline_xbrl',
                       ?, ?, ?, ?)""",
            (raw_id, issuer_id, accession, taxonomy, concept, unit, str(fact["value"]),
             float(fact["value"]), fact.get("contextRef"), start, end, filing_date,
             form, end[:4], "", "", json.dumps(dims, sort_keys=True), filing_url,
             f"Inline XBRL fact {name} context={fact.get('contextRef')}",
             json.dumps(fact, sort_keys=True), utcnow()),
        )
        ingested += connection.execute("SELECT changes()").fetchone()[0]
        if metric is not None and taxonomy != "us-gaap":
            connection.execute(
                """INSERT OR IGNORE INTO dcf_metric_concepts
                   (canonical_metric, taxonomy, concept, issuer_id, unit_family,
                    priority, mapping_version, mapping_notes)
                   VALUES (?, ?, ?, ?, ?, 20, 'sec-concept-map-v1',
                           'Conservative exact-pattern match from Inline XBRL concept name.')""",
                (metric, taxonomy, concept, issuer_id,
                 "shares" if metric in SHARE_METRICS else "currency"),
            )
        if metric is None:
            if re.search(r"revenue|sales|income|profit|cash|debt|asset|liabil|expense|"
                         r"depreci|amort|capital|share|equity|tax|interest", concept, re.I):
                review_id = stable_id(issuer_id, accession, "unmapped_inline", taxonomy, concept, end)
                now = utcnow()
                connection.execute(
                    """INSERT OR IGNORE INTO dcf_review_queue
                       (review_id, issuer_id, accession, review_type, taxonomy, concept,
                        period_end, candidate_value, status, priority, reason,
                        evidence_json, created_at, updated_at)
                       VALUES (?, ?, ?, 'unmapped_inline_concept', ?, ?, ?, ?,
                               'open', 40, 'Inline XBRL financial extension needs concept mapping.',
                               ?, ?, ?)""",
                    (review_id, issuer_id, accession, taxonomy, concept, end,
                     str(fact["value"]), json.dumps({"context": context, "unit": unit}),
                     now, now),
                )
                review_count += connection.execute("SELECT changes()").fetchone()[0]
            continue
        if not consolidated:
            # Preserve segment observations, but don't feed them into consolidated DCF metrics.
            continue
        period_class = classify_period(metric, start, end)
        if period_class == "unknown_duration":
            continue
        normalized_unit = canonical_unit(metric, unit)
        if metric not in SHARE_METRICS | PER_SHARE_METRICS and normalized_unit != "USD":
            queue_fact_review(
                connection, issuer_id, accession, "unsupported_currency_unit",
                taxonomy, concept, end, fact["value"],
                "Fact is preserved in its reported currency; current DCF engine requires USD and does not silently convert FX.",
                {"reported_unit": unit, "context": context},
            )
        normalized_id = stable_id(raw_id, metric, "sec-concept-map-v1", PIPELINE_VERSION)
        connection.execute(
            """INSERT OR IGNORE INTO dcf_normalized_facts
               (normalized_fact_id, raw_fact_id, issuer_id, canonical_metric,
                normalized_value, normalized_unit, period_class, fiscal_year,
                fiscal_period, is_consolidated, transformation, transformation_note,
                mapping_version, normalizer_version, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'identity',
                       'Filing-level Inline XBRL; consolidated context; source fact retained.',
                       'sec-concept-map-v1', ?, ?)""",
            (normalized_id, raw_id, issuer_id, metric, float(fact["value"]),
             normalized_unit, period_class, end[:4], "", PIPELINE_VERSION, utcnow()),
        )
    return ingested, review_count


def download_primary_filing(session: requests.Session, issuer_id: str, cik: str,
                            filing: dict[str, Any], archive_root: Path = ARCHIVE,
                            analysis_years: int = ANALYSIS_YEARS) -> dict[str, Any] | None:
    form = filing.get("form", "")
    if form not in FINANCIAL_FORMS:
        return None
    filing_year = int((filing.get("filingDate") or "0000")[:4] or 0)
    if filing_year < datetime.now(timezone.utc).year - analysis_years:
        return None
    document = filing.get("primaryDocument")
    accession = filing.get("accessionNumber")
    if not document or not accession:
        return None
    cik_path = str(int(cik))
    accession_path = accession.replace("-", "")
    url = ARCHIVES_URL.format(cik=cik_path, accession=accession_path, document=document)
    target = archive_root / cik / accession / document
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size:
        # Filing accessions are immutable; reuse the checksummed local artifact.
        payload_bytes = target.read_bytes()
        content_type = "application/pdf" if document.casefold().endswith(".pdf") else "text/html"
    else:
        response = sec_get(session, url)
        payload_bytes = response.content
        content_type = response.headers.get("Content-Type", "")
        target.write_bytes(payload_bytes)
    digest = hashlib.sha256(payload_bytes).hexdigest()
    is_html = document.casefold().endswith((".htm", ".html")) or "html" in content_type.casefold()
    payload_text = payload_bytes.decode("utf-8", errors="replace") if is_html else ""
    facts, contexts, units = parse_inline_xbrl(payload_text) if is_html else ([], {}, {})
    return {
        "accession": accession, "url": url, "path": str(target), "sha256": digest,
        "media_type": content_type or ("text/html" if is_html else "application/octet-stream"),
        "facts": facts, "contexts": contexts, "units": units,
        "filing_date": filing.get("filingDate", ""), "form": form,
    }


def queue_fact_review(connection, issuer_id: str, accession: str | None,
                      review_type: str, taxonomy: str, concept: str,
                      period_end: str, value: Any, reason: str,
                      evidence: dict[str, Any] | None = None) -> bool:
    now = utcnow()
    review_id = stable_id(issuer_id, accession, review_type, taxonomy, concept, period_end)
    connection.execute(
        """INSERT OR IGNORE INTO dcf_review_queue
           (review_id, issuer_id, accession, review_type, taxonomy, concept,
            period_end, candidate_value, status, priority, reason, evidence_json,
            created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', 35, ?, ?, ?, ?)""",
        (review_id, issuer_id, accession, review_type, taxonomy, concept,
         period_end, str(value), reason, json.dumps(evidence or {}, sort_keys=True),
         now, now),
    )
    return connection.execute("SELECT changes()").fetchone()[0] > 0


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
    financial_name_pattern = re.compile(
        r"revenue|sales|income|profit|cash|debt|asset|liabil|expense|depreci|amort|"
        r"capital|share|equity|tax|interest|receivable|inventory|goodwill|lease|"
        r"dividend|repurchase|segment|research|development|costof",
        re.I,
    )
    for taxonomy, concepts in namespaces.items():
        for concept, detail in concepts.items():
            metric = TAG_TO_METRIC.get(concept) or custom_metric_candidate(concept)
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
                    # Preserve every non-DEI company-fact observation first,
                    # including unmapped concepts and facts outside the DCF window.
                    if taxonomy == "dei":
                        continue
                    # Company Facts can reference accessions outside TRACKED_FORMS.
                    # Create a minimal catalog row so raw-fact and review-queue foreign
                    # keys remain valid without discarding the original accession.
                    if accession:
                        accession_url = (
                            f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                            f"{accession.replace('-', '')}/"
                        )
                        connection.execute(
                            """INSERT OR IGNORE INTO dcf_filings
                               (accession, issuer_id, form, filing_date, report_period_end,
                                filing_url, is_amendment, retrieval_status, created_at)
                               VALUES (?, ?, ?, ?, ?, ?, ?, 'metadata_only', ?)""",
                            (accession, issuer_id, form or "OTHER",
                             filed or end, end, accession_url,
                             int(str(form).endswith("/A")), utcnow()),
                        )
                    raw_id = stable_id(cik, accession, taxonomy, concept, unit,
                                       start, end, value, context)
                    try:
                        numeric_value = float(value)
                    except (TypeError, ValueError):
                        numeric_value = None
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
                         numeric_value, json.dumps(context, sort_keys=True), start, end,
                         filed, form, fy, fp, frame,
                         f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                         f"{(accession or '').replace('-', '')}/" if accession else "",
                         concept, json.dumps(dict(observation), sort_keys=True), utcnow()),
                    )
                    ingested += connection.execute("SELECT changes()").fetchone()[0]

                    if metric is None:
                        if financial_name_pattern.search(concept):
                            if record_unmapped_concept(
                                connection, issuer_id, accession, taxonomy, concept,
                                end, value, context
                            ):
                                review_count += 1
                        continue

                    if taxonomy != "us-gaap":
                        connection.execute(
                            """INSERT OR IGNORE INTO dcf_metric_concepts
                               (canonical_metric, taxonomy, concept, issuer_id, unit_family,
                                priority, mapping_version, mapping_notes)
                               VALUES (?, ?, ?, ?, ?, 20, 'sec-concept-map-v1',
                                       'Conservative candidate mapping from standardized non-US-GAAP taxonomy.')""",
                            (metric, taxonomy, concept, issuer_id,
                             "shares" if metric in SHARE_METRICS else
                             "currency_per_share" if metric in PER_SHARE_METRICS else "currency"),
                        )
                    if int(end[:4]) < cutoff_year:
                        continue
                    period_class = classify_period(metric, start, end)
                    if period_class == "unknown_duration":
                        continue
                    normalized_unit = canonical_unit(metric, unit)
                    if metric not in SHARE_METRICS | PER_SHARE_METRICS and normalized_unit != "USD":
                        if queue_fact_review(
                            connection, issuer_id, accession, "unsupported_currency_unit",
                            taxonomy, concept, end, value,
                            "Fact is preserved in its reported currency; current DCF engine requires USD and does not silently convert FX.",
                            {"reported_unit": unit, "form": form, "filed": filed},
                        ):
                            review_count += 1
                    try:
                        normalized_value = float(value)
                    except (TypeError, ValueError):
                        continue
                    norm_id = stable_id(raw_id, metric, "sec-concept-map-v1", PIPELINE_VERSION)
                    connection.execute(
                        """INSERT OR IGNORE INTO dcf_normalized_facts
                           (normalized_fact_id, raw_fact_id, issuer_id, canonical_metric,
                            normalized_value, normalized_unit, period_class, fiscal_year,
                            fiscal_period, is_consolidated, transformation,
                            transformation_note, mapping_version, normalizer_version, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 'identity',
                                   ?, 'sec-concept-map-v1', ?, ?)""",
                        (norm_id, raw_id, issuer_id, metric, normalized_value,
                         normalized_unit, period_class, end[:4], fp,
                         ("Depreciation-only proxy; intangible amortization may be separately reported and is not included."
                          if taxonomy == "us-gaap" and concept == "Depreciation"
                          else "SEC Company Facts observation; original sign and unit preserved."),
                         PIPELINE_VERSION, utcnow()),
                    )
    return ingested, review_count



def rebuild_normalizations_from_archive(database_path: Path = DATABASE_PATH,
                                        analysis_years: int = ANALYSIS_YEARS) -> dict[str, int]:
    """Apply current concept mappings to already archived raw facts without SEC requests."""
    cutoff_year = datetime.now(timezone.utc).year - analysis_years
    inserted = 0
    issuers = 0
    with dcf_database(database_path) as connection:
        issuer_ids = [row["issuer_id"] for row in connection.execute(
            "SELECT issuer_id FROM dcf_issuers ORDER BY issuer_id"
        ).fetchall()]
        for issuer_id in issuer_ids:
            issuers += 1
            rows = connection.execute(
                """SELECT r.* FROM dcf_raw_facts r
                   WHERE r.issuer_id=? AND r.taxonomy <> 'dei'
                     AND NOT EXISTS (
                       SELECT 1 FROM dcf_normalized_facts n
                       WHERE n.raw_fact_id=r.raw_fact_id
                     )""",
                (issuer_id,),
            ).fetchall()
            for row in rows:
                metric = (TAG_TO_METRIC.get(row["concept"])
                          if row["taxonomy"] == "us-gaap" else None)
                metric = metric or custom_metric_candidate(
                    f'{row["taxonomy"]}:{row["concept"]}'
                )
                if metric is None or not row["period_end"]:
                    continue
                if int(str(row["period_end"])[:4]) < cutoff_year:
                    continue
                period_class = classify_period(
                    metric, row["period_start"], row["period_end"]
                )
                if period_class == "unknown_duration":
                    continue
                normalized_unit = canonical_unit(metric, row["unit"])
                if metric not in SHARE_METRICS | PER_SHARE_METRICS and normalized_unit != "USD":
                    continue
                try:
                    value = float(row["numeric_value"])
                except (TypeError, ValueError):
                    continue
                dimensions = json.loads(row["dimensions_json"] or "{}")
                norm_id = stable_id(
                    row["raw_fact_id"], metric, "sec-concept-map-v1", PIPELINE_VERSION
                )
                connection.execute(
                    """INSERT OR IGNORE INTO dcf_normalized_facts
                       (normalized_fact_id, raw_fact_id, issuer_id, canonical_metric,
                        normalized_value, normalized_unit, period_class, fiscal_year,
                        fiscal_period, is_consolidated, transformation,
                        transformation_note, mapping_version, normalizer_version, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'identity',
                               ?, 'sec-concept-map-v1', ?, ?)""",
                    (norm_id, row["raw_fact_id"], issuer_id, metric, value,
                     normalized_unit, period_class, str(row["period_end"])[:4],
                     row["fiscal_period"] or "", int(not dimensions),
                     ("Depreciation-only proxy; intangible amortization may be separately reported and is not included."
                      if row["taxonomy"] == "us-gaap" and row["concept"] == "Depreciation"
                      else "Backfilled from preserved SEC raw fact using updated concept mapping."),
                     PIPELINE_VERSION, utcnow()),
                )
                inserted += connection.execute("SELECT changes()").fetchone()[0]

            # Alphabet reports depreciation and intangible amortization separately.
            # Combine only facts from the same filing, context, duration, unit and
            # consolidated dimension set; never mix periods or segment observations.
            component_pairs = connection.execute(
                """SELECT d.raw_fact_id AS depreciation_id,
                          d.numeric_value AS depreciation_value,
                          a.numeric_value AS amortization_value,
                          d.period_end, d.period_start, d.unit, d.accession
                   FROM dcf_raw_facts d
                   JOIN dcf_raw_facts a
                     ON a.issuer_id=d.issuer_id
                    AND a.accession=d.accession
                    -- Context IDs are filing-local labels, not semantic identity.
                    -- Equivalent consolidated contexts can have different IDs.
                    AND a.period_start IS d.period_start
                    AND a.period_end=d.period_end
                    AND a.unit=d.unit
                    AND a.dimensions_json=d.dimensions_json
                   WHERE d.issuer_id=?
                     AND d.taxonomy='us-gaap' AND d.concept='Depreciation'
                     AND a.taxonomy='us-gaap'
                     AND a.concept='AmortizationOfIntangibleAssets'
                     AND d.accession IS NOT NULL AND d.unit='USD'
                     AND d.dimensions_json='{}'
                     AND d.numeric_value IS NOT NULL
                     AND a.numeric_value IS NOT NULL""",
                (issuer_id,),
            ).fetchall()
            for pair in component_pairs:
                normalized_id = stable_id(
                    pair["depreciation_id"], "depreciation_and_amortization",
                    "sec-concept-map-v1", PIPELINE_VERSION
                )
                combined_value = float(pair["depreciation_value"]) + float(pair["amortization_value"])
                connection.execute(
                    """UPDATE dcf_normalized_facts
                       SET normalized_value=?, transformation='sum_components',
                           transformation_note=?, normalizer_version=?
                       WHERE raw_fact_id=? AND canonical_metric='depreciation_and_amortization'
                         AND mapping_version='sec-concept-map-v1'""",
                    (combined_value,
                     "Combined depreciation and intangible amortization from the same SEC filing, XBRL context, period and consolidated scope.",
                     PIPELINE_VERSION, pair["depreciation_id"]),
                )
                if connection.execute("SELECT changes()").fetchone()[0] == 0:
                    period_class = classify_period(
                        "depreciation_and_amortization",
                        pair["period_start"], pair["period_end"]
                    )
                    if period_class != "unknown_duration":
                        connection.execute(
                            """INSERT OR IGNORE INTO dcf_normalized_facts
                               (normalized_fact_id, raw_fact_id, issuer_id, canonical_metric,
                                normalized_value, normalized_unit, period_class, fiscal_year,
                                fiscal_period, is_consolidated, transformation,
                                transformation_note, mapping_version, normalizer_version, created_at)
                               VALUES (?, ?, ?, 'depreciation_and_amortization', ?, 'USD',
                                       ?, ?, 'FY', 1, 'sum_components', ?,
                                       'sec-concept-map-v1', ?, ?)""",
                            (normalized_id, pair["depreciation_id"], issuer_id,
                             combined_value, period_class, str(pair["period_end"])[:4],
                             "Combined depreciation and intangible amortization from the same SEC filing, XBRL context, period and consolidated scope.",
                             PIPELINE_VERSION, utcnow()),
                        )
                        inserted += connection.execute("SELECT changes()").fetchone()[0]
    return {"issuers_processed": issuers, "normalized_facts_added": inserted}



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
        ticker_exists = connection.execute(
            "SELECT 1 FROM dcf_ticker_history WHERE issuer_id=? AND ticker=? LIMIT 1",
            (issuer["entity_id"], issuer["ticker"]),
        ).fetchone()
        if not ticker_exists:
            connection.execute(
                """INSERT INTO dcf_ticker_history
                   (issuer_id, ticker, valid_from, source_url)
                   VALUES (?, ?, ?, 'data/company_tickers.csv')""",
                (issuer["entity_id"], issuer["ticker"], now[:10]),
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
    with dcf_database(database_path) as connection:
        upsert_issuer(connection, issuer)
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
        connection.execute(
            """INSERT OR REPLACE INTO dcf_issuer_artifacts
               (artifact_id, issuer_id, artifact_type, media_type, source_url,
                local_path, sha256, retrieved_at, retrieval_status)
               VALUES (?, ?, 'submissions_json', 'application/json', ?, ?, ?, ?, 'retrieved')""",
            (stable_id(cik, "submissions"), issuer["entity_id"],
             SUBMISSIONS_URL.format(cik=cik), str(base / "submissions.json"),
             submissions_hash, utcnow()),
        )
        connection.execute(
            """INSERT OR REPLACE INTO dcf_issuer_artifacts
               (artifact_id, issuer_id, artifact_type, media_type, source_url,
                local_path, sha256, retrieved_at, retrieval_status)
               VALUES (?, ?, 'companyfacts_json', 'application/json', ?, ?, ?, ?, 'retrieved')""",
            (stable_id(cik, "companyfacts"), issuer["entity_id"],
             COMPANYFACTS_URL.format(cik=cik), str(base / "companyfacts.json"),
             facts_hash, utcnow()),
        )
        # Seed the versioned standard concept dictionary once per metric/concept.
        for metric, concepts in CONCEPTS.items():
            for priority, concept in enumerate(concepts, start=1):
                exists = connection.execute(
                    """SELECT 1 FROM dcf_metric_concepts
                       WHERE canonical_metric=? AND taxonomy='us-gaap'
                         AND concept=? AND issuer_id IS NULL
                         AND mapping_version='sec-concept-map-v1' LIMIT 1""",
                    (metric, concept),
                ).fetchone()
                if not exists:
                    connection.execute(
                        """INSERT INTO dcf_metric_concepts
                           (canonical_metric, taxonomy, concept, issuer_id, unit_family,
                            priority, mapping_version, mapping_notes)
                           VALUES (?, 'us-gaap', ?, NULL, ?, ?, 'sec-concept-map-v1',
                                   'Standard US-GAAP concept mapping.')""",
                        (metric, concept,
                         "shares" if metric in SHARE_METRICS else
                         "currency_per_share" if metric in PER_SHARE_METRICS else "currency",
                         priority),
                    )
        filing_count = ingest_filings(connection, issuer["entity_id"], cik, filings)
        facts_count, review_count = ingest_companyfacts(
            connection, issuer["entity_id"], cik, companyfacts, analysis_years
        )
        inline_count = 0
        inline_review_count = 0
        documents_retrieved = 0
        cutoff_year = datetime.now(timezone.utc).year - analysis_years
        for filing in filings:
            if filing.get("form") not in FINANCIAL_FORMS:
                continue
            if int((filing.get("filingDate") or "0000")[:4] or 0) < cutoff_year:
                continue
            try:
                archived = download_primary_filing(
                    session, issuer["entity_id"], cik, filing, analysis_years=analysis_years
                )
                if not archived:
                    continue
                inline_facts, inline_reviews = ingest_inline_filing(
                    connection, issuer["entity_id"], archived["accession"],
                    archived["url"], archived["facts"], archived["contexts"],
                    archived["units"], archived["filing_date"], archived["form"],
                )
                inline_count += inline_facts
                inline_review_count += inline_reviews
                documents_retrieved += 1
                connection.execute(
                    """INSERT OR REPLACE INTO dcf_filing_artifacts
                       (artifact_id, accession, artifact_type, media_type, source_url,
                        local_path, sha256, retrieved_at, retrieval_status)
                       VALUES (?, ?, 'primary_filing', ?, ?, ?, ?, ?, 'retrieved')""",
                    (stable_id(archived["accession"], "primary_filing"),
                     archived["accession"], archived["media_type"], archived["url"], archived["path"],
                     archived["sha256"], utcnow()),
                )
                connection.execute(
                    "UPDATE dcf_filings SET retrieval_status='retrieved', retrieved_at=?, source_payload_hash=? WHERE accession=?",
                    (utcnow(), archived["sha256"], archived["accession"]),
                )
            except Exception as filing_error:
                connection.execute(
                    "UPDATE dcf_filings SET retrieval_status=? WHERE accession=?",
                    ("error: " + str(filing_error)[:500], filing.get("accessionNumber")),
                )
        facts_count += inline_count
        review_count += inline_review_count
    selected_count = rebuild_fact_selections(database_path, issuer["entity_id"])
    derived_quarters = derive_quarterly_facts(database_path, issuer["entity_id"])
    return {
        "entity_id": issuer["entity_id"], "company": issuer["name"], "cik": cik,
        "filings_discovered": len(filings), "filings_upserted": filing_count,
        "selected_fact_periods": selected_count,
        "derived_quarters": derived_quarters,
        "filing_documents_retrieved": documents_retrieved,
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
             status='open', candidate_cik=NULL, evidence_json='{}',
             reason=excluded.reason, updated_at=excluded.updated_at""",
        (issuer["entity_id"], issuer["name"], issuer.get("ticker", ""),
         "No verified SEC CIK in the company ticker registry; issuer identity requires resolution.",
         now, now),
    )


def resolve_missing_ciks(session: requests.Session, universe: list[dict[str, str]],
                        database_path: Path) -> list[dict[str, str]]:
    """Try SEC's official ticker directory before placing companies in manual review."""
    unresolved = [item for item in universe if not item.get("cik")]
    if not unresolved:
        return universe
    try:
        payload = sec_get(session, "https://www.sec.gov/files/company_tickers.json").json()
    except Exception:
        with dcf_database(database_path) as connection:
            for issuer in unresolved:
                queue_unresolved_issuer(connection, issuer)
        return universe
    by_ticker = {}
    by_name = {}
    for item in payload.values():
        ticker = str(item.get("ticker", "")).strip().upper()
        title = re.sub(r"[^a-z0-9]", "", str(item.get("title", "")).casefold())
        cik = str(item.get("cik_str", "")).zfill(10)
        if ticker:
            by_ticker[ticker] = (cik, item.get("title", ""))
        if title:
            by_name[title] = (cik, item.get("title", ""))
    now = utcnow()
    with dcf_database(database_path) as connection:
        for issuer in unresolved:
            ticker = str(issuer.get("ticker") or "").upper()
            name_key = re.sub(r"[^a-z0-9]", "", issuer["name"].casefold())
            match = by_ticker.get(ticker) if ticker else None
            match = match or by_name.get(name_key)
            if match:
                cik, sec_name = match
                issuer["cik"] = cik
                connection.execute(
                    """INSERT INTO dcf_issuer_resolution_queue
                       (entity_id, company_name, ticker, status, reason, candidate_cik,
                        evidence_json, created_at, updated_at)
                       VALUES (?, ?, ?, 'resolved', 'Matched against SEC official ticker directory.',
                               ?, ?, ?, ?)
                       ON CONFLICT(entity_id) DO UPDATE SET status='resolved',
                         candidate_cik=excluded.candidate_cik, evidence_json=excluded.evidence_json,
                         reason=excluded.reason, updated_at=excluded.updated_at""",
                    (issuer["entity_id"], issuer["name"], ticker, cik,
                     json.dumps({"sec_title": sec_name, "match": "ticker" if ticker and by_ticker.get(ticker) == match else "legal_name"}),
                     now, now),
                )
            else:
                queue_unresolved_issuer(connection, issuer)
    return universe


def refresh_all(database_path: Path = DATABASE_PATH,
                analysis_years: int = ANALYSIS_YEARS) -> dict[str, Any]:
    initialize_database(database_path)
    universe = issuer_universe()
    session = sec_session()
    universe = resolve_missing_ciks(session, universe, database_path)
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
            with dcf_database(database_path) as connection:
                queue_unresolved_issuer(connection, issuer)
            continue
        try:
            result = archive_issuer(session, issuer, database_path, analysis_years)
            results.append(result)
        except Exception as exc:  # continue other issuers; record every failure
            errors.append({"entity_id": issuer["entity_id"],
                           "company": issuer["name"], "error": str(exc)})
            with dcf_database(database_path) as connection:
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
        "selected_fact_periods": sum(item["selected_fact_periods"] for item in results),
        "derived_quarters": sum(item["derived_quarters"] for item in results),
        "filing_documents_retrieved": sum(item["filing_documents_retrieved"] for item in results),
    }
    with dcf_database(database_path) as connection:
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
           ("filings_discovered", "facts_ingested", "review_items_created",
            "selected_fact_periods", "derived_quarters", "filing_documents_retrieved")},
        "issuer_results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Refresh the dedicated DCF SEC financial archive.")
    parser.add_argument("--database", type=Path, default=DATABASE_PATH)
    parser.add_argument("--analysis-years", type=int, default=ANALYSIS_YEARS,
                        help="Years normalized for DCF; raw facts and filing metadata remain archived.")
    parser.add_argument("--rebuild-selections-only", action="store_true",
                        help="Rebuild current fiscal-year selections from the local archive without SEC network requests.")
    parser.add_argument("--rebuild-normalizations-only", action="store_true",
                        help="Apply updated concept mappings to archived raw facts without SEC network requests.")
    args = parser.parse_args()
    if args.rebuild_normalizations_only:
        initialize_database(args.database)
        print(json.dumps(rebuild_normalizations_from_archive(args.database, args.analysis_years), indent=2))
        return
    if args.rebuild_selections_only:
        initialize_database(args.database)
        with dcf_database(args.database) as connection:
            issuer_ids = [row["issuer_id"] for row in connection.execute(
                "SELECT issuer_id FROM dcf_issuers ORDER BY issuer_id"
            ).fetchall()]
        result = {"issuers_processed": 0, "selected_fact_periods": 0,
                  "derived_quarters": 0, "errors": []}
        for issuer_id in issuer_ids:
            try:
                result["selected_fact_periods"] += rebuild_fact_selections(
                    args.database, issuer_id, rule_version="selection-v2"
                )
                result["derived_quarters"] += derive_quarterly_facts(
                    args.database, issuer_id
                )
                result["issuers_processed"] += 1
            except Exception as exc:
                result["errors"].append({"issuer_id": issuer_id, "error": str(exc)})
        print(json.dumps(result, indent=2))
        return
    result = refresh_all(args.database, args.analysis_years)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
