"""Section-aware SEC filing extraction for commercial relationship disclosures.

This module does not treat anonymous customer/supplier concentration disclosures
as named-company edges. It preserves them as issuer-level evidence leads.
"""
import re
import hashlib

try:
    from .semantic_relationship_extractor import extract_paragraph_relationships
except ImportError:
    from semantic_relationship_extractor import extract_paragraph_relationships

SECTION_PATTERNS = (
    ("business", re.compile(r"^(?:item\s+1\.?\s+business|business overview|our business)$", re.I)),
    ("competition", re.compile(r"^(?:competition|competitive landscape)$", re.I)),
    ("customers", re.compile(r"^(?:major customers?|customers? and markets?|customer concentration)$", re.I)),
    ("suppliers", re.compile(r"^(?:suppliers?|supply chain|critical suppliers?)$", re.I)),
    ("manufacturing", re.compile(r"^(?:manufacturing|production|manufacturing operations)$", re.I)),
    ("risk_factors", re.compile(r"^(?:item\s+1a\.?\s+risk factors|risk factors)$", re.I)),
    ("strategic_agreements", re.compile(r"^(?:strategic agreements?|partnerships?|collaborations?|licensing)$", re.I)),
    ("acquisitions", re.compile(r"^(?:acquisitions?|mergers and acquisitions|business combinations)$", re.I)),
)
ANONYMOUS_CONCENTRATION = re.compile(
    r"\b(?:one customer|a single customer|three customers|five customers|one supplier|a single supplier|major customer|largest customer)\b.{0,180}?\b(?:revenue|sales|purchases|supply|supplier)\b",
    re.I,
)


def classify_filing_sections(text):
    """Split filing text at recognizable section headings, retaining heading labels."""
    lines = (text or "").replace("\r", "").splitlines()
    sections = []
    current = {"section": "unclassified", "text": []}
    for raw in lines:
        line = re.sub(r"\s+", " ", raw).strip(" \t:-")
        matched = next((name for name, pattern in SECTION_PATTERNS if pattern.match(line) and len(line) < 110), None)
        if matched:
            if current["text"]:
                sections.append({"section": current["section"], "text": "\n".join(current["text"]).strip()})
            current = {"section": matched, "text": [line]}
        elif line:
            current["text"].append(line)
    if current["text"]:
        sections.append({"section": current["section"], "text": "\n".join(current["text"]).strip()})
    return [row for row in sections if row["text"]]


def discover_from_sec_sections(entities, filings):
    """Extract company-to-company candidates by section and anonymous disclosure leads."""
    output, anonymous = [], []
    companies = {row.get("entity_id"): row for row in entities or []
                 if row.get("entity_type", "").casefold() == "company"}
    for filing in filings or []:
        issuer_id = filing.get("entity_id") or filing.get("company_entity_id") or ""
        issuer = companies.get(issuer_id)
        text = filing.get("text") or filing.get("content") or filing.get("filing_text") or ""
        if not issuer or not text:
            continue
        form = (filing.get("form") or filing.get("form_type") or "").upper()
        if form and form not in {"10-K", "20-F", "10-K/A", "20-F/A", "40-F", "10-Q", "10-Q/A", "6-K", "8-K", "8-K/A"}:
            continue
        for section in classify_filing_sections(text):
            excerpt = section["text"]
            if section["section"] in {"customers", "suppliers", "manufacturing", "risk_factors"}:
                for match in ANONYMOUS_CONCENTRATION.finditer(excerpt):
                    anonymous.append({"issuer_entity_id": issuer_id, "issuer": issuer.get("name", issuer_id),
                                       "filing_form": form, "filing_date": filing.get("filing_date", ""),
                                       "section": section["section"], "excerpt": match.group(0)[:900],
                                       "source_url": filing.get("filing_url") or filing.get("url", ""),
                                       "review_status": "needs_review_anonymous_counterparty"})
            for claim in extract_paragraph_relationships(excerpt, entities, issuer=issuer):
                if claim["source_id"] != issuer_id and claim["target_id"] != issuer_id:
                    continue
                kind = claim["relationship_type"]
                if section["section"] == "competition" and kind != "competition":
                    continue
                if section["section"] == "customers" and kind not in {"customer_or_deployment", "manufacturing_or_supply"}:
                    continue
                if section["section"] in {"suppliers", "manufacturing"} and kind != "manufacturing_or_supply":
                    continue
                claim.update({
                    "candidate_id": "SEC" + hashlib.sha256("|".join((issuer_id, claim["target_id"], kind, filing.get("filing_url") or filing.get("url", ""), claim.get("evidence_excerpt", ""))).encode("utf-8")).hexdigest()[:14].upper(),
                    "confidence": str(round(claim.get("extraction_confidence", 0.7) * 100, 1)),
                    "review_status": "Needs review - section-aware SEC extraction",
                    "article_title": f"{issuer.get('name', issuer_id)} {form} {section['section']} disclosure",
                    "article_url": filing.get("filing_url") or filing.get("url", ""),
                    "published": filing.get("filing_date") or filing.get("published", ""),
                    "source_name_publication": f"SEC EDGAR — {issuer.get('name', issuer_id)}",
                    "matched_entities": claim["source_name"] + "; " + claim["target_name"],
                    "discovery_reason": "Section-aware extraction from issuer filing; analyst review required.",
                    "source_domain": "sec.gov",
                    "evidence_count": "1", "independent_source_count": "0",
                    "sec_section": section["section"], "sec_form": form,
                    "evidence_items": "[]",
                })
                output.append(claim)
    return output, anonymous
