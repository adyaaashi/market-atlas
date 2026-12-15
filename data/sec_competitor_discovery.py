"""Issuer-disclosed competitor extraction from SEC filing text."""
import hashlib
import json
import re

COMPETITION_CUE = re.compile(
    r"\b(?:compet(?:e|es|ed|ing) with|competitor(?:s)?|competitive pressure|"
    r"principal competitors?|major competitors?|key competitors?|direct competitors?|"
    r"competing products?|competitive landscape)\b", re.I,
)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")


def discover_from_sec_filings(entities, filings, mention_detector):
    """Create issuer-to-competitor candidates from explicit filing disclosures."""
    companies = {
        row.get("entity_id"): row for row in entities
        if row.get("entity_id") and row.get("entity_type", "").casefold() == "company"
    }
    grouped = {}
    for filing in filings:
        form = (filing.get("form") or filing.get("form_type") or "").upper().strip()
        if form and form not in {"10-K", "20-F", "10-K/A", "20-F/A"}:
            continue
        issuer_id = (filing.get("entity_id") or filing.get("company_entity_id") or "").strip()
        issuer = companies.get(issuer_id)
        body = filing.get("text") or filing.get("content") or filing.get("filing_text") or ""
        if not issuer or not body:
            continue
        # Preserve paragraph boundaries: filings often introduce a competitor
        # list with "Our competitors include:" and put each name in a separate
        # HTML list item or table row.
        paragraphs = [
            re.sub(r"[ \t]+", " ", part).strip()
            for part in re.split(r"\n+", body) if part.strip()
        ]
        disclosure_units = []
        for index, paragraph in enumerate(paragraphs):
            for sentence in SENTENCE_SPLIT.split(paragraph):
                if not COMPETITION_CUE.search(sentence):
                    continue
                sentence_mentions = mention_detector(sentence, entities)
                sentence_competitors = {
                    m["entity_id"] for m in sentence_mentions
                    if m.get("entity_id") in companies and m["entity_id"] != issuer_id
                }
                if sentence_competitors:
                    disclosure_units.append((sentence, sentence_competitors))
                    continue
                # A cue-only lead-in may be followed by a bullet/table list.
                # Collect consecutive rows containing known companies, but
                # stop at the first non-company row after the list begins.
                collected = set()
                excerpts = []
                for following in paragraphs[index + 1:index + 9]:
                    following_mentions = mention_detector(following, entities)
                    following_ids = {
                        m["entity_id"] for m in following_mentions
                        if m.get("entity_id") in companies and m["entity_id"] != issuer_id
                    }
                    if following_ids:
                        collected.update(following_ids)
                        excerpts.append(following)
                    elif collected:
                        break
                if collected:
                    disclosure_units.append((sentence + " " + " ; ".join(excerpts), collected))
        for sentence, competitors in disclosure_units:
            for target_id in sorted(competitors):
                source_id, canonical_target_id = sorted((issuer_id, target_id))
                source_company = companies[source_id]
                target_company = companies[canonical_target_id]
                key = (source_id, canonical_target_id, "competition")
                row = grouped.setdefault(key, {
                    "source_id": source_id, "target_id": canonical_target_id,
                    "source_name": source_company.get("name", source_id),
                    "target_name": target_company.get("name", canonical_target_id),
                    "relationship_type": "competition", "confidence": "94.0",
                    "review_status": "Needs review - issuer-disclosed",
                    "article_title": f"{form or 'SEC filing'} competitor disclosure",
                    "article_url": filing.get("filing_url") or filing.get("url") or "",
                    "published": filing.get("filing_date") or filing.get("published") or "",
                    "source_name_publication": issuer.get("name", issuer_id),
                    "matched_entities": issuer.get("name", issuer_id) + "; " + companies[target_id].get("name", target_id),
                    "discovery_reason": (
                        f"The issuer identified this company in a competitor disclosure "
                        f"within its {form or 'SEC filing'}. This is issuer-attributed evidence "
                        "and remains subject to analyst review."
                    ),
                    "claim_status": "asserted",
                    "relationship_scope": "segment_specific" if filing.get("segment") else "issuer_disclosed",
                    "direction": "undirected",
                    "evidence_excerpt": sentence.strip()[:1200],
                    "evidence_count": "0", "independent_source_count": "0",
                    "source_domain": "www.sec.gov",
                    "score_components": json.dumps({
                        "algorithm": "sec_competitor_disclosure_extraction",
                        "form": form or "SEC filing",
                        "segment": filing.get("segment", ""),
                        "score_is_probability": False,
                    }, sort_keys=True),
                    "evidence_items": "[]", "_evidence": [],
                })
                evidence = {
                    "title": row["article_title"],
                    "url": filing.get("filing_url") or filing.get("url") or "",
                    "published": filing.get("filing_date") or filing.get("published") or "",
                    "publisher": "U.S. Securities and Exchange Commission",
                    "excerpt": sentence.strip()[:1200],
                    "domain": "www.sec.gov", "form": form or "SEC filing",
                    "segment": filing.get("segment", ""),
                }
                if evidence not in row["_evidence"]:
                    row["_evidence"].append(evidence)
    output = []
    for row in grouped.values():
        evidence = row.pop("_evidence")
        row["evidence_count"] = str(len(evidence))
        row["evidence_items"] = json.dumps(evidence, ensure_ascii=False)
        digest = hashlib.sha256(
            "|".join((row["source_id"], row["target_id"], "competition", "sec")).encode()
        ).hexdigest()[:14].upper()
        row["candidate_id"] = "SEC" + digest
        output.append(row)
    return sorted(output, key=lambda item: (item["source_name"], item["target_name"]))
