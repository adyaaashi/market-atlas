"""Observable source, financial, relationship, and company-profile coverage metrics."""
from collections import defaultdict
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

try:
    from .relationship_taxonomy import audit_relationship_types
except ImportError:
    from relationship_taxonomy import audit_relationship_types

CORE_FINANCIAL_METRICS = {
    "revenue", "net_income", "total_assets",
    "cash_and_equivalents", "operating_income", "research_and_development",
}
BOOL_TRUE = {"true", "1", "yes"}


def _date(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        try:
            dt = parsedate_to_datetime(str(value))
        except (TypeError, ValueError, OverflowError):
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _split(value, separator="|"):
    return [x.strip() for x in (value or "").split(separator) if x.strip()]


def _truthy(value):
    return str(value or "").strip().casefold() in BOOL_TRUE


def _coverage_assessment(company, now):
    """Score evidence coverage, never the company's business quality or prospects."""
    accepted = company["accepted_documents"]
    reviewed = company["review_documents"]
    weighted_documents = accepted + 0.35 * reviewed
    document_score = min(100.0, weighted_documents / 8 * 100)
    domain_score = min(100.0, company["accepted_independent_source_domains"] / 3 * 100)
    latest = _date(company["latest_accepted_publication"])
    age_days = max(0, (now - latest).days) if latest else None
    freshness_score = (
        100.0 if age_days is not None and age_days <= 30 else
        75.0 if age_days is not None and age_days <= 90 else
        45.0 if age_days is not None and age_days <= 180 else
        20.0 if age_days is not None and age_days <= 365 else 0.0
    )
    financial_score = min(100.0, len(company["financial_metrics"]) /
                          len(CORE_FINANCIAL_METRICS) * 100)
    relationship_score = min(100.0, company["evidence_backed_relationships"] / 3 * 100)
    components = {
        "document_depth": round(document_score, 1),
        "source_diversity": round(domain_score, 1),
        "freshness": round(freshness_score, 1),
        "financial_breadth": round(financial_score, 1),
        "documented_relationships": round(relationship_score, 1),
    }
    score = round(
        document_score * 0.25 + domain_score * 0.20 +
        freshness_score * 0.15 + financial_score * 0.20 +
        relationship_score * 0.20
    )
    gaps = []
    if weighted_documents < 8:
        gaps.append(f"Source depth: {accepted} accepted and {reviewed} review-only documents; target is 8 accepted-equivalent documents.")
    if company["accepted_independent_source_domains"] < 3:
        gaps.append(f"Independent source diversity: {company['accepted_independent_source_domains']} accepted independent publisher domains; target is 3.")
    if age_days is None or age_days > 90:
        gaps.append("Freshness: no accepted source document within the last 90 days.")
    missing_metrics = sorted(CORE_FINANCIAL_METRICS - set(company["financial_metrics"]))
    if missing_metrics:
        gaps.append("Financial breadth: missing " + ", ".join(missing_metrics) + ".")
    if company["evidence_backed_relationships"] < 3:
        gaps.append(f"Relationship evidence: {company['evidence_backed_relationships']} documented company relationships with linked evidence; target is 3.")
    tier = "Strong coverage" if score >= 75 else "Developing coverage" if score >= 45 else "Limited coverage" if score > 0 else "No coverage"
    return score, tier, components, gaps, age_days


def build_data_quality_report(
    documents, entities, source_states=None, collection_runs=None,
    financial_facts=None, now=None, relationships=None,
    relationship_candidates=None, relationship_evidence=None,
):
    now = now or datetime.now(timezone.utc)
    companies = {
        e["entity_id"]: e for e in entities
        if e.get("entity_type") == "Company" and e.get("entity_id")
    }
    status_counts = defaultdict(int)
    coverage_scope_counts = defaultdict(int)
    unassigned_context_document_count = 0
    freshness = {"0-7 days": 0, "8-30 days": 0, "31-90 days": 0,
                 "90+ days": 0, "date unavailable": 0}
    sources = defaultdict(lambda: {
        "source_id": "", "source_name": "", "documents": 0,
        "accepted": 0, "needs_review": 0, "domains": set(),
        "latest_publication": "",
    })
    company_stats = {
        entity_id: {
            "entity_id": entity_id, "company": entity.get("name", ""),
            "documents": 0, "accepted_documents": 0, "review_documents": 0,
            "source_domains": set(), "accepted_domain_set": set(), "accepted_independent_domain_set": set(),
            "latest_publication": "", "latest_accepted_publication": "",
            "financial_metrics": set(), "evidence_backed_relationships": 0,
        }
        for entity_id, entity in companies.items()
    }
    for doc in documents or []:
        status = (doc.get("filter_status") or "unknown").casefold()
        status_counts[status] += 1
        scope = (doc.get("coverage_scope") or "company").casefold()
        coverage_scope_counts[scope] += 1
        if scope == "market_context" and not _split(doc.get("entity_ids", "")):
            unassigned_context_document_count += 1
        source_id = doc.get("source_id", "")
        item = sources[source_id]
        item["source_id"] = source_id
        item["source_name"] = doc.get("source_name", "")
        item["documents"] += 1
        if status == "accepted":
            item["accepted"] += 1
        elif status == "needs_review":
            item["needs_review"] += 1
        domain = doc.get("domain", "")
        if not domain:
            try:
                domain = urlsplit(doc.get("url", "")).hostname or ""
            except ValueError:
                domain = ""
        domain = domain.lower().removeprefix("www.") if domain else ""
        if domain:
            item["domains"].add(domain)
        published = _date(doc.get("published"))
        if published:
            age = max(0, (now - published).days)
            bucket = "0-7 days" if age <= 7 else "8-30 days" if age <= 30 else "31-90 days" if age <= 90 else "90+ days"
            freshness[bucket] += 1
            pub = published.date().isoformat()
            if pub > item["latest_publication"]:
                item["latest_publication"] = pub
        else:
            freshness["date unavailable"] += 1
        for entity_id in _split(doc.get("entity_ids", "")):
            if entity_id not in company_stats:
                continue
            company = company_stats[entity_id]
            company["documents"] += 1
            if status == "accepted":
                company["accepted_documents"] += 1
                if domain:
                    company["accepted_domain_set"].add(domain)
                    source_type = str(doc.get("source_type", "")).casefold()
                    if source_type in {"independent_publisher", "news_aggregator", "news", "independent_discovery"}:
                        company["accepted_independent_domain_set"].add(domain)
                if published:
                    pub = published.date().isoformat()
                    if pub > company["latest_accepted_publication"]:
                        company["latest_accepted_publication"] = pub
            elif status == "needs_review":
                company["review_documents"] += 1
            if domain:
                company["source_domains"].add(domain)
            if published:
                pub = published.date().isoformat()
                if pub > company["latest_publication"]:
                    company["latest_publication"] = pub

    facts = financial_facts or []
    eligible_facts = [
        fact for fact in facts
        if _truthy(fact.get("selected_for_analysis"))
        and _truthy(fact.get("analysis_eligible"))
    ]
    financial_entities = set()
    metric_counts = defaultdict(int)
    for fact in eligible_facts:
        entity_id = fact.get("entity_id")
        metric = str(fact.get("metric", "unknown")).strip().casefold()
        metric_counts[metric] += 1
        if entity_id in company_stats:
            financial_entities.add(entity_id)
            if metric in CORE_FINANCIAL_METRICS:
                company_stats[entity_id]["financial_metrics"].add(metric)

    # Count only direct company-to-company relationships that have a linked
    # evidence record. Illustrative graph edges and sector predicates do not count.
    evidence_ids = {
        row.get("relationship_id") for row in (relationship_evidence or [])
        if row.get("relationship_id")
    }
    for relationship in relationships or []:
        relationship_id = relationship.get("relationship_id", "")
        source_id = relationship.get("source_id", "")
        target_id = relationship.get("target_id", "")
        if relationship_id not in evidence_ids:
            continue
        if source_id in company_stats and target_id in company_stats:
            company_stats[source_id]["evidence_backed_relationships"] += 1
            company_stats[target_id]["evidence_backed_relationships"] += 1

    company_rows = []
    for item in company_stats.values():
        item["independent_source_domains"] = len(item["source_domains"])
        item["accepted_source_domains"] = len(item["accepted_domain_set"])
        item["accepted_independent_source_domains"] = len(item["accepted_independent_domain_set"])
        item["source_domains"] = sorted(item["source_domains"])
        item["financial_metrics"] = sorted(item["financial_metrics"])
        score, tier, components, gaps, age_days = _coverage_assessment(item, now)
        item["coverage_score"] = score
        item["coverage_tier"] = tier
        item["coverage_components"] = components
        item["coverage_gaps"] = gaps
        item["accepted_evidence_age_days"] = age_days
        del item["accepted_domain_set"]
        del item["accepted_independent_domain_set"]
        company_rows.append(item)
    # Put the weakest profiles first: this is a research-priority queue.
    company_rows.sort(key=lambda row: (row["coverage_score"], row["company"].casefold()))

    source_rows = []
    for item in sources.values():
        item["distinct_domains"] = len(item["domains"])
        item["domains"] = sorted(item["domains"])
        source_rows.append(item)
    source_rows.sort(key=lambda row: (row["documents"], row["source_name"]), reverse=True)

    runs = collection_runs or []
    run_success = sum(1 for row in runs if (row.get("status", "").casefold() == "success"))
    run_failed = sum(1 for row in runs if (row.get("status", "").casefold() == "failed"))
    relationship_type_audit = audit_relationship_types(relationships or [])
    candidate_type_audit = audit_relationship_types(relationship_candidates or [])
    return {
        "document_count": len(documents or []),
        "status_counts": dict(status_counts),
        "coverage_scope_counts": dict(coverage_scope_counts),
        "market_context_document_count": coverage_scope_counts.get("market_context", 0),
        "unassigned_context_document_count": unassigned_context_document_count,
        "freshness": freshness,
        "source_coverage": source_rows,
        "company_coverage": company_rows,
        "companies_without_documents": [row["company"] for row in company_rows if row["documents"] == 0],
        "companies_with_financials": len(financial_entities & set(companies)),
        "financial_company_coverage": len(financial_entities & set(companies)) / max(1, len(companies)) * 100,
        "financial_metric_counts": dict(metric_counts),
        "collection_runs": {
            "total": len(runs), "success": run_success, "failed": run_failed,
            "failure_rate": run_failed / max(1, run_success + run_failed) * 100,
        },
        "source_states": source_states or [],
        "relationship_type_audit": relationship_type_audit,
        "candidate_type_audit": candidate_type_audit,
        "coverage_summary": {
            "companies": len(company_rows),
            "strong": sum(row["coverage_tier"] == "Strong coverage" for row in company_rows),
            "developing": sum(row["coverage_tier"] == "Developing coverage" for row in company_rows),
            "limited": sum(row["coverage_tier"] == "Limited coverage" for row in company_rows),
            "none": sum(row["coverage_tier"] == "No coverage" for row in company_rows),
            "average_score": round(sum(row["coverage_score"] for row in company_rows) / max(1, len(company_rows)), 1),
        },
    }
