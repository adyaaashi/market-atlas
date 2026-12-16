"""Relationship-oriented company research queries and coverage accounting.

Query generation is deterministic and free to run. A coverage row distinguishes
not searched, searched without a usable candidate, and evidence found.
"""
import csv
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent


def _read(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


SOURCE_CHANNELS = {
    "annual_and_sec_filings": "Annual reports and SEC issuer filings",
    "official_company_announcements": "Company investor-relations releases and official newsrooms",
    "product_and_technical_documentation": "Product, developer, and technical documentation",
    "government_and_regulatory_filings": "Government procurement and regulatory disclosures",
    "industry_publications": "Independent industry and technology publications",
    "financial_disclosures": "Earnings releases, customer concentration, and financial statements",
}

RELATIONSHIP_SOURCE_MAP = {
    "customers_and_deployments": ["annual_and_sec_filings", "government_and_regulatory_filings", "financial_disclosures", "industry_publications"],
    "suppliers_and_manufacturing": ["annual_and_sec_filings", "official_company_announcements", "financial_disclosures", "industry_publications"],
    "strategic_partnerships": ["official_company_announcements", "industry_publications", "annual_and_sec_filings"],
    "technology_integrations": ["product_and_technical_documentation", "official_company_announcements", "industry_publications"],
    "investments_and_ownership": ["annual_and_sec_filings", "financial_disclosures", "official_company_announcements"],
    "competition_and_segments": ["annual_and_sec_filings", "industry_publications", "financial_disclosures"],
}


RELATIONSHIP_QUERY_TEMPLATES = {
    "customers_and_deployments": '("major customer" OR "customer relationship" OR "selected by" OR deployment OR "purchase order")',
    "suppliers_and_manufacturing": '("critical supplier" OR "key supplier" OR "supply agreement" OR "manufacturing partner" OR "contract manufacturer" OR "sources from")',
    "strategic_partnerships": '("strategic partnership" OR "joint venture" OR "commercial agreement" OR collaboration OR alliance)',
    "technology_integrations": '("technology integration" OR "integrated with" OR "built on" OR "powered by" OR interoperability)',
    "investments_and_ownership": '("strategic investment" OR "equity investment" OR "minority stake" OR "joint venture" OR acquisition)',
    "competition_and_segments": '("principal competitors" OR "direct competitors" OR "competitive landscape" OR "competes in")',
}


def build_relationship_query_plan(entity, alias_rows=None):
    """Build company-specific, category-separated queries using the canonical alias registry."""
    try:
        from .entity_registry import aliases_for_entity
    except ImportError:
        from entity_registry import aliases_for_entity
    aliases = aliases_for_entity(entity, alias_rows)
    aliases = list(dict.fromkeys(alias for alias in aliases if alias))
    identity = " OR ".join('"' + alias.replace('"', "") + '"' for alias in aliases[:4])
    return [
        {"entity_id": entity.get("entity_id", ""), "company": entity.get("name", ""),
         "category": category, "query": "(" + identity + ") " + template,
         "relationship_types": category,
         "recommended_source_channels": [SOURCE_CHANNELS[key] for key in RELATIONSHIP_SOURCE_MAP.get(category, [])]}
        for category, template in RELATIONSHIP_QUERY_TEMPLATES.items()
        if identity
    ]


def build_relationship_coverage(entities, documents, candidates, searched_categories=None):
    """Return company × category coverage, not an assumption that absence means none."""
    searched_categories = searched_categories or {}
    docs_by_company = {}
    for row in documents or []:
        entity_id = row.get("focal_entity_id") or row.get("entity_id") or ""
        category = row.get("research_category") or row.get("relationship_category") or ""
        if entity_id and category:
            docs_by_company.setdefault((entity_id, category), set()).add(row.get("url") or row.get("document_id") or row.get("title") or "")
    candidates_by_company = {}
    for row in candidates or []:
        ids = {row.get("source_id", ""), row.get("target_id", "")}
        for entity_id in ids:
            if entity_id:
                candidates_by_company.setdefault((entity_id, _category_for_type(row.get("relationship_type", ""))), 0)
                candidates_by_company[(entity_id, _category_for_type(row.get("relationship_type", "")))] += 1
    output = []
    for entity in entities or []:
        if str(entity.get("entity_type", "Company")).casefold() != "company":
            continue
        entity_id = entity.get("entity_id", "")
        for category in RELATIONSHIP_QUERY_TEMPLATES:
            document_count = len(docs_by_company.get((entity_id, category), set()))
            candidate_count = candidates_by_company.get((entity_id, category), 0)
            search_record = searched_categories.get(entity_id, {})
            if isinstance(search_record, dict):
                search_state = search_record.get(category, "not_searched")
            else:
                search_state = "completed" if category in search_record else "not_searched"
            if candidate_count:
                status = "evidence_found"
            elif search_state == "failed":
                status = "search_failed"
            elif search_state in {"completed", "completed_empty"} or document_count:
                status = "searched_no_candidate"
            else:
                status = "not_searched"
            output.append({"entity_id": entity_id, "company": entity.get("name", entity_id),
                           "category": category, "documents_found": document_count,
                           "candidates_found": candidate_count, "search_status": status,
                           "recommended_source_channels": "; ".join(SOURCE_CHANNELS[key] for key in RELATIONSHIP_SOURCE_MAP.get(category, [])),
                           "interpretation": "No candidate found is not evidence that no real relationship exists."})
    return output


def _category_for_type(kind):
    kind = str(kind or "").casefold()
    if kind in {"manufacturing_or_supply"}:
        return "suppliers_and_manufacturing"
    if kind in {"customer_or_deployment"}:
        return "customers_and_deployments"
    if kind in {"strategic_partnership", "research_collaboration"}:
        return "strategic_partnerships"
    if kind in {"technology_integration", "compute_or_cloud"}:
        return "technology_integrations"
    if kind in {"investment", "acquisition", "licensing"}:
        return "investments_and_ownership"
    if kind == "competition":
        return "competition_and_segments"
    return "other"


def write_relationship_coverage(rows, path=None):
    path = Path(path) if path else DATA_DIR / "relationship_coverage.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["entity_id", "company", "category", "documents_found", "candidates_found", "search_status", "recommended_source_channels", "interpretation"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows or [])
    return path
